#!/usr/bin/env python3
"""Where a plan file goes, and the deterministic half of the plan-conveyor lifecycle.

`plan-conveyor` assumes a plan can be committed to the repo it describes. That holds for repos you own
and fails for employer and client repos, which is what the store is for: each repo's path mirrored
under `$PLANS_HOME`, outside every working tree. Which of the two a given repo uses is configuration,
never a guess — `~/.config/plan-conveyor/config.toml` on every OS, written by `plans.py config init`.

On a contractor device the store is two git repositories, split by how sensitive their contents are;
on a work device it is one, treated as sensitive (`device` in the config). The shareable tier
(`$PLANS_HOME`) holds the unscoped area and the mirrors of roots you own, and may have a remote; the
sensitive tier (`$PLANS_SENSITIVE_HOME`) holds every other root and stays local-only. Both keep full
history, so retirement and `archive` work identically in either.

Every command is read-only unless it says otherwise, stdlib only, and prints `key: value` lines (most
also take `--json`) so an agent can act on the answer without opening a file.

**Stdlib-only is a real constraint, not a preference, and it is why this is `argparse` rather than
Typer.** The file ships inside a skill and is run by `python3 <path>` from any repo on any machine —
there is no install step, no virtualenv it can count on, and it must work in a repo whose own
environment is broken, since diagnosing that is sometimes the job. The conventions ask for the
constraint to be named rather than assumed; this is it.

    plans.py where                      # which directories this repo's plans live in
    plans.py new store-routing          # create today's plan file in the right one
    plans.py list                       # what is open here — scope, cap and filters below
    plans.py list --scope family        # the same, across every repo on the machine
    plans.py tags --tag DEFERRED        # the anchored greps, without the anchoring mistakes
    plans.py set-status <file> planned  # runs the promotion gate first
    plans.py move <file> --to store     # a repo switching where it keeps plans
    plans.py attach <plan> <file>...    # copy evidence in: small ones committed, large ones local
    plans.py refs <file>                # inbound references, before a retirement
    plans.py archive --search <words>   # a retired plan, back out of git history
    plans.py scan                       # no client's identity in a repo you publish
    plans.py repos --search auth        # what each repo is for, to route a plan by
    plans.py orgs                       # whose repo each directory actually is, from its remote
    plans.py new <topic> --unscoped     # an idea with no repo yet
    plans.py graduate <file> --to <repo>  # ... once it has one
    plans.py doctor                     # where plans live, what is enrolled, what is broken
    plans.py install --explain          # what setup would do, and what only the user can decide

Which repo a directory *is* comes from its own remote, never from the directory name: `[orgs]` routes
by `<host>/<owner>`, `own_accounts` names the accounts you own, and a repo belonging to an
organisation you have not decided about is refused a `plans/` directory rather than given one —
organisations keep their own trackers, and a commit into theirs is not a default anyone chose.

Exit codes: 0 ok, 1 error, 2 argparse usage, 3 needs-decision — no rule matched the repo, it
belongs to an organisation nobody has decided about, or there is no config at all (which `new`
refuses in every form), so the agent must ask rather than pick a side.
"""

from __future__ import annotations

import io
import sys

# Before any import below: `tomllib` and `datetime.UTC` are 3.11+, and on 3.10 the failure would
# otherwise be a ModuleNotFoundError naming a stdlib module, with nothing pointing at the interpreter.
if sys.version_info[:2] < (3, 11):  # noqa: UP036 — runs exactly where requires-python is not enforced
    sys.exit(f"plans.py needs Python 3.11 or newer; this is {sys.version.split()[0]} ({sys.executable})")

import argparse
import codecs
import contextlib
import difflib
import fnmatch
import getpass
import hashlib
import json
import os
import re
import shlex
import shutil
import signal
import socket
import stat
import subprocess
import tempfile
import time
import tomllib
from collections import Counter
from collections.abc import Callable, Generator, Iterable, Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime
from functools import cached_property
from pathlib import Path
from typing import Any, NamedTuple, cast
from urllib.parse import urlsplit

NEEDS_DECISION = 3

# Plans that belong to no repo yet live here, under the shareable store. Underscore-prefixed so it
# can never collide with a mirrored root directory.
UNSCOPED_DIR = "_unscoped"

# Where an attachment too big to commit goes: inside the store, keyed on the repo and the plan, and
# excluded from the store's own git through `.git/info/exclude` rather than a committed `.gitignore`
# — the exclusion is a machine-local fact about a machine-local directory. Underscore-prefixed for
# the same reason `_unscoped` is: it can never collide with a mirrored root name.
ATTACHMENTS_DIR = "_attachments"

# How big a file may be and still be committed beside its plan, in kibibytes. An agent's
# investigation report measures in tens of kilobytes and a screenshot in hundreds; logs and data
# dumps cross this. `[attachments] commit_limit_kb` moves it per machine — raise it where the store
# pushes somewhere you trust — and `--commit`/`--local` override it per call, because the script can
# only see a file's size while the agent can see what it is for.
DEFAULT_COMMIT_LIMIT_KB = 1024

# The two halves of the store, most disclosable first. A root's tier decides which git repository
# its mirrored plans live in — the shareable one may have a remote, the sensitive one may not.
#
# `SINGLE` is the third value and is not a third half: it is what a machine with no split calls its
# one store, because "sensitive" is a *relative* word — it means "must not go where the other tier
# goes" — and there is no other tier on a work device for it to be relative to. Calling that store
# sensitive stated an absolute property about the material, which is the thing the user corrected.
# It keys the README and the store lookup; no human output prints it, and `--json` reports the tier
# as null there so nothing downstream can read a label as a claim.
SHAREABLE, SENSITIVE, SINGLE = "shareable", "sensitive", "single"

# What kind of machine this is, which decides whether the store splits at all.
#
#   contractor — several parties' work plus the user's own public repos on one machine. The split
#                earns its keep: a shareable tier that may have a remote, a sensitive tier that
#                may not, so one personal remote never accumulates several clients' internals.
#   work       — an employer-issued or corporate device. Everything on it belongs to one
#                organisation, so there is no boundary for a tier to draw. One store, treated as
#                sensitive throughout, and the second store stops existing rather than sitting
#                empty while every command still reasons about it.
#   personal   — only the user's own work, public or private, so there is nothing to keep apart: one
#                store, which may have a remote like the shareable tier, and no guarded store. Added
#                2026-11-25 with the activities classification, from which it is derived; before
#                that a personal machine was a contractor one with an empty sensitive store.
CONTRACTOR, WORK, PERSONAL_DEVICE = "contractor", "work", "personal"
DEVICES = (CONTRACTOR, WORK, PERSONAL_DEVICE)
TIERS = (SHAREABLE, SENSITIVE, SINGLE)

# The classification a machine is onboarded with, decided with the user 2026-11-25 — the reasoning
# is in `references/design-rationale.md`, "Why a machine is classified by activity and ownership".
#
# Activities are what kinds of work this machine holds, one or several:
#
#   public      the user's own public work; nothing to redact but secrets.
#   private     the user's own private work; names may appear in other plans, contents may not.
#   contractor  client work; each client root is insulated from every other root.
#   corporate   one organisation owns everything here. Exclusive: it is the machine's only activity.
#
# Ownership is per root, and says who the repos under it belong to:
#
#   own     an account the user owns. Its repos may keep plans in-repo, chosen per repo.
#   shared  an organisation the user contributes to. Plans go to the store, never into its repos.
PUBLIC, PRIVATE, CORPORATE = "public", "private", "corporate"
ACTIVITIES = (PUBLIC, PRIVATE, CONTRACTOR, CORPORATE)
OWN, SHARED = "own", "shared"
OWNERSHIPS = (OWN, SHARED)
# The activities whose roots behave as the user's own personal work: their names may appear in a
# published repo, and their plans go in the store half that may have a remote.
PERSONAL_ACTIVITIES = (PUBLIC, PRIVATE)

# Whether this machine syncs its stores with their git remotes — one key, read on every command, and
# a remote's presence implies nothing. Decided with the user 2026-11-25: the default is `off`, so a
# new user needs no remote at all, and `install --explain` asks.
#
#   off     no command touches the network; `sync` and `push` say the machine is local-only.
#   manual  `sync` fetches, merges and pushes when asked; `absorb` warns when the last fetch is old.
#   auto    every store commit `commit` makes is synced straight after, and `absorb` fetches and
#           merges first, so a plan filed on another machine is seen at session start.
SYNC_OFF, SYNC_MANUAL, SYNC_AUTO = "off", "manual", "auto"
SYNC_MODES = (SYNC_OFF, SYNC_MANUAL, SYNC_AUTO)

# Terms shorter than this are dropped from the confidentiality scan: a three-letter directory name
# matches half the English language and the resulting noise is what makes a gate get ignored.
MIN_PRIVATE_TERM = 4

# How deep under the projects root a git repo can sit. Measured on this author's machine: repos
# appear at depth 1 and 2 (a Bitbucket-style <project>/<repo> hierarchy); 3 leaves headroom.
MAX_REPO_DEPTH = 3

# Structural words in a root directory name — the hosting service and the domain suffix. They
# identify nobody, and gating on "github" or "com" would match everything.
HOSTING_WORDS = frozenset(
    {
        "com",
        "org",
        "net",
        "io",
        "co",
        "dev",
        "eu",
        "us",
        "github",
        "gitlab",
        "bitbucket",
        "visualstudio",
        "azure",
        "sourcehut",
        "codeberg",
        "git",
        "www",
        "corp",
        "inc",
        "group",
        "eng",
        "projects",
    }
)

# Path segments a hosting product puts between the owner and the repository name. Azure DevOps
# writes `<org>/<project>/_git/<repo>`; Bitbucket Server writes `/scm/<PROJECT>/<repo>`. Neither
# names anybody, and leaving them in gives one organisation two spellings that never compare equal.
REMOTE_PATH_NOISE = frozenset({"_git", "scm"})

# `git@host:owner/repo.git` — the scp-like syntax git accepts and no URL parser recognises. The
# `://` case is handled by `urlsplit` instead, so this only has to match a colon that is not one.
SCP_REMOTE_RE = re.compile(r"^(?:[^@/]+@)?(?P<host>[^/:]+):(?P<path>.+)$")

# Where a rule came from when nobody decided about *this root*: `default` is a decision about the
# machine, and the two work-device fallbacks are decisions about the device. A root reaching one of
# them has never been answered for, which is what `doctor` lists.
#
# `no rule` is deliberately absent. Having no rule and no default is the documented behaviour on a
# contractor device — `where` exits 3 and the agent asks — so listing it as a problem would put a
# permanent entry in a problems list for a machine that is working as designed.
WORK_DEFAULT_SOURCE = "work device default"
WORK_OWN_SOURCE = "work device, your own account"
UNDECIDED_SOURCES = ("default", WORK_DEFAULT_SOURCE, WORK_OWN_SOURCE)

MODES = ("repo", "store", "both")
# The plan file standard: UTF-8 with no byte-order mark and LF line ends. See `decode_plan`.
BOM = "\ufeff"
PLAN_ENCODING = "utf-8"
TAG_NAMES = ("NEEDS CLARIFICATION", "DECISION", "PITFALL", "DEFERRED", "UNVERIFIED")
# Anchored as SKILL.md specifies: a tag opens its own line, optionally after a blockquote, a list
# marker of any Markdown kind (`-`, `*`, `+`, `1.`, `1)`) or a task box. An unanchored search
# matches every prose *mention* of a tag and reports a false backlog. Until 2026-12-09 only `-` and
# `*` were accepted, so a question written as `1. [NEEDS CLARIFICATION: …]` or `> [UNVERIFIED: …]`
# passed the `set-status` gate (reproduced). A tag inside a code fence is an example of the syntax,
# not an open item, and is skipped by `tag_lines`.
TAG_RE = re.compile(
    rf"^\s*(?:>\s*)*(?:(?:[-*+]|\d+[.)])\s*(?:\[[ xX]\]\s+)?)?\[({'|'.join(TAG_NAMES)}):\s?", re.MULTILINE
)
FENCE_RE = re.compile(r"^\s*(```|~~~)")
TOPIC_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
# A plan filename as it appears cited inside another plan's prose. Used to find the pairs that a
# dirty-store harvest deliberately created instead of editing one file.
PLAN_NAME_RE = re.compile(r"\d{4}-\d{2}-\d{2}-[a-z0-9]+(?:-[a-z0-9]+)*\.md")

# Grouping order for `list`: what needs attention first, terminal states last.
STATUS_ORDER = ("in-progress", "blocked", "planned", "idea", "landed", "abandoned", "superseded")

# The statuses a plan is finished in. `backlog` hides these by default: the cross-repo question is
# "what is still open everywhere", and a retired-but-not-yet-deleted plan is noise against it.
TERMINAL_STATUSES = ("landed", "abandoned", "superseded")

# Created private because it costs nothing to do so: a umask can only narrow a mode passed to
# mkdir, never widen it, and Windows ignores the argument entirely — so this needs no platform
# branch and no capability test. `parents=True` does not apply it to intermediates, which does not
# matter, because a store root at 0700 blocks traversal to everything beneath it.
#
# Nothing *checks* it, deliberately. A check would fire on every Windows run, where CPython
# synthesises st_mode from file attributes and the concept does not exist, telling the reader to run
# a command they do not have; and on a single-user Linux machine — the assumption this corpus makes
# as of 2026-09-04 — there is no other human for it to protect against anyway. A free default is
# worth keeping; a warning nobody can act on is not.
STORE_MODE = 0o700

# A module constant rather than an `os.name` test inside `config_path`, so a test can pin the
# platform without patching `os` itself: `os.name` is what `pathlib` reads to decide whether `Path()`
# is a PosixPath or a WindowsPath, and patching it globally makes every path in the process unusable.
WINDOWS = os.name == "nt"

# Step 4 of the retirement procedure. `archive` matches it a line at a time; `read_plan` searches a
# whole file for it, because its presence is what tells a stalled retirement — the expensive half
# done, the delete never run — from one nobody has started. MULTILINE serves the second caller and
# is inert for the first, a single line having only one start.
MIGRATED_RE = re.compile(r"^#{2,}\s+migrated to\b", re.IGNORECASE | re.MULTILINE)

# How long a plan sits at a terminal status before `absorb` raises it. The throttle is age because
# age needs no state: a marker file would be a second lifecycle store with no retirement of its own,
# which is the objection this convention already makes to parking anything outside `plans/`.
# Three days rather than one so a plan landed on a Friday does not nag on the Saturday, and so the
# session that made it terminal keeps ownership of it — `session-harvest` already reports those
# under "decisions waiting", and `absorb` runs at the top of a session, before this one has landed
# anything.
RETIREMENT_PROMPT_AFTER_DAYS = 3

# The prompt names at most this many aged plans before collapsing the rest to a count. A prompt that
# is declined trains its own dismissal, and the backlog it draws from is machine-wide.
RETIREMENT_PROMPT_ROWS = 5

# A well-formed status line: one of these exactly, or one of the two prefixes followed by a reason.
# The vocabulary is open-ended at the end, never at the start, which is what makes drift detectable.
STATUS_EXACT = ("in-progress", "planned", "idea", "landed", "abandoned")
STATUS_PREFIXES = ("blocked on ", "superseded by ")

# How much of a status line `list` prints as a group heading before eliding it.
HEADING_WIDTH = 72

# How many `idea` plans a listing shows before eliding the rest. Only that tier is capped — see
# `_print_rows`. Measured 2026-08-29 against this author's corpus: 10 keeps the whole-machine
# listing inside ~35 lines, which is the token cost this default exists to bound.
DEFAULT_IDEA_LIMIT = 10

SCOPES = ("auto", "repo", "family", "unscoped")

# Tables `config set` understands. A key's table is whatever precedes its first dot, but only when
# it is one of these — a [repos] key is a path full of dots and must not be split on every one.
CONFIG_TABLES = (
    "roots",
    "repos",
    "orgs",
    "tiers",
    "about",
    "private",
    "view",
    "attachments",
    "ownership",
    "activity",
    "answered",
    "private_terms",
    "notes",
)

# The gates SKILL.md states in prose, as data. Everything else is a free transition.
#
# Keyed on the destination, and a destination may name more than one tag. `landed` gates on open
# questions as well as on `UNVERIFIED` because it is the status that *precedes deletion*: reaching
# it from `idea` skips `planned` entirely, so attaching the question gate to `planned` alone left
# the one transition that ends in a one-way door ungated. Observed 2026-09-02, a plan carrying two
# open questions accepted straight to `landed` with no output but the status line.
#
# `in-progress` is deliberately not gated: starting work with questions open is the normal case, and
# `blocked on <reason>` already exists for when it is not. `abandoned` is not gated either — killing
# a plan with its questions unanswered is what abandoning means.
STATUS_GATES: dict[str, tuple[str, ...]] = {
    "planned": ("NEEDS CLARIFICATION",),
    "landed": ("UNVERIFIED", "NEEDS CLARIFICATION"),
}

CONFIG_SKELETON = """\
# plan-conveyor storage routing — read by skills/plan-conveyor/scripts/plans.py.
#
# A repo either keeps its plans in its own committed `plans/` directory ("repo"), or in the store
# outside every working tree ("store"), or is mid-switch and reads both ("both"). Keys under
# [roots] and [repos] are paths relative to `projects_root`; the most specific match wins
# ([repos] exact, then the longest [roots] prefix, then `default`).

projects_root = "~/projects"

# What kind of machine this is. It decides whether the store splits at all, so set it first.
#
#   contractor  (default) several parties' work plus your own public repos live here, so the store
#               is two git repositories split by sensitivity — see `store` below.
#   work        an employer-issued or corporate device. Everything on it belongs to one
#               organisation, so there is no boundary for a tier to draw: one store, treated as
#               sensitive throughout, and `sensitive_store` / `shareable_roots` stop applying.
#
# The default is `contractor` because the two mistakes are not equally cheap. Guessing `contractor`
# on a single-employer machine costs an unused directory; guessing `work` on a machine that holds
# several parties' work puts client plans in a store you believe is safe to push.
# device = "work"

# What kinds of work this machine holds — the question that replaces `device` above, whose answer
# it derives (`corporate` means `work`, anything else `contractor`). One or several of:
#
#   public      your own public work; nothing to redact but secrets.
#   private     your own private work; names may appear in other plans, contents may not.
#   contractor  client work; each client's root is insulated from every other root.
#   corporate   one organisation owns everything here. Exclusive: it must be the only activity.
#
# Each root is then classified under [ownership] and [activity] below, and those classifications
# decide `public_roots` and `shareable_roots`, which stop needing answers of their own.
# activities = ["public", "private"]

# Onboarding is recorded, not assumed. `plans.py config set` notes each answer under [answered],
# `plans.py config confirm <key>` records keeping the current value, and `plans.py install` writes
# `onboarded` once nothing is open. Until then scan, sync, push and join refuse.
# onboarded = "2026-01-01"

# On a contractor device the store is two git repositories, split by how sensitive their contents
# are. `store` is the shareable tier: the unscoped area plus the mirrors of the roots named in
# `shareable_roots`. It may have a remote. `sensitive_store` is every other root, local-only, and
# defaults to `<store>-sensitive`. Both keep full history, so `archive` works the same in either.
#
# On a work device `store` is the only one, it is treated as sensitive, and `sensitive_store` is
# ignored — the remote check still applies to it, because pushing an employer's internal work to a
# personal remote does not become acceptable when the machine holds only one organisation's work.
store = "~/plans"
# sensitive_store = "~/plans-sensitive"

# No `default` on purpose: an unmatched repo makes `plans.py where` exit 3 so the agent asks,
# instead of silently writing a plans/ directory into somebody else's repo. Set one once the
# answer is boring — `default = "store"` is the usual choice on a machine with client work.
#
# A `work` device does not need one: everything on it belongs to one organisation, which has its
# own tracker, so an unmatched repo goes to the store and only your own accounts (below) get a
# plans/ directory. Setting `default` there overrides that.
# default = "store"

# The accounts you own, so a repo whose REMOTE points at one of them is yours to commit a plans/
# directory into. A bare name matches that owner on any host — which is what covers the same
# account on github.com and on a GitHub Enterprise instance — while "<host>/<owner>" pins it.
#
# Leave it unset and no ownership is checked at all: with nothing to compare against, every owner
# reads as somebody else's and the check would fire on every repo on the machine. Set it and
# `plans.py where` refuses to write into a repo belonging to an organisation you have not decided
# about, naming the `config set orgs.…` line that records the answer.
# own_accounts = ["your-github-username"]

# Roots whose contents may be NAMED in a repo you publish. Everything under every other root —
# the root, its projects, its repo names — is treated as confidential by `plans.py scan`.
# Defaults to the roots that keep their plans in-repo, which is usually the same set.
public_roots = ["github.com-personal"]

# Roots whose plans go in the shareable tier of the store. Defaults to `public_roots`, which is
# almost always the same answer — set it only once the two genuinely disagree, i.e. a root whose
# name may be published but whose plans may not, or the reverse. A `work` device has one store, so
# this key does not apply there.
# shareable_roots = ["github.com-personal"]

# Where the guarded store may push — the sensitive tier here, or the only store on a `work` device.
# Each entry is "<host>/<owner>", "<host>/<owner>/<repo>", "<host>/" for a whole instance, or a
# path beginning with / or ~ for a drive or a NAS. A remote matching none of them is reported by
# `plans.py doctor`; with nothing set, every remote is, because a machine nobody has configured
# must keep the protection it has.
#
# The host is not optional, and a bare account name is refused: `own_accounts` matches a name on
# any host on purpose, and that is exactly what must not happen here — it cannot tell your account
# on the organisation's host from the same name on a public one, and only one of those is inside
# the boundary. Nothing here can check whether the destination repo is private; that is your step.
# sanctioned_remotes = ["github.corp.example/your-account"]

# Whether this machine syncs its stores with their git remotes, for working on several machines. A
# store with no remote is a complete setup, so the default is "off" and nothing touches the network.
#   off     nothing syncs; `plans.py sync` and `push` say this machine is local-only.
#   manual  `plans.py sync` fetches, merges and pushes when asked; `absorb` warns when the store has
#           not been fetched for a day.
#   auto    every store commit made with `plans.py commit` is synced straight after, and `absorb`
#           fetches and merges first, so a plan filed on another machine is seen at session start.
# A store joins a remote once per machine, on a URL you confirm: `plans.py join <url> --dry-run`.
# sync = "auto"

[roots]
# "github.com-personal" = "repo"

[repos]
# A repo that has stopped storing plans inside itself: writes go to the store, the plans already
# committed in the repo stay readable.
# "github.com-acme/legacy-api" = { mode = "both", write = "store" }

[orgs]
# Route by the repo's REMOTE owner rather than by the directory it sits in — checked after [repos]
# and before [roots], because a directory name is where you filed a clone while the remote says who
# the repo belongs to. Those disagree exactly where a blanket [roots] rule sweeps up one clone from
# somebody else's organisation, which is the mistake this table exists to catch.
#
# Keys are "<host>/<owner>" or a bare "<owner>"; values are the same repo | store | both as above.
# "github.com/acme-corp" = "store"

[tiers]
# Which half of the store ONE clone's plans go in, when its root's answer is wrong for it. Keys are
# paths under projects_root, longest prefix wins; values are "shareable" or "sensitive". A contractor
# device only — a work device has one store.
#
# The usual case: an open-source library cloned under a client root because the client uses it,
# whose plans already live in the shareable store. Declaring it shareable is you confirming that
# nothing private is ever written from that clone. The reverse — a client repo cloned under your own
# root for an experiment — is declared "sensitive". Set with: plans.py config set tiers.<path> <tier>
# "github.com-acme/vendored-lib" = "shareable"

[ownership]
# Whose repos each root holds. "own": an account you own — its repos may keep plans in-repo,
# chosen per repo. "shared": an organisation you contribute to — plans go to the store. Root names
# are this machine's own; no other machine has to use the same ones.
# personal = "own"

[activity]
# What kind of work each root holds, one of this machine's `activities`. For your own account,
# "public" or "private" is the default for its repos; a client's root is "contractor". An
# unclassified root is treated as sensitive. Not asked on a corporate machine, where it is implied.
# personal = "public"

[private_terms]
# Per client root: names that identify that client but are not directory names — its ticket prefix,
# email domain, product codenames. Allowed between that client's own repos, refused everywhere else.
# "client-root" = ["ACME-", "acme.example"]

[answered]
# Written by `config set` and `config confirm`: which decisions the user answered, and when.

[private]
# Anything else that must never reach a published repo and is not a directory name: work email
# addresses, client product codenames, internal hostnames, ticket prefixes.
extra = []
# Names too generic to gate on — a work repo called "tools" would otherwise flag every mention of
# the word. Only add a name whose leaking would tell a reader nothing.
ignore = []

# How many `idea` plans a listing shows before eliding the rest. Only that tier is capped: the live
# tiers are bounded by what can be in flight, while ideas accumulate forever. 0 disables the cap.
[view]
idea_limit = 10

# How big a file may be, in kibibytes, and still be committed beside the plan it belongs to.
# Anything larger is copied into the store's `_attachments/` area instead, which git never sees.
# `plans.py attach --commit` / `--local` override it per file: size is what a script can judge,
# and what the file is for is what you can. Raise it where the store pushes somewhere you trust.
[attachments]
commit_limit_kb = 1024

# What each repo is for — lets a plan be routed without grepping the repos. Only needed where a
# repo's README does not already say it in its first line. `plans.py describe <repo> "<text>"`.
[about]
"""

STORE_README_COMMON = """\
Plan files (the `plan-conveyor` skill's `plans/YYYY-MM-DD-topic.md` convention) for repos that cannot
hold their own, and — in the shareable tier — for ideas that belong to no repo yet.

Each repo's directory here mirrors its path under the projects root, so
`~/projects/<root>/<...>/<repo>` gets `<store>/<root>/<...>/<repo>`.

Never symlink this store, or a subtree of it, into a work repo — that puts the content back inside
the tree repo-scoped agent reads walk.
"""

STORE_README_FILE = "README.md"
GITATTRIBUTES_FILE = ".gitattributes"

# Every file `plans.py` writes is LF on every OS (`newline="\n"`), and this makes the store itself
# hold that line whatever the machine's `core.autocrlf` says. Git for Windows' installer sets that to
# `true`, which checks files out CRLF; a plan committed CRLF from one machine differs on every line
# from the same plan written on another, so any concurrent edit conflicts across the whole file.
STORE_GITATTRIBUTES = """\
# Written by plan-conveyor's install. Every plan is stored and checked out with LF line endings on
# every OS, so a store edited from Linux and Windows machines never conflicts across whole files.
* text=auto eol=lf
"""

STORE_README = {
    SHAREABLE: f"""\
# Plans store — shareable tier

{STORE_README_COMMON}
This half holds the unscoped area and the mirrors of the roots named in `shareable_roots`: work
that is yours to publish the existence of. **It may have a remote**, which is what gives the
retirement rule a durable archive rather than one disk.

**A remote is not the safety mechanism; the content gate is.** The risk is a client's name inside
any file, not a file inside a client's directory — an unscoped idea can easily name work that is
not yours to disclose. Scan before pushing:

    python3 <path>/plans.py scan --mode history --path <this directory>   # before the FIRST push
    python3 <path>/plans.py push                                          # every push after: it scans first

Both exit non-zero on a hit. Redact, then push. Not `--mode tree`: a push ships history, and a plan
that named a client and was later reworded leaves a clean tree behind a dirty history.
""",
    SENSITIVE: f"""\
# Plans store — sensitive tier

{STORE_README_COMMON}
This half holds every root not named in `shareable_roots` — employer and client work. **It is a
local git repository with no remote, deliberately.** Local history is the whole benefit and carries
no disclosure risk; a single personal remote accumulating several clients' internal architecture is
the outcome this design exists to avoid. Adding one is a per-root decision made against that
employer's actual policy, never a convenience.

It keeps full history exactly like the shareable tier, so a retired plan is still recoverable with
`plans.py archive` — that is why this is a git repository at all, rather than an excluded directory
inside the other one.

Treat it as unbacked-up unless something was arranged deliberately.
""",
    SINGLE: f"""\
# Plans store

{STORE_README_COMMON}
This machine holds one organisation's work, so there is one store and no tier to choose. Everything
here belongs to that organisation, which is also why "sensitive" is not the word for it: that is a
relative classification, and there is nothing here for it to be relative to.

**A remote is expected, and which one is the whole question.** A private repository on the
organisation's own host is the documented destination; a personal remote holding an employer's
internal work is not, and no amount of "it is private" changes that. Record the destinations that
are sanctioned and the check stays quiet about them:

    python3 <path>/plans.py config set sanctioned_remotes '["<host>/<owner>"]'

Nothing here can tell whether the repository you push to is private — that needs a network call this
script does not make. Making it private is your step.

It keeps full history, so a retired plan is still recoverable with `plans.py archive`.
""",
}


class PlanError(Exception):
    """Anything the user can fix: a malformed config, a missing file, a failed gate."""


class NeedsDecision(Exception):
    """No rule covers this repo. The agent has to ask the user, not pick a side for them.

    `explained` marks a message that already names its own choices as commands — the store-link
    decisions — so the generic "repo | store | both" line is not printed under it, where it would
    offer answers to a question nobody asked.
    """

    def __init__(self, message: str, *, explained: bool = False) -> None:
        super().__init__(message)
        self.explained: bool = explained


# --------------------------------------------------------------------------------------------
# configuration


@dataclass(frozen=True)
class Rule:
    """Where one repo's plans are read from, and which of those directories new files land in."""

    read: tuple[str, ...]
    write: str

    def describe(self) -> str:
        return f"read {'+'.join(self.read)}, write {self.write}"


@dataclass(frozen=True)
class Store:
    """One store directory: which tier it holds, where it is, and which signal put it there.

    A frozen dataclass rather than a `NamedTuple`: this is a record with an identity, and giving it
    indexing, unpacking and equality-with-any-3-tuple would be a surface nobody asked for. It
    replaced four parallel `Config` fields — `store`/`store_source` and their `sensitive_` twins —
    and the accessor that existed only to pick between the two sources.
    """

    tier: str  # shareable | sensitive
    path: Path
    source: str  # "$PLANS_HOME", the config file's path, or "default"


@dataclass(frozen=True)
class Config:
    path: Path
    exists: bool
    device: str
    projects_root: Path
    store: Store
    sensitive_store: Store
    default: Rule | None
    roots: dict[str, Rule]
    repos: dict[str, Rule]
    orgs: dict[str, Rule]
    own_accounts: tuple[str, ...]
    public_roots: tuple[str, ...]
    shareable_roots: tuple[str, ...]
    sanctioned_remotes: tuple[str, ...]
    private_extra: tuple[str, ...]
    private_ignore: tuple[str, ...]
    about: dict[str, str]
    idea_limit: int
    commit_limit_kb: int
    # A path under `projects_root` -> the tier its plans go in, overriding its root's. The longest
    # matching prefix wins, like [roots].
    tiers: dict[str, str] = field(default_factory=dict)
    sync: str = SYNC_OFF
    # The onboarding classification. Empty until the user has answered it, never inferred.
    activities: tuple[str, ...] = ()
    ownership: dict[str, str] = field(default_factory=dict)
    activity: dict[str, str] = field(default_factory=dict)
    # Decision key -> the date the user answered it. A value equal to the default is still an
    # answer, and this is the only place the difference between "chosen" and "never asked" lives.
    answered: dict[str, str] = field(default_factory=dict)
    # The date onboarding was first completed, written by `install`. None until then.
    onboarded: str | None = None
    # A contractor root -> the names that identify that client and are not directory names: its
    # ticket prefix, its domain, its codenames. Per client, decided by the user 2026-11-25, so a
    # scan inside one client's root can allow its own terms while refusing them everywhere else.
    client_terms: dict[str, tuple[str, ...]] = field(default_factory=dict)
    # Where each client's own store lives, one directory per contractor root.
    client_stores_dir: Path = field(default_factory=lambda: Path.home() / "plans-clients")
    # Contractor roots whose client store is kept as an archive, with no git identity on purpose so
    # nothing can be committed or pushed from it. A choice the user records, so `doctor` reports it as
    # one rather than as a fault. Asked for 2026-11-26 ("leave the client stores as they are, they are
    # mostly an archive"), keyed per store 2026-11-29 so a store that loses its identity by accident is
    # still caught.
    archive_stores: tuple[str, ...] = ()

    @property
    def classified(self) -> bool:
        """Whether roots are classified, which then decides public and shareable roots.

        On a corporate machine each root's activity can only be `corporate`, so it is never asked,
        and an `own` root needs none either — see `activity_of` — so the roots classified for
        ownership count as classified too.
        """
        return bool(self.activity) or bool(self.ownership)

    @property
    def corporate(self) -> bool:
        return CORPORATE in self.activities

    def activity_of(self, root: str) -> str | None:
        """A root's activity — answered, or implied — and None while it is unclassified.

        Implied in two places, so neither is asked. On a corporate machine every root is corporate.
        An `own` root holds public and private repos side by side — the user's own account has both
        — so whether one repo is public is a per-repo property, not the root's; the root answers
        `private`, the cautious one of the two, which shares the same store and naming rules.
        Pointed out by the user 2026-11-25: a root does not have to be split by visibility. Only on
        a machine holding client work is an `own` root asked, because an account created for one
        client is then possible and behaves as `contractor`.
        """
        if root in self.activity:
            return self.activity[root]
        if self.corporate:
            return CORPORATE if root in self.ownership else None
        if self.ownership.get(root) == OWN and CONTRACTOR not in self.activities:
            return PRIVATE
        return None

    @property
    def unscoped(self) -> Path:
        """Plans that belong to no repo yet. Underscore-prefixed so it can't collide with a root.

        Always in the shareable tier. An unscoped idea can still name work that is not yours to
        disclose, but that is a content question `scan` answers — filing every repo-less thought in
        the tier that has no remote would strand the ideas most likely to become public work.
        """
        return self.store.path / UNSCOPED_DIR

    def owns(self, remote: Remote | None) -> bool:
        """Whether a repo's remote points at an account the user owns.

        Matched on `<host>/<owner>` **and** on the bare owner, so one entry covers the same account
        on github.com and on an enterprise instance — which is the corporate case this exists for,
        where the user's own repos sit beside the employer's on one host. A user whose name collides
        with somebody else's organisation pins it by writing the host.

        Never inferred. With `own_accounts` empty this is False for everything, and every caller
        treats that as "ownership was not checked" rather than as "nothing is yours" — a check
        deriving the answer from, say, the commonest owner on the machine would be wrong precisely
        on the machine that holds one employer's repos and two of yours.
        """
        if remote is None or not remote.owner:
            return False
        wanted = {remote.org.lower(), remote.owner.lower()}
        return any(entry.strip().lower() in wanted for entry in self.own_accounts)

    def public_root_names(self) -> tuple[str, ...]:
        """Roots whose contents may be named in a published repo. Falls back to the roots configured
        to keep their plans in-repo, since a repo trusted to hold its own plans is one you own.

        Once roots are classified, the classification answers instead: a root whose activity is
        `public` or `private` is the user's own personal work, whose names may appear elsewhere. An
        unclassified root is left out, so a root that appears after onboarding stays on the cautious
        side until the user says what it is.
        """
        if self.classified:
            return self._personal_roots()
        if self.public_roots:
            return self.public_roots
        return tuple(sorted(name for name, rule in self.roots.items() if rule.write == "repo"))

    def shareable_root_names(self) -> tuple[str, ...]:
        """Roots whose plans go in the tier that may have a remote.

        Its own key rather than `public_roots` reused, defaulting to it. The two questions are
        nearly always answered the same way and a second list nobody maintains would only drift —
        but they are not the same question, and a root whose name may be published while its plans
        may not is exactly the case a single overloaded key cannot express. Defaulting costs one
        accessor and keeps the config as short as reuse would have.

        Classified roots answer it the same way `public_root_names` does: personal work goes in the
        half that may have a remote, a client's root never does.
        """
        if self.classified:
            return self._personal_roots()
        return self.shareable_roots or self.public_root_names()

    def _personal_roots(self) -> tuple[str, ...]:
        """Roots open to the rest of the machine. A corporate machine is one compartment, so every
        corporate root counts; `corporate` is exclusive, so it never sits beside a client's root."""
        open_kinds = (*PERSONAL_ACTIVITIES, CORPORATE)
        names = {*self.activity, *self.ownership}
        return tuple(sorted(name for name in names if self.activity_of(name) in open_kinds))

    @property
    def has_a_tier_boundary(self) -> bool:
        """Whether plans can actually cross from one store into another here.

        Narrower than `split_by_sensitivity`, which is about the *device*: a contractor machine with
        both tiers pointed at one directory still labels its stores two ways, but has one directory,
        one link table and nothing to leak across. Every check that stops a write for crossing a
        tier asks this instead — confirmed 2026-09-28, when the device check alone refused every
        private repo's second write there, reading its own link back as a shareable one.
        """
        return len(self.stores()) > 1

    @property
    def split_by_sensitivity(self) -> bool:
        """Whether this machine keeps two stores. False on a single-employer device.

        The split exists because one machine holds several parties' work plus the user's own public
        repos, and a single store with a remote would accumulate all of it in one place. A corporate
        or employer-issued device does not have that problem: everything on it belongs to the same
        organisation, so there is no boundary for a tier to draw and the second store would be an
        empty directory that every command still has to reason about.
        """
        return self.device == CONTRACTOR

    @property
    def guarded_store(self) -> Store:
        """The store whose remotes are checked against `sanctioned_remotes`.

        The sensitive tier where the store splits, and the only store where it does not. Both hold
        material that must not reach a personal remote; the shareable tier is the one deliberately
        allowed one, gated on content by `scan` rather than on destination.
        """
        return self.sensitive_store if self.split_by_sensitivity else self.store

    @property
    def guards_remotes(self) -> bool:
        """Whether any store here must push only to a sanctioned destination.

        False on a personal machine: it holds only the user's own work, so its one store is the
        shareable kind and may have whatever remote the user gives it, gated on content by `scan`.
        """
        return self.device != PERSONAL_DEVICE

    def tier_of(self, rel: str | None) -> str:
        """Which half of the store a repo path — or the unscoped area — belongs to.

        On a work device there is one store and every root is in it. It is not the *sensitive* tier
        — that word means "must not go where the other tier goes", and there is no other tier here —
        so it answers `single`, a name no human output prints. A personal machine's one store is
        the shareable kind, so it answers that.
        """
        if not self.split_by_sensitivity:
            return self.store.tier
        if rel is None or rel == UNSCOPED_DIR:
            return SHAREABLE
        if (declared := self.declared_tier(rel)) is not None:
            return declared
        return SHAREABLE if rel.split("/")[0] in set(self.shareable_root_names()) else SENSITIVE

    def declared_tier(self, rel: str) -> str | None:
        """The `[tiers]` entry covering this path, longest prefix first, or None when none does.

        The per-clone answer to a question `shareable_roots` can only answer per root: a public
        library cloned under a client root because the client uses it, declared shareable so its
        plans join the ones its other clones write; or a client repo cloned under your own root for
        an experiment, declared sensitive so they never reach the store with a remote.
        """
        parts = rel.split("/")
        for depth in range(len(parts), 0, -1):
            if (tier := self.tiers.get("/".join(parts[:depth]))) is not None:
                return tier
        return None

    def store_of(self, tier: str) -> Store:
        """The store a tier lives in. On a work device there is one, whatever tier is asked for."""
        if not self.split_by_sensitivity:
            return self.store
        return self.store if tier == SHAREABLE else self.sensitive_store

    def store_for(self, rel: str | None) -> Store:
        """The store a repo's mirrored plans live in: its client's own store under a contractor root."""
        if rel is not None and (root := rel.split("/")[0]) in self.client_roots():
            return self.client_store(root)
        return self.store_of(self.tier_of(rel))

    def client_roots(self) -> tuple[str, ...]:
        """Roots classified as a client's, each a compartment with a store of its own.

        Only where the store splits: a client root on any other machine shape is a contradiction
        `activities` validation already refuses.
        """
        if not self.split_by_sensitivity:
            return ()
        named = {*self.activity, *self.ownership}
        return tuple(sorted(root for root in named if self.activity_of(root) == CONTRACTOR))

    def client_store(self, root: str) -> Store:
        """One client's store: its own git repository, local-only unless its remote is sanctioned.

        One store per client rather than all of them in the sensitive tier, so the isolation the
        user asked for 2026-11-25 is physical: a session in one client's root has no store path
        that reaches another client's plans, and a remote sanctioned for one reaches no other.
        """
        return Store(SENSITIVE, self.client_stores_dir / root, f"client store for {root}")

    def compartment_of(self, store: Store) -> str | None:
        """The client root a store belongs to, or None for the shareable and sensitive stores."""
        path = store.path.expanduser()
        return next((root for root in self.client_roots() if self.client_store(root).path.expanduser() == path), None)

    def guarded_stores(self) -> list[Store]:
        """Every store whose remote must be sanctioned: the sensitive one, or the only one, plus each client's."""
        if not self.guards_remotes:
            return []
        return [self.guarded_store, *(self.client_store(root) for root in self.client_roots())]

    @staticmethod
    def attachments_dir(store: Store, folder: str | None, stem: str) -> Path:
        """Where one plan's local-only attachments live: in its store, outside every tree.

        Keyed on the repository's store folder and the plan's filename stem, neither of which
        changes when the plan itself moves between the repo and the store — so absorption moves a
        markdown file and never the bytes. The store and folder are the ones routing resolved, from
        the link table where there is one, which is what keeps a private repository's evidence out
        of the store that may have a remote and lets every clone of a repository find it.
        """
        return store.path / ATTACHMENTS_DIR / (folder or UNSCOPED_DIR) / stem

    def stores(self) -> list[Store]:
        """Every distinct store on the machine, shareable first.

        Deduplicated by path: configuring both tiers to one directory is how a machine with no
        sensitive roots — or one deliberately keeping the old single-store shape — degrades, and
        every command that walks this list would otherwise report and search it twice.
        """
        if not self.split_by_sensitivity:
            return [self.store]
        found = [self.store]
        if self.sensitive_store.path.expanduser() != self.store.path.expanduser():
            found.append(self.sensitive_store)
        return found + [self.client_store(root) for root in self.client_roots()]


CONFIG_DIR = "plan-conveyor"
CONFIG_VAR = "PLAN_CONVEYOR_CONFIG"
# Both halves of the pre-2026-09-27 name, kept because the directory and the variable were derived
# from the skill's own name. `config_path` says why removing them is not free.
LEGACY_CONFIG_DIR = "plan-docs"
LEGACY_CONFIG_VAR = "PLAN_DOCS_CONFIG"


def setting(name: str) -> tuple[str, str]:
    """`$PLAN_CONVEYOR_<name>`, else the pre-rename `$PLAN_DOCS_<name>`: which one answered, and its value.

    A harness or shell exporting the old name keeps working, so nothing outside this file has to
    move first. `DEVICE` and `SESSION_REPO` kept the old prefix through the 2026-09-27 rename and
    caught up 2026-09-28, the same day the config variable's read-fallback was replaced by a
    refusal in `config_path` — a harness told to export these has had hours, not days, to move.
    Reading them costs nothing a refusal would prevent: neither guards a file that a writer would
    skeletonise over. The variable is returned so a message can name the one actually in effect.
    """
    current = f"PLAN_CONVEYOR_{name}"
    for var in (current, f"PLAN_DOCS_{name}"):
        value = os.environ.get(var, "").strip()
        if value:
            return var, value
    return current, ""


def config_path() -> Path:
    """Explicit variable, then `$XDG_CONFIG_HOME`, then `~/.config` — on every OS.

    **The Linux layout on Windows too**, since 2026-11-08: one backup and restore procedure across
    machines beat the platform's own convention. Until then the Windows default was `%APPDATA%`, so
    a config already there is used while it is the only copy, with a notice naming the move — see
    `_legacy_windows_base`. Reading past it would lay down a skeleton over an absent path, the same
    silent loss of `[private] extra` the rename paragraph below guards against.

    **The directory is named after the skill, so the 2026-09-27 rename off `plan-docs` moved it**,
    and a config still at the old directory or named by the old variable is refused, never ignored.
    The writers below lay down `CONFIG_SKELETON` whenever this path is absent, so ignoring the old
    one would answer with an empty config instead of an error — dropping `[private] extra`, whose
    terms are the ones a public-repo scan cannot derive from directory names, and the scan would
    then pass with a shorter term list and say nothing. Until 2026-09-28 both were *read* instead,
    with a note; that shim came out once this machine's instructions stopped naming the old path,
    and the refusal stays because a published skill cannot know every machine has moved. It names
    the move rather than performing it: moving a file nobody was told about is the same surprise in
    the other direction.
    """
    override = os.environ.get(CONFIG_VAR)
    if not override and os.environ.get(LEGACY_CONFIG_VAR):
        raise PlanError(
            f"${LEGACY_CONFIG_VAR} is set, and it is this skill's pre-rename variable, no longer read — "
            f"export ${CONFIG_VAR} with the same value instead"
        )
    if override:
        return Path(override).expanduser()
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        base = Path(xdg).expanduser()
    else:
        base = Path.home() / ".config"
        base = _legacy_windows_base("APPDATA", ("AppData", "Roaming"), base, Path(CONFIG_DIR) / "config.toml")
    current = base / CONFIG_DIR / "config.toml"
    legacy = base / LEGACY_CONFIG_DIR / "config.toml"
    if not current.exists() and legacy.exists():
        raise PlanError(
            f"the config is at {legacy}, this skill's pre-rename path, no longer read — move it to {current}"
        )
    return current


_LEGACY_NOTED: set[Path] = set()


def _legacy_windows_base(var: str, fallback: tuple[str, ...], base: Path, inner: Path) -> Path:
    """`base`, unless this is Windows, `base / inner` is absent, and the pre-2026-11-08 one exists.

    Until 2026-11-08 the Windows defaults were `%APPDATA%` (config) and `%LOCALAPPDATA%` (state).
    Looking there first while the Linux-layout path is still empty keeps a machine that wrote under
    the old rule working; the notice names the move rather than performing it.
    """
    if not WINDOWS or (base / inner).exists():
        return base
    root = os.environ.get(var, "").strip()
    legacy = Path(root) if root else Path.home().joinpath(*fallback)
    if not (legacy / inner).exists():
        return base
    if legacy not in _LEGACY_NOTED:
        _LEGACY_NOTED.add(legacy)
        print(
            f"note: using {legacy / inner}, this skill's pre-2026-11-08 Windows location; move it to {base / inner}",
            file=sys.stderr,
        )
    return legacy


def _rule_from_mode(mode: object, write: object, key: str) -> Rule:
    if mode not in MODES:
        raise PlanError(f"{key}: mode must be one of {', '.join(MODES)}, got {mode!r}")
    read = ("repo", "store") if mode == "both" else (str(mode),)
    # "both" writes to the repo unless told otherwise: a repo able to hold its own plans should.
    default_write = "repo" if mode == "both" else str(mode)
    target = default_write if write is None else str(write)
    if target not in read:
        raise PlanError(f"{key}: write = {target!r} is not one of the directories mode {mode!r} reads ({read})")
    return Rule(read=read, write=target)


def parse_rule(value: object, key: str) -> Rule:
    if isinstance(value, str):
        return _rule_from_mode(value, None, key)
    if isinstance(value, dict):
        unknown = sorted(k for k in value if k not in {"mode", "write"})
        if unknown:
            raise PlanError(f"{key}: unknown field(s) {unknown}; only mode and write are allowed")
        return _rule_from_mode(value.get("mode"), value.get("write"), key)
    raise PlanError(f"{key}: expected a mode string or a {{ mode, write }} table, got {type(value).__name__}")


def _rules(raw: dict[str, object], section: str) -> dict[str, Rule]:
    block = raw.get(section, {})
    if not isinstance(block, dict):
        raise PlanError(f"[{section}] must be a table of path = mode entries")
    out: dict[str, Rule] = {}
    for name, value in block.items():
        out[str(name).strip("/")] = parse_rule(value, f"{section}.{name}")
    return out


def _path_field(raw: dict[str, object], key: str, fallback: Path) -> Path:
    value = raw.get(key)
    if value is None:
        return fallback
    if not isinstance(value, str):
        raise PlanError(f"{key} must be a string path, got {type(value).__name__}")
    return Path(value).expanduser()


def _sensitive_sibling(store: Path) -> Path:
    """Where the sensitive tier goes when nothing names it: beside the shareable one, suffixed.

    Derived rather than a fixed `~/plans-sensitive` so that moving the store — or pointing
    `$PLANS_HOME` somewhere else — carries both halves, which is the only way the two stay siblings
    without the user having to set two keys.
    """
    return store.parent / f"{store.name}-{SENSITIVE}" if store.name else Path.home() / f"plans-{SENSITIVE}"


def _store_field(raw: dict[str, object], path: Path, key: str, env: str, fallback: Path, tier: str) -> Store:
    """A store, resolved once: the environment wins, then the config, then a default.

    The tier is passed in rather than derived, because it is the *device* that decides it — a work
    machine's single store is the sensitive one, and nothing about the key or the path says so.
    """
    override = os.environ.get(env)
    if override:
        return Store(tier, Path(override).expanduser(), f"${env}")
    if key in raw:
        return Store(tier, _path_field(raw, key, fallback), str(path))
    return Store(tier, fallback, "default")


def _device_field(raw: dict[str, object]) -> str:
    """Which kind of machine this is. Defaults to `contractor`, which is the cautious answer.

    Defaulting to the split rather than to the simple shape is deliberate: guessing `work` on a
    machine that does hold several parties' work would put a client's plans in a store the user
    believes is safe to push. Guessing `contractor` on a single-employer machine costs an empty
    directory and a line of output. The failure modes are not symmetric, so the default follows the
    one that cannot leak.
    """
    value = setting("DEVICE")[1] or _device_from_activities(raw) or raw.get("device") or CONTRACTOR
    if value not in DEVICES:
        raise PlanError(f"device must be one of {', '.join(DEVICES)}, got {value!r}")
    return str(value)


def _device_from_activities(raw: dict[str, object]) -> str | None:
    """`work` for a corporate machine, `contractor` for any other answered set, None when unanswered.

    `activities` supersedes `device`: it asks what the machine holds rather than what it is, and the
    store shape follows from the answer, so a machine onboarded with activities is never asked both.
    """
    activities = _activities_field(raw)
    if not activities:
        return None
    if CORPORATE in activities:
        return WORK
    return CONTRACTOR if CONTRACTOR in activities else PERSONAL_DEVICE


def _activities_field(raw: dict[str, object]) -> tuple[str, ...]:
    """`activities`: a subset of ACTIVITIES, with `corporate` only ever on its own."""
    found = _strings(raw.get("activities"), "activities")
    unknown = [item for item in found if item not in ACTIVITIES]
    if unknown:
        raise PlanError(f"activities: {unknown} not among {', '.join(ACTIVITIES)}")
    if CORPORATE in found and len(set(found)) > 1:
        raise PlanError(
            "activities: corporate is exclusive — a corporate machine holds one organisation's work and "
            "nothing else, so it cannot sit beside another activity"
        )
    return tuple(dict.fromkeys(found))


def _classification(raw: dict[str, object], activities: tuple[str, ...]) -> tuple[dict[str, str], dict[str, str]]:
    """`[ownership]` and `[activity]`, per root, checked against each other and against the machine.

    Refused at load time like every other value here, because `config set` re-reads and restores on
    a rejection — and an activity the machine does not hold is a misclassification, not a typo.
    """
    ownership = {name.strip("/"): str(value) for name, value in _table(raw, "ownership").items()}
    for name, value in ownership.items():
        if value not in OWNERSHIPS:
            raise PlanError(f'ownership."{name}" = {value!r}: ownership is "{OWN}" or "{SHARED}"')
    activity = {name.strip("/"): str(value) for name, value in _table(raw, "activity").items()}
    for name, value in activity.items():
        if value not in ACTIVITIES:
            raise PlanError(f'activity."{name}" = {value!r}: an activity is one of {", ".join(ACTIVITIES)}')
        if activities and value not in activities:
            raise PlanError(
                f'activity."{name}" = {value!r}, but this machine\'s activities are {", ".join(activities)} — '
                f"add it there first, or classify the root as one of those"
            )
    return ownership, activity


def _answered(raw: dict[str, object]) -> dict[str, str]:
    return {name: str(value) for name, value in _table(raw, "answered").items()}


def load_config() -> Config:
    path = config_path()
    raw: dict[str, object] = {}
    if path.is_file():
        try:
            with path.open("rb") as handle:
                raw = tomllib.load(handle)
        except tomllib.TOMLDecodeError as exc:
            raise PlanError(f"{path}: {exc}") from exc

    device = _device_field(raw)
    # A work device has one store and it is neither half of a split: the whole machine belongs to one
    # organisation, so there is no boundary for a tier to draw. The tier is stamped here, at the one
    # place that knows the device, rather than re-derived by every reader.
    store = _store_field(
        raw, path, "store", "PLANS_HOME", Path.home() / "plans", SINGLE if device == WORK else SHAREABLE
    )
    sensitive = _store_field(
        raw, path, "sensitive_store", "PLANS_SENSITIVE_HOME", _sensitive_sibling(store.path), SENSITIVE
    )

    default = raw.get("default")
    activities = _activities_field(raw)
    ownership, activity = _classification(raw, activities)
    onboarded = raw.get("onboarded")
    return Config(
        activities=activities,
        ownership=ownership,
        activity=activity,
        answered=_answered(raw),
        onboarded=None if onboarded is None else str(onboarded),
        client_terms={
            name.strip("/"): _strings(value, f"private_terms.{name}")
            for name, value in _table(raw, "private_terms").items()
        },
        # Beside the store by default, like the sensitive tier, so moving the store moves them too.
        client_stores_dir=_path_field(raw, "client_stores", store.path.parent / f"{store.path.name}-clients"),
        path=path,
        exists=path.is_file(),
        device=device,
        projects_root=_path_field(raw, "projects_root", Path.home() / "projects"),
        store=store,
        sensitive_store=sensitive,
        default=None if default is None else parse_rule(default, "default"),
        roots=_rules(raw, "roots"),
        repos=_rules(raw, "repos"),
        orgs=_rules(raw, "orgs"),
        own_accounts=_strings(raw.get("own_accounts"), "own_accounts"),
        public_roots=_strings(raw.get("public_roots"), "public_roots"),
        shareable_roots=_strings(raw.get("shareable_roots"), "shareable_roots"),
        sanctioned_remotes=_sanctioned_remotes(raw.get("sanctioned_remotes")),
        private_extra=_strings(_table(raw, "private").get("extra"), "private.extra"),
        private_ignore=_strings(_table(raw, "private").get("ignore"), "private.ignore"),
        about={str(key): str(value) for key, value in _table(raw, "about").items()},
        idea_limit=_int_field(_table(raw, "view"), "idea_limit", DEFAULT_IDEA_LIMIT, "view"),
        commit_limit_kb=_int_field(
            _table(raw, "attachments"), "commit_limit_kb", DEFAULT_COMMIT_LIMIT_KB, "attachments"
        ),
        tiers=_tiers(raw),
        sync=_sync_field(raw),
        archive_stores=tuple(name.strip("/") for name in _strings(raw.get("archive_stores"), "archive_stores")),
    )


def _sync_field(raw: dict[str, object]) -> str:
    """`sync`: off, manual or auto, refused otherwise — a misspelt mode must not read as `off`."""
    value = raw.get("sync", SYNC_OFF)
    if value not in SYNC_MODES:
        raise PlanError(f"sync must be one of {', '.join(SYNC_MODES)}, got {value!r}")
    return str(value)


def _tiers(raw: dict[str, object]) -> dict[str, str]:
    """`[tiers]`: path under `projects_root` -> "shareable" | "sensitive", refused otherwise.

    Refused at load time rather than ignored, because a misspelt value that silently fell back to
    the root's tier would leave a clone declared private writing into the store with a remote.
    """
    found: dict[str, str] = {}
    for name, value in _table(raw, "tiers").items():
        if value not in (SHAREABLE, SENSITIVE):
            raise PlanError(f'tiers."{name}" = {value!r}: a tier is "{SHAREABLE}" or "{SENSITIVE}"')
        found[name.strip("/")] = str(value)
    return found


def _int_field(raw: dict[str, object], key: str, fallback: int, table: str) -> int:
    value = raw.get(key)
    if value is None:
        return fallback
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise PlanError(f"{table}.{key} must be a non-negative integer, got {value!r}")
    return value


def _table(raw: dict[str, object], key: str) -> dict[str, object]:
    block = raw.get(key, {})
    if not isinstance(block, dict):
        raise PlanError(f"[{key}] must be a table")
    return {str(name): value for name, value in block.items()}


def _sanctioned_remotes(value: object) -> tuple[str, ...]:
    """Destinations the guarded store may push to, each naming a host or a filesystem path.

    Refused at load time — which is where `config set` catches it, since that command re-reads the
    file and restores it on a rejection — because the mistake this guards is silent. `own_accounts`
    matches a bare account name on **any** host, deliberately, so one entry covers github.com and an
    enterprise instance; reusing that shape here would be the exact hole the check exists to close,
    since a bare name cannot tell `<corp-host>/<you>` from `github.com/<you>` and only one of those
    is inside the boundary. The config would be well-formed and the check would pass.
    """
    entries = _strings(value, "sanctioned_remotes")
    for entry in entries:
        if entry.startswith(("/", "~", ".")) or "/" in entry:
            continue
        raise PlanError(
            f"sanctioned_remotes entry {entry!r} names no host, so it cannot tell your account on "
            "the organisation's host from the same name on a public one. Write <host>/<owner>, or "
            "<host>/ for a whole instance, or a path beginning with / or ~ for a drive or a NAS."
        )
    return entries


def _strings(value: object, key: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise PlanError(f"{key} must be a list of strings")
    return tuple(str(item) for item in value)


# --------------------------------------------------------------------------------------------
# routing


class PlanDir(NamedTuple):
    """One directory a session can read plans from, under the name that directory goes by.

    A `NamedTuple` rather than a frozen dataclass because it replaces a bare `(where, path)` pair
    that is already unpacked positionally at every call site: the positional surface exists whether
    or not it is named, so naming it costs nothing and reaches no caller.
    """

    where: str  # repo | store | unscoped
    path: Path


@dataclass(frozen=True)
class Routing:
    verdict: str  # ok | needs-decision
    reason: str
    repo_root: Path | None
    rel: str | None
    rule: Rule | None
    source: str
    store_dir: Path | None
    # Who the repository belongs to, read once here so nothing downstream shells out again. None
    # means no remote — a local clone, which is "no evidence" and never "not yours".
    remote: Remote | None = None
    # Which store, and which folder in it, hold this repository's plans — `store_dir` is the two
    # joined. Every command that reads or writes a store-held plan, or keys an attachment, takes the
    # store from here rather than re-deriving it from `rel`: the folder is recorded in the store's
    # link table and is no longer the clone path, so a second derivation would disagree.
    store: Store | None = None
    folder: str | None = None
    identity: str | None = None  # what `repo:` records, and the link table's key
    linked: bool = False  # the folder came from the link table, not the clone path's default
    note: str = ""  # one line worth showing on `where` — a case-only match, a stricter store
    refusal: str = ""  # non-empty: a store write must stop with this message; reads still work

    def require_store_write(self) -> None:
        """Stop a write into the store while its folder is undecided or unsafe. Reads never call this."""
        if self.refusal:
            raise NeedsDecision(self.refusal, explained=True)

    @property
    def tier_label(self) -> str:
        """`shareable` or `private` for the store this repository's plans live in, for a person."""
        return TIER_WORDS.get(self.store.tier, self.store.tier) if self.store else "(no store)"

    @property
    def repo_dir(self) -> Path | None:
        """This repo's own `plans/`, or None when the path resolved to no repository at all.

        Derived rather than stored: it was always `repo_root / "plans"` and never anything else, so
        a field could only ever disagree with `repo_root`.
        """
        return None if self.repo_root is None else self.repo_root / "plans"

    def dir_for(self, where: str) -> Path | None:
        """The directory a location *name* refers to, or None if this repo has no such directory.

        The one string-keyed door left, and it exists because the names come from outside the
        process — `read`/`write` in the config file, `--to` on the command line. Everything already
        holding a `Routing` reaches for `repo_dir`/`store_dir` instead, where a typo is an error a
        checker catches rather than a runtime `KeyError`.
        """
        if where == "repo":
            return self.repo_dir
        if where == "store":
            return self.store_dir
        return None

    @property
    def writes_refused(self) -> bool:
        """Whether this repository's own route is a store write that a link decision has stopped."""
        return bool(self.refusal and self.rule and self.rule.write == "store")

    @property
    def write_dir(self) -> Path:
        if self.rule is None or self.verdict != "ok":
            raise PlanError(self.reason)
        if self.writes_refused:
            raise NeedsDecision(self.refusal, explained=True)
        target = self.dir_for(self.rule.write)
        if target is None:
            raise PlanError(f"this repo has no {self.rule.write!r} directory to write to")
        return target

    def read_dirs(self) -> list[PlanDir]:
        if self.rule is None:
            return []
        return [PlanDir(where, found) for where in self.rule.read if (found := self.dir_for(where)) is not None]


# The questions about a repository that one short command may ask over and over.
REMEMBERED = (
    ("rev-parse",),
    ("rev-list", "--max-parents=0"),
    ("symbolic-ref",),
    ("merge-base",),
    ("worktree", "list"),
)
_remembered: dict[tuple[tuple[str, ...], str], str | None] | None = None


@contextlib.contextmanager
def remembered() -> Generator[None]:
    """Each of the `REMEMBERED` questions is asked of git once inside this. Only for a command that ends in
    seconds and moves no ref itself: a process that lives on would answer from what is no longer so."""
    global _remembered  # noqa: PLW0603 - one memory for the process, and none outside this block
    before, _remembered = _remembered, {}
    try:
        yield
    finally:
        _remembered = before


def git(
    args: list[str], cwd: Path, env: dict[str, str] | None = None, timeout: int = 15, silence_stops: bool = False
) -> str | None:
    """Run a git command, returning its stdout, or None if git failed or is unavailable.

    `silence_stops` is for a question whose None would be read as an answer: a git that did not
    finish in time raises `PlanError` instead.

    Decoded as UTF-8 by name, with `errors="replace"`, never by the locale: on Windows the locale
    is cp1252, so a plan, a diff or a log holding any byte cp1252 leaves undefined killed the
    reader thread, `stdout` came back None and the `.strip()` below raised. Measured 2026-11-27..29
    in scan and commit; `tests/unit/test_script_encoding.py` now refuses the shape in every script.

    [PITFALL: **this signals failure with a falsy value, and `""` is also falsy.** A successful
    command with no output and a failed one are one `if not result:` apart, which is the shape the
    Python conventions rule out for exactly this reason. It is kept because nearly every call here
    genuinely wants "the answer, or nothing" — an absent remote, an unmatched grep — and raising at
    each of those would be noise.

    Where the difference decides something, the caller must ask a second question rather than read
    the falsy value. `head_commit` below is the worked example: `rev-parse HEAD` fails identically
    on a repository with no commits and on one that is broken, and treating the first reading as
    the second builds a parentless commit that orphans the history it meant to extend. Any new
    caller whose behaviour branches on emptiness belongs in that shape, not in an `or`.]
    """
    asked = None
    if _remembered is not None and env is None and any(tuple(args[: len(one)]) == one for one in REMEMBERED):
        asked = (tuple(args), str(cwd))
        if asked in _remembered:
            return _remembered[asked]
    try:
        done = subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=timeout,
            env=None if env is None else {**os.environ, **env},
        )
    except subprocess.TimeoutExpired as error:
        if silence_stops:
            raise PlanError(
                f"git gave no answer in {timeout} s (`git {' '.join(args)}` in {cwd}) — nothing is wrong with the "
                "repository that this can tell, so run the command again when the machine is less busy"
            ) from error
        return None
    except (OSError, subprocess.SubprocessError):
        return None
    answer = done.stdout.strip() if done.returncode == 0 else None
    if asked is not None and _remembered is not None:  # only what git answered: a timeout is asked again
        _remembered[asked] = answer
    return answer


def head_commit(repo: Path) -> str | None:
    """The commit `HEAD` points at, or None **only** when the branch is genuinely unborn.

    `git rev-parse HEAD` exits 128 for a repository with no commits yet *and* for every other
    failure — a corrupt object store, a missing permission, a path that is not a repository at all.
    So the obvious `git(...) or None` cannot tell a fresh store from a broken one, and a caller that
    reads None as "no parent" builds a parentless commit and orphans every commit before it.

    `git()` returns `""` for a command that succeeded with no output and `None` for one that failed,
    and that difference is the whole check: `rev-list --all` is empty on a repository with no
    commits and non-empty otherwise, so an empty answer confirms unborn while a failure stays a
    failure. This is the concrete cost of a helper that signals failure with a falsy value, which is
    why the distinction is made here rather than at each call site.
    """
    head = git(["rev-parse", "--verify", "--quiet", "HEAD"], repo)
    if head:
        return head
    existing = git(["rev-list", "-n", "1", "--all"], repo)
    if existing is None:
        raise PlanError(f"{repo}: git could not be read — not a repository, or unreadable")
    if existing:
        raise PlanError(
            f"{repo}: has commits but HEAD does not resolve — refusing to commit onto a detached or broken HEAD"
        )
    return None


def commit_paths(repo: Path, paths: Sequence[Path], message: str) -> str:
    """Commit exactly these files, through a private index, so no parallel session's work rides along.

    Every session on this machine writes to one store with **one** git index, and the convention's
    own rule — commit the moment the plan is written — puts several of them inside that window at
    once. Measured 2026-08-29: twice in one session a `git add` was swept into another session's
    commit, which reported "nothing added to commit" and read like the add had failed. The content
    was never wrong; the message described a different change than the diff it carried.

    A trailing pathspec on `git commit` bounds one direction. This closes it properly by building
    the commit with plumbing against `GIT_INDEX_FILE`, so the shared index is read but never used
    to decide what the commit contains:

        read-tree HEAD → add just these paths → write-tree → commit-tree → update-ref

    The shared index is still updated for those paths first, deliberately. Without it HEAD would
    carry files the index does not, and `git status` would show staged deletions to every other
    session in that tree. Adding known paths is what the old advice did anyway; what changes is
    that the *commit* is built from HEAD plus those paths, rather than from whatever the shared
    index happened to hold.

    **Several paths rather than one, since 2026-09-09.** The one-file signature made an absorption
    into N commits for one logical change, and four sessions met that: two argued their way to
    `git -C <store> commit -- <dir>` on the correct reasoning that a pathspec commit does not ship
    the index, one paid the cost as two commits with two messages for one absorption, and one hit
    the plural at seven. A rule stating a *mechanism* can be argued around by anyone who accepts it,
    and this is the same mechanism with a loop — so the reasoning that produced the deviation now
    produces the command instead.
    """
    rels = [path.relative_to(repo).as_posix() for path in paths]
    for path, rel in zip(paths, rels, strict=True):
        # Retirement commits a path that no longer exists, so "stage it" means "stage its removal",
        # and the shared index may already have it. `git add -- <path>` does record a removal — but
        # only while the index still holds the entry to match; once `git rm` has staged the deletion
        # there is nothing left for the pathspec to match and the same command is a fatal error.
        # Measured 2026-09-01: both are ordinary halfway points of the retirement procedure, so both
        # must work. The private index below needs no such care: it is read from HEAD, which still
        # has the file.
        already_removed = not path.exists() and bool(git(["diff", "--cached", "--name-only", "--", rel], repo))
        if not already_removed and git(["add", "--", rel], repo) is None:
            raise PlanError(f"could not stage {rel} in {repo}")

    # HEAD is moved only from the value the commit was built on. Until 2026-12-09 `update-ref` ran
    # without an expected old value, so a parallel session's commit landing between reading HEAD and
    # moving it was dropped from the branch, reachable only through the reflog (reproduced). Now git
    # refuses that move, and the commit is rebuilt on the new HEAD, a few times at most.
    for _ in range(COMMIT_RETRIES):
        head = head_commit(repo)
        commit = _commit_on(repo, head, rels, message)
        if git(["update-ref", "HEAD", commit, head or ""], repo) is not None:
            return commit
    raise PlanError(
        f"HEAD in {repo} kept moving while committing {', '.join(rels)}: another session is committing "
        "there. Nothing was lost; run the same command again."
    )


COMMIT_RETRIES = 3


def _commit_on(repo: Path, head: str | None, rels: list[str], message: str) -> str:
    """A commit of HEAD plus `rels`, built through a private index, not yet on any branch."""
    with tempfile.TemporaryDirectory() as tmp:
        env = {"GIT_INDEX_FILE": str(Path(tmp) / "index")}
        if head and git(["read-tree", head], repo, env) is None:
            raise PlanError(f"could not read HEAD into a private index in {repo}")
        # One `add` for the whole set rather than one per path: git applies them to the private index
        # atomically enough that a half-staged tree cannot be written, and a partial commit here
        # would be the very thing this function exists to prevent.
        if git(["add", "--", *rels], repo, env) is None:
            raise PlanError(f"could not stage {', '.join(rels)} into a private index in {repo}")
        tree = git(["write-tree"], repo, env)
    if not tree:
        raise PlanError(f"could not write a tree for {', '.join(rels)} in {repo}")
    # `commit-tree` records whatever tree it is given, an unchanged one included, where `git commit`
    # would refuse. So an empty commit was not an error here, and that is what let a path resolved in
    # the wrong repository report `committed:` on a commit that changed nothing (2026-09-12). No plan
    # commit is legitimately empty.
    if head and tree == git(["rev-parse", f"{head}^{{tree}}"], repo):
        raise PlanError(
            f"nothing to commit: {', '.join(rels)} already match HEAD in {repo}.\n"
            "  If you meant a change elsewhere — an absorption's removal is in the store — name that path."
        )
    parents = ["-p", head] if head else []
    commit = git(["commit-tree", tree, *parents, "-m", message], repo)
    if not commit:
        raise PlanError(f"could not create a commit for {', '.join(rels)} in {repo}")
    return commit


def repo_root_of(start: Path) -> Path | None:
    top = git(["rev-parse", "--show-toplevel"], start, silence_stops=True)
    return Path(top) if top else None


@dataclass(frozen=True)
class Remote:
    """Who a repository belongs to, read from its own remote rather than from where it was filed.

    A directory name is a filing convention — one person's `github.com-acme` is another's `work/` —
    while the remote is the repository's own answer, and it is the only one that stays true when a
    clone is moved. Everything about ownership in this file is decided from here.
    """

    url: str
    host: str
    owner: str
    name: str

    @property
    def org(self) -> str:
        """`<host>/<owner>`: the key an `[orgs]` rule and an `own_accounts` entry match on."""
        return f"{self.host}/{self.owner}" if self.host and self.owner else ""


def parse_remote(url: str) -> Remote | None:
    """A remote URL split into host, owner and name — or None when it names no organisation.

    Three shapes reach this, and only the first two carry ownership:

        https://github.com/owner/repo.git      ssh://git@host:2222/owner/repo
        git@github.com:owner/repo.git          the scp-like form no URL parser accepts
        /srv/git/repo.git   ../sibling         a local path: a remote with no owner at all

    The owner is every path segment *before* the last, so a GitLab subgroup
    (`group/subgroup/repo`) and an Azure DevOps project (`org/project/_git/repo`) both come back
    whole instead of collapsing to their first segment. A local clone returns None rather than a
    Remote with empty fields: absence of evidence has to be distinguishable from evidence of a
    nameless owner, because the ownership check refuses to fire on the first and would on the second.
    """
    text = url.strip()
    if not text:
        return None
    if "://" in text:
        parts = urlsplit(text)
        if parts.scheme == "file" or not parts.hostname:
            return None
        host, path = parts.hostname, parts.path
    else:
        match = SCP_REMOTE_RE.match(text)
        if match is None:
            return None  # a local path: no colon, so nothing claims to be a host
        host, path = match.group("host"), match.group("path")
        # `C:\src\repo` matches the scp-like shape exactly, and a drive letter is not a hostname.
        # One character before the colon is never a real host, so the test is exact rather than
        # platform-dependent — a Windows path must not read as a repo owned by an org called "C".
        if len(host) == 1:
            return None
    segments = [seg for seg in path.strip("/").split("/") if seg and seg not in REMOTE_PATH_NOISE]
    if not segments:
        return None
    return Remote(url=text, host=host.lower(), owner="/".join(segments[:-1]), name=segments[-1].removesuffix(".git"))


def remote_urls(repo: Path) -> dict[str, str]:
    """Every remote's URL by name, in one git call.

    `git config --get-regexp` rather than `git remote` followed by `git remote get-url`, because
    `doctor` and `orgs` ask this of every repo on the machine: two subprocesses each is the
    difference between a diagnostic that runs and one nobody waits for.
    """
    if (read := _remote_urls_from_file(repo)) is not None:
        return read
    listed = git(["config", "--get-regexp", r"^remote\..*\.url$"], repo)
    urls: dict[str, str] = {}
    for line in (listed or "").splitlines():
        key, _, url = line.partition(" ")
        if url.strip():
            urls[key.removeprefix("remote.").removesuffix(".url")] = url.strip()
    return urls


REMOTE_SECTION = re.compile(r'^\s*\[\s*remote\s+"((?:[^"\\]|\\.)*)"\s*\]\s*$')
OTHER_SECTION = re.compile(r"^\s*\[")
URL_LINE = re.compile(r"^\s*url\s*=\s*(.*?)\s*$", re.IGNORECASE)


def _remote_urls_from_file(repo: Path) -> dict[str, str] | None:
    """The remotes in `<repo>/.git/config`, read as a file; None whenever git must be asked instead.

    A git subprocess costs about 32 ms on Windows, and `doctor` asked for every repo's remotes about
    100 times on a 50-repo machine, twice over (2026-12-09). The file answers the same question
    in a fraction of a millisecond. Anything this simple reading cannot be sure of — a worktree's
    `.git` file, an `[include]`, a quoted or continued value — falls back to git, which is the
    authority.
    """
    config = repo / ".git" / "config"
    try:
        text = config.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    urls: dict[str, str] = {}
    current: str | None = None
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", ";")):
            continue
        if (section := REMOTE_SECTION.match(line)) is not None:
            current = section.group(1)
            continue
        if OTHER_SECTION.match(line):
            if stripped.lower().startswith(("[include", "[includeif")):
                return None
            current = None
            continue
        if current is not None and (url := URL_LINE.match(line)) is not None:
            value = url.group(1)
            if value.startswith('"') or value.endswith("\\") or ";" in value or " #" in value:
                return None
            urls.setdefault(current, value)
    return urls


def remote_of(repo: Path) -> Remote | None:
    """The repository's remote, `origin` for preference.

    A repo with no remote at all answers None, which every caller reads as "no evidence" rather than
    as "not yours".
    """
    urls = remote_urls(repo)
    chosen = urls.get("origin") or next((urls[name] for name in sorted(urls)), None)
    return parse_remote(chosen) if chosen else None


def _path_covers(entry: str, url: str) -> bool:
    """Whether a local-path remote lies at or under a sanctioned path entry, case-folded on Windows."""

    def norm(value: str) -> list[str]:
        parts = [part for part in re.split(r"[\\/]+", str(Path(value).expanduser())) if part]
        return [part.lower() for part in parts] if WINDOWS else parts

    wanted, got = norm(entry), norm(url)
    return bool(wanted) and got[: len(wanted)] == wanted


def remote_is_sanctioned(url: str, entries: Sequence[str]) -> bool:
    """Whether a remote URL is one of the destinations this machine has recorded as sanctioned.

    Two shapes, because a destination has two shapes. A host entry is matched segment-wise against
    the URL's parsed identity — `<host>`, `<host>/<owner>` or `<host>/<owner>/<repo>` — so one entry
    can cover a whole instance, one namespace on it, or a single repository, and the ssh, scp-like
    and https spellings of the same destination all normalise to the same answer. A path entry
    (`/media/backup`, `~/drive`) is matched as a path prefix, because `parse_remote` returns None
    for a local path and for `file://` — deliberately — and that is exactly the shape a drive or a
    NAS arrives in.

    Unmatched is the safe direction: an entry written wrongly leaves the remote unsanctioned, so the
    check warns about a destination that is in fact fine, rather than passing one that is not.
    """
    remote = parse_remote(url)
    identity = [remote.host, *(seg for seg in remote.owner.split("/") if seg), remote.name] if remote else []
    for entry in entries:
        if entry.startswith(("/", "~", ".")) or re.match(r"^[A-Za-z]:[\\/]", entry):
            # Compared as paths, segment by segment. As strings, `/media/backup` also sanctioned
            # `/media/backup-evil`, and on Windows `Path()` turned the entry's `/` into `\` so no
            # URL ever matched; a drive-letter entry was taken for a host (2026-12-09).
            if _path_covers(entry, url.removeprefix("file://")):
                return True
            continue
        wanted = [segment.lower() for segment in entry.split("/") if segment]
        if identity and [segment.lower() for segment in identity[: len(wanted)]] == wanted:
            return True
    return False


class RuleMatch(NamedTuple):
    """The rule that decided a repo's route, and the config entry it came from."""

    rule: Rule | None
    source: str


def _org_rule(cfg: Config, remote: Remote | None) -> RuleMatch:
    """An `[orgs]` entry for this repo's remote owner, `<host>/<owner>` before the bare owner."""
    if remote is None or not remote.owner:
        return RuleMatch(None, "no rule")
    lowered = {name.strip().lower(): (name, rule) for name, rule in cfg.orgs.items()}
    for key in (remote.org, remote.owner):
        found = lowered.get(key.lower())
        if found is not None:
            return RuleMatch(found[1], f'orgs entry "{found[0]}"')
    return RuleMatch(None, "no rule")


def _device_fallback(cfg: Config, remote: Remote | None) -> RuleMatch:
    """The answer when nothing in the config matched — which one it is depends on the machine.

    A **work** device holds one organisation's repos, and an organisation almost always has its own
    tracker: a plan belongs in the central store unless the repo is one of the user's own, which on
    an enterprise instance is an *account* rather than a host. So the fallback there is `store`, with
    `own_accounts` carving out the personal repos. Asked for by the user 2026-09-07.

    A **contractor** device keeps the documented behaviour: no rule matched means the agent asks.
    That is the answer that cannot write a `plans/` directory into somebody else's repository, and
    the reason the change above is scoped to the device where "everything belongs to the org" is
    true by construction rather than applied to every machine.
    """
    if cfg.device != WORK:
        return RuleMatch(None, "no rule")
    if cfg.owns(remote):
        return RuleMatch(Rule(("repo",), "repo"), WORK_OWN_SOURCE)
    return RuleMatch(Rule(("store",), "store"), WORK_DEFAULT_SOURCE)


OWNERSHIP_SHARED_SOURCE = "shared ownership"
OWNERSHIP_FOREIGN_SOURCE = "a clone of another owner's repo under your own root"
OWNERSHIP_EXISTING_SOURCE = "your own repo, which already keeps plans/"
OWNERSHIP_STORE_SOURCE = "your own repo, which already keeps plans in the store"
OWNERSHIP_UNDECIDED_SOURCE = "your own repo, not decided yet"


def repo_ownership(cfg: Config, rel: str | None, remote: Remote | None) -> str | None:
    """`own` or `shared` for one repo, from its root's classification — None while unclassified.

    The remote overrides an `own` root: a clone of somebody else's repository filed under your own
    root is still theirs, which is the case `[orgs]` and `foreign_org_refusal` exist for. Only where
    `own_accounts` is set, since without it every owner reads as foreign.
    """
    if rel is None:
        return None
    kind = cfg.ownership.get(rel.split("/")[0])
    if kind != OWN:
        return kind
    if cfg.own_accounts and remote is not None and remote.owner and not cfg.owns(remote):
        return SHARED
    return OWN


def _ownership_rule(cfg: Config, rel: str | None, remote: Remote | None) -> RuleMatch | None:
    """Ownership decides where a classified root's plans go.

    - `shared` — an organisation with its own tracker: always the store.
    - `own` — the user's choice, **per repo**, asked the first time that repo gets a plan. A repo
      that already keeps a committed `plans/` directory made that choice before this existed, so
      it is honoured rather than asked again; a root-wide `[roots]` rule no longer answers for
      repos that never chose. Asked for by the user 2026-11-25: plans in an own repo "should still
      be an explicit choice for each".

    None for an unclassified root, which keeps the `[roots]`/`default` behaviour it always had.
    """
    kind = repo_ownership(cfg, rel, remote)
    if kind is None or rel is None:
        return None
    store_only = Rule(("store",), "store")
    if kind == SHARED:
        foreign = cfg.ownership.get(rel.split("/")[0]) == OWN
        return RuleMatch(store_only, OWNERSHIP_FOREIGN_SOURCE if foreign else OWNERSHIP_SHARED_SOURCE)
    if holds_plans(cfg.projects_root / rel / "plans"):
        return RuleMatch(Rule(("repo",), "repo"), OWNERSHIP_EXISTING_SOURCE)
    return RuleMatch(None, OWNERSHIP_UNDECIDED_SOURCE)


def match_rule(cfg: Config, rel: str | None, remote: Remote | None = None) -> RuleMatch:
    """Most specific first: a `[repos]` entry, this remote's `[orgs]` entry, the longest `[roots]`
    prefix, `default`, then the device's own fallback.

    `[orgs]` sits above `[roots]` because the two answer different questions and only one of them is
    about the repository: a root is the directory a clone was filed under, an org is who the clone
    belongs to. Where they disagree — one repo from somebody else's organisation sitting under a
    root routed `repo` — the remote is right and the directory is a coincidence.

    `remote` is optional and defaults to None, which asks the same question about a *path* rather
    than about a repository. `doctor` uses that form to say what a root's rule is, where no one repo
    is in question; every routing decision passes the real remote.
    """
    if rel is not None and rel in cfg.repos:
        return RuleMatch(cfg.repos[rel], f'repos entry "{rel}"')
    org = _org_rule(cfg, remote)
    if org.rule is not None:
        return org
    if (owned := _ownership_rule(cfg, rel, remote)) is not None:
        return owned
    if rel is not None:
        parts = rel.split("/")
        for depth in range(len(parts) - 1, 0, -1):
            prefix = "/".join(parts[:depth])
            if prefix in cfg.roots:
                return RuleMatch(cfg.roots[prefix], f'roots entry "{prefix}"')
    if cfg.default is not None:
        return RuleMatch(cfg.default, "default")
    return _device_fallback(cfg, remote)


def foreign_org_refusal(cfg: Config, remote: Remote | None, rel: str | None, source: str) -> str:
    """Why a repo belonging to somebody else's organisation may not get a `plans/` directory yet.

    An organisation almost always has its own work tracker, so a `plans/` directory committed into
    its repository is a convention nobody there agreed to — and the commit is public inside that
    organisation the moment it is pushed. That makes it a decision rather than a default, which is
    the whole of this check: it refuses, names the organisation, and prints the line that records
    the answer either way.

    Two things deliberately do **not** trigger it. A repo with no remote is local, so there is
    nobody to have agreed or objected — absence of evidence is not evidence. And with
    `own_accounts` unset every owner reads as foreign, so the check would fire on every repo on the
    machine at once, which is how a check gets configured away rather than answered.

    Returns the reason, or "" when there is nothing to refuse.
    """
    if not cfg.own_accounts or remote is None or not remote.owner or cfg.owns(remote):
        return ""
    if source.startswith(("repos entry", "orgs entry")):
        return ""  # already decided — for this repo, or for this whole organisation
    return (
        f"{rel or 'this repo'} has remote {remote.url} — owner {remote.org}, which is not one of "
        f"your own accounts ({', '.join(cfg.own_accounts)}) — and {source} would commit a plans/ "
        f"directory into it. Organisations keep their own trackers, so this is a decision rather "
        f"than a default: config set orgs.{remote.org} store  (or repo, if that organisation "
        f"keeps plans in its repos)"
    )


# --------------------------------------------------------------------------------------------
# repository identity, and the link table that says which store folder holds a repository's plans

# Which folder in a store holds a repository's plans is **recorded**, never derived from where one
# clone of it happens to sit. Keying on the clone path gave every parallel clone of one repository
# its own folder, each blind to the others' plans — measured 2026-09-28 on a machine with three
# clones of one repository in per-purpose wrapper directories. The table is a file in the store's
# own git rather than a config key, because it describes the store and has to travel with it to a
# second machine; the config file is a statement about one machine's clones.
LINKS_FILE = "repos.toml"
LOCAL_IDENTITY = "local:"
FILE_IDENTITY = "file://"
# Enough of the root commit's sha to be unique among one person's repositories by a wide margin,
# short enough to read in a message.
ROOT_COMMIT_CHARS = 12


def remote_identity(remote: Remote) -> str:
    """`<host>/<owner>/<repo>`: one repository's name however it was cloned — ssh, scp-like or https.

    Spelling kept as the remote gives it, because it is read by people in `repo:` and in the table.
    Two identities are compared with `identity_key`, never with `==`.
    """
    return "/".join(part for part in (remote.host, remote.owner, remote.name) if part)


def identity_key(identity: str) -> str:
    """What two identities are compared by.

    A hosted remote ignores letter case — GitHub serves `TheodoreAD/x` and `theodoread/x` as one
    repository, and a clone typed from memory gets the second — so an exact comparison would split
    one repository into two folders, the failure the link table exists to remove. A `file://` path
    compares exactly, because a Linux path is case-sensitive. `local:` is lowercase hex either way.
    Kept as the spelling rather than lowercased on write: the user chose readability, 2026-09-28.
    """
    return identity if identity.startswith(FILE_IDENTITY) else identity.casefold()


def first_commit_identity(repo: Path) -> str | None:
    """`local:<sha>` of the repository's first commit, or None when it has no commits yet.

    The identity of a repository with no hosted remote. Every clone shares it, including a clone of
    a clone whose origin is a local path, and a move or rename does not change it — a `file://` path
    has neither property, which is the exact failure a path key had. Several root commits (merged
    histories) resolve to the lexically smallest, so the answer does not depend on git's order.

    Read from HEAD's history rather than `--all`: remote-tracking refs differ between clones, and
    one fetched orphan branch would otherwise change the answer. The cost is an orphan branch being
    *checked out*, which is rare enough in a repo with no remote to accept.
    """
    roots = git(["rev-list", "--max-parents=0", "HEAD"], repo)
    if not roots:
        return None
    return LOCAL_IDENTITY + min(roots.split())[:ROOT_COMMIT_CHARS]


@dataclass(frozen=True)
class CloneIdentity:
    """Every answer one checkout gives to "which repository am I", before any table is consulted.

    Unresolved on purpose. Which of these is *the* identity depends on the link table when the clone
    has several remotes and none called `origin`, and that lookup is the table's job, not this one's.
    """

    root: Path  # the checkout, or the main checkout when this is a linked worktree
    origin: str | None  # `origin`'s identity, when it names a hosted repository
    remotes: tuple[tuple[str, str], ...]  # every other hosted remote as (name, identity), sorted
    # `local:<sha>`, or None with no commits yet. Read on first use, not at construction: it costs a
    # `git rev-list` (about 30 ms on Windows), and a clone with an `origin` almost never needs it.
    # Measured 2026-12-10: six such calls were 0.18 s of a 0.35 s repo `list`, and none was used.
    _first_commit: object = field(default=None, compare=False, repr=False)

    @property
    def first_commit(self) -> str | None:
        if self._first_commit is None:
            object.__setattr__(self, "_first_commit", first_commit_identity(self.root) or "")
        return cast("str", self._first_commit) or None

    @property
    def fallback(self) -> str:
        """The identity of a clone with no hosted remote: its first commit, else its own path."""
        return self.first_commit or self.root.resolve().as_uri()

    @property
    def own(self) -> str | None:
        """The identity this clone has without consulting any table, or None when only a table can say.

        `origin` wins outright, so a fork checked out with `origin` pointing at the fork keys to the
        fork. With no `origin`, a single hosted remote is unambiguous; several are not, and picking
        one by its spelling is the silent split this code exists to prevent.
        """
        if self.origin:
            return self.origin
        if len(self.remotes) == 1:
            return self.remotes[0][1]
        return None if self.remotes else self.fallback


def clone_identity(start: Path) -> CloneIdentity | None:
    """What the checkout containing `start` says about which repository it is. None outside a repo."""
    # A checkout's own root, which is what the family walk passes, needs no `rev-parse` to find.
    top = start if (start / ".git").is_dir() else repo_root_of(start)
    if top is None:
        return None
    root = linked_worktree_of(top) or top
    hosted = {name: remote_identity(remote) for name, url in remote_urls(root).items() if (remote := parse_remote(url))}
    origin = hosted.pop("origin", None)
    return CloneIdentity(root, origin, tuple(sorted(hosted.items())))


class LinkMatch(NamedTuple):
    """One identity's entry in a link table."""

    identity: str  # as spelled in the table
    directory: str  # relative to the store
    exact: bool  # False when only letter case differed, which a caller says out loud


def identity_folder(identity: str) -> str:
    """The store folder a repository gets when it is linked on a classified machine: its own name.

    `<host>/<owner>/<repo>` for a remote, `local/<first commit>` for a repository with none. Named
    after the repository rather than after where one machine's clone sits, so a store shared by
    machines with different directory names carries no machine's layout — the user's requirement
    of 2026-11-25 that two machines never be forced to share directory names.
    """
    if identity.startswith(LOCAL_IDENTITY):
        return f"local/{identity.removeprefix(LOCAL_IDENTITY)[:ROOT_COMMIT_CHARS]}"
    if identity.startswith(FILE_IDENTITY):
        # A path on one machine is neither portable nor safe as a folder name; a digest of it is both.
        return f"local/{hashlib.sha256(identity.encode()).hexdigest()[:ROOT_COMMIT_CHARS]}"
    return "/".join(part for part in identity.split("/") if part not in ("", ".", ".."))


def check_link_directory(directory: str) -> str:
    """A table value, refused unless it is a plain folder path inside the store.

    Absolute paths and `..` would let one hand-edited line point a repository's plans outside the
    store — into another store's tier, or into a working tree. An underscore-led first segment is
    reserved for the store's own areas (`_unscoped`, `_attachments`).
    """
    parts = directory.split("/")
    if not directory or directory.startswith("/") or "\\" in directory or any(p in ("", ".", "..") for p in parts):
        raise PlanError(f"not a folder path inside the store: {directory!r} — write it relative, with / between parts")
    if parts[0].startswith("_"):
        reserved = f"{UNSCOPED_DIR}, {ATTACHMENTS_DIR}"
        raise PlanError(f"{directory!r}: folders starting with _ are the store's own ({reserved})")
    return directory


@dataclass(frozen=True)
class Links:
    """One store's table of which folder holds each repository's plans.

    An identity names exactly one folder; a folder may carry several identities — an alias for a
    renamed remote, or a fork deliberately merged with its upstream. Treat `entries` as read-only:
    `linked` returns a new table.
    """

    store: Store
    entries: dict[str, str]  # identity as spelled -> folder relative to the store

    @property
    def path(self) -> Path:
        return self.store.path.expanduser() / LINKS_FILE

    def lookup(self, identity: str) -> LinkMatch | None:
        """The entry for an identity: the exact spelling first, else one differing only in case."""
        if identity in self.entries:
            return LinkMatch(identity, self.entries[identity], exact=True)
        key = identity_key(identity)
        found = sorted((spelled, folder) for spelled, folder in self.entries.items() if identity_key(spelled) == key)
        if not found:
            return None
        if len({folder for _, folder in found}) > 1:
            listed = "\n".join(f"    {spelled}  ->  {folder}" for spelled, folder in found)
            raise PlanError(
                f"{self.path} lists {identity} more than once, spelled differently, with different folders:\n"
                f"{listed}\n"
                "  Letter case does not tell hosted repositories apart, so these read as one repository with\n"
                "  two homes, and picking one could hide the other's plans. Nothing was written.\n"
                "  Keep the right line and delete the other, or rename one if they really are two repositories."
            )
        spelled, folder = found[0]
        return LinkMatch(spelled, folder, exact=False)

    def identities_of(self, directory: str) -> list[str]:
        """Every identity linked to one folder — the repository's name and its aliases."""
        return sorted(spelled for spelled, folder in self.entries.items() if folder == directory)

    def case_clashes(self) -> list[list[str]]:
        """Groups of entries spelled differently that compare equal — for `doctor` to show, never to merge."""
        groups: dict[str, list[str]] = {}
        for spelled in self.entries:
            groups.setdefault(identity_key(spelled), []).append(spelled)
        return [sorted(group) for group in groups.values() if len(group) > 1]

    def linked(self, identity: str, directory: str) -> Links:
        """This table with one more link. Refuses to point a linked identity at a second folder."""
        check_link_directory(directory)
        existing = self.lookup(identity)
        if existing is None:
            return replace(self, entries={**self.entries, identity: directory})
        if existing.directory != directory:
            raise PlanError(
                f"{identity} already has a plans folder: {existing.directory} (in {self.path}).\n"
                f"  One repository keeps one folder, so it cannot also be linked to {directory}."
            )
        return self


LINKS_HEADER = """\
# Which folder in this store holds each repository's plans. Written by plans.py; read it freely.
#
# One line per repository name: "<identity>" = "<folder, relative to this store>". The identity is
# the repository's remote as <host>/<owner>/<repo>, or local:<first commit> for one with no remote.
# Several names may share a folder (a renamed remote, a fork merged with its upstream); one name
# never names two folders. Letter case is ignored when comparing names from a remote.
"""


def read_links(store: Store) -> Links:
    """The store's link table, empty when the store has none yet."""
    path = store.path.expanduser() / LINKS_FILE
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Links(store, {})
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise PlanError(f"{path} cannot be read ({exc}) — fix the line it names; nothing was written") from exc
    entries: dict[str, str] = {}
    for identity, folder in raw.items():
        if not isinstance(folder, str):
            raise PlanError(f'{path}: {identity} = {folder!r} — each line is "<identity>" = "<folder>"')
        try:
            entries[identity] = check_link_directory(folder)
        except PlanError as exc:
            raise PlanError(f"{path}: {identity}: {exc}") from exc
    return Links(store, entries)


def render_links(links: Links) -> str:
    """The table as TOML: grouped by folder, so a repository's aliases sit together in a diff."""
    ordered = sorted(links.entries.items(), key=lambda item: (item[1], identity_key(item[0]), item[0]))
    lines = [f"{json.dumps(identity)} = {json.dumps(folder)}" for identity, folder in ordered]
    return LINKS_HEADER + "".join(f"{line}\n" for line in lines)


def write_links(links: Links) -> Path:
    """Write the table, refusing anything that would not read back identically. Does not commit."""
    text = render_links(links)
    if tomllib.loads(text) != links.entries:
        raise PlanError(f"refusing to write {links.path}: the rendered table does not read back as written")
    links.path.parent.mkdir(parents=True, exist_ok=True)
    links.path.write_text(text, encoding="utf-8", newline="\n")
    return links.path


class StoreRoute(NamedTuple):
    """Which store folder a clone's plans live in, and whether a write may go there.

    `refusal` non-empty means writes stop with that message while reads may still use the folder,
    when there is one: a plan already in the shareable store is safe to read from a private clone,
    and hiding it would only make the refusal harder to act on.
    """

    store: Store | None
    folder: str | None
    identity: str | None
    linked: bool
    note: str = ""
    refusal: str = ""


# The human words for the two tiers. The code's `sensitive` is relative jargon; a reader deciding
# where a plan may go recognises "private", and the store's own path is printed beside it.
TIER_WORDS = {SHAREABLE: "shareable", SENSITIVE: "private", SINGLE: "only"}
LINKS_DOC = "references/store-links.md"


def _which_remote_message(clone: CloneIdentity) -> str:
    width = max(len(name) for name, _ in clone.remotes)
    remotes = "\n".join(f"            {name:<{width}}  -> {identity}" for name, identity in clone.remotes)
    choices = "\n".join(
        f"    plans.py link --remote {name:<{width}}   # plans shared with every clone of {identity}"
        for name, identity in clone.remotes
    )
    return (
        "plans: can't tell which repository this clone belongs to.\n"
        f"  clone:    {display_path(clone.root)}\n"
        f"  remotes:\n{remotes}\n"
        '  There is no remote called "origin", and none of these has a plans folder yet. Plans are kept\n'
        "  per repository and shared by every clone of it, so guessing could put this clone's plans\n"
        "  where its other clones never look.\n"
        f"  Choose one:\n{choices}\n"
        f"  Nothing was written. More: {LINKS_DOC}#which-remote"
    )


def _remotes_disagree_message(clone: CloneIdentity, hits: list[tuple[Links, LinkMatch]]) -> str:
    found = "\n".join(
        f"            {match.identity}  -> {display_path(links.store.path / match.directory)}" for links, match in hits
    )
    return (
        "plans: this clone's remotes belong to repositories with different plans folders.\n"
        f"  clone:    {display_path(clone.root)}\n"
        f"  linked:\n{found}\n"
        '  There is no remote called "origin" to say which one this clone is, and each answer shows a\n'
        "  different set of plans. Choose the repository this clone is a checkout of:\n"
        + "\n".join(f"    plans.py link --remote {name}" for name, _ in clone.remotes)
        + f"\n  Nothing was written. More: {LINKS_DOC}#which-remote"
    )


def _listed_twice_message(identity: str, hits: list[tuple[Links, LinkMatch]]) -> str:
    found = "\n".join(f"                {display_path(links.path)}  -> {match.directory}" for links, match in hits)
    return (
        "plans: stopped, because the plans index is inconsistent.\n"
        f"  repository: {identity} is listed in more than one store:\n{found}\n"
        "  Only one can be right, and picking one could publish private plans. No command writes plans\n"
        "  for this repository until it is resolved.\n"
        "    plans.py links fix     # shows both folders side by side and asks which to keep\n"
        f"  Nothing was written. More: {LINKS_DOC}#listed-twice"
    )


def _known_before_message(clone: CloneIdentity, now: str, links: Links, match: LinkMatch) -> str:
    held = len(plans_in(links.store.path / match.directory, "store"))
    return (
        "plans: this clone looks like a repository that already has plans under another name.\n"
        f"  clone:        {display_path(clone.root)}\n"
        f"  remote now:   {now}\n"
        f"  known before: {match.identity}, plans folder {match.directory}, {held} plan(s)\n"
        "  The first commit is the same, so this is usually the repository being pushed for the first\n"
        "  time, or its remote being renamed.\n"
        "  Choose one:\n"
        f"    plans.py link --to {match.directory}   # same repository: keep its {held} plan(s) (usual)\n"
        "    plans.py link --new                          # a different repository that shares history\n"
        f"  Nothing was written. More: {LINKS_DOC}#renamed-or-first-push"
    )


def _folder_taken_message(clone: CloneIdentity, now: str, links: Links, folder: str) -> str:
    owners = ", ".join(links.identities_of(folder))
    held = len(plans_in(links.store.path / folder, "store"))
    return (
        "plans: this clone's plans folder already belongs to another repository name.\n"
        f"  clone:        {display_path(clone.root)}\n"
        f"  remote now:   {now}\n"
        f"  folder:       {folder}, {held} plan(s), linked to {owners}\n"
        "  Usually the remote was renamed and this is the same repository; sometimes a different\n"
        "  repository was cloned into the same place.\n"
        "  Choose one:\n"
        f"    plans.py link --to {folder}   # same repository under a new name: keep its plans\n"
        "    plans.py link --new                     # a different repository: give it a folder of its own\n"
        f"  Nothing was written. More: {LINKS_DOC}#renamed-or-first-push"
    )


def _shareable_refusal_message(clone: CloneIdentity, rel: str, links: Links, match: LinkMatch) -> str:
    return (
        "plans: refused, because this plan could be published.\n"
        f"  clone:        {display_path(clone.root)}   (under {rel.split('/', maxsplit=1)[0]}, a private folder)\n"
        f"  repository:   {match.identity}\n"
        f"  plans folder: {display_path(links.store.path / match.directory)}   (the SHAREABLE store)\n"
        "  This repository's plans are kept in the shareable store, which may be pushed to a remote,\n"
        "  but this clone sits under a private folder. A plan written from here may mention private\n"
        "  work (a client, a ticket, why they need a change), and the shareable store would publish it.\n"
        "  Choose one:\n"
        "    plans.py link --move-to private   # ALL of this repository's plans move to the private store\n"
        f"    plans.py config set tiers.{rel} shareable   # you confirm nothing private is written here\n"
        f"  Reading its plans still works. Nothing was written. More: {LINKS_DOC}#shareable-and-private"
    )


def names_a_private_root(cfg: Config, store: Store, folder: str) -> bool:
    """Whether a folder in the shareable store would carry a private root's name into it.

    Only a `[tiers]` declaration puts a private root's clone in the shareable store, and a folder
    named by its clone path would publish that root's name with the next push — which `push`'s
    scan then refuses forever after. Caught here, where it can still be named differently.
    """
    publishable = {*cfg.public_root_names(), *cfg.shareable_root_names()}
    return cfg.has_a_tier_boundary and store.tier == SHAREABLE and folder.split("/", maxsplit=1)[0] not in publishable


def _private_name_message(cfg: Config, clone: CloneIdentity, rel: str) -> str:
    public = next(iter(cfg.public_root_names()), "<a public root>")
    suggested = f"{public}/{rel.rsplit('/', 1)[-1]}"
    root = rel.partition("/")[0]
    return (
        "plans: this clone is declared shareable, but its plans folder would be named after a private one.\n"
        f"  clone:    {display_path(clone.root)}   (declared shareable in [tiers])\n"
        f"  folder:   {rel} — its first part, {root}, is a private root\n"
        "  The shareable store may be pushed, and a folder's name is published with it, so the push\n"
        "  scan would refuse every push from then on. Give this repository a folder whose name you\n"
        "  may publish:\n"
        f"    plans.py link --new {suggested}   # its own folder in the shareable store\n"
        f"  Nothing was written. More: {LINKS_DOC}#shareable-and-private"
    )


def store_route(cfg: Config, clone: CloneIdentity, rel: str | None) -> StoreRoute:
    """Which store folder holds this clone's plans: the link table first, the clone path otherwise.

    The order matters and is the design. A link, in either store, is the recorded answer and wins
    over wherever this clone happens to sit — that is what lets parallel clones share one folder.
    Only a repository with no link falls back to its clone path, which is exactly the behaviour every
    store had before the table existed, so an unlinked machine routes as it always did.
    """
    tables = [read_links(store) for store in cfg.stores()]
    wanted = [clone.own] if clone.own else [identity for _, identity in clone.remotes]
    hits = [(links, match) for links in tables for identity in wanted if (match := links.lookup(identity))]

    if len({links.path for links, _ in hits}) > 1:
        identity = hits[0][1].identity
        return StoreRoute(None, None, identity, False, refusal=_listed_twice_message(identity, hits))
    if clone.own is None:
        if not hits:
            return StoreRoute(None, None, None, False, refusal=_which_remote_message(clone))
        if len({match.directory for _, match in hits}) > 1:
            return StoreRoute(None, None, None, False, refusal=_remotes_disagree_message(clone, hits))
    if hits:
        return _linked_route(cfg, clone, rel, *hits[0])
    if clone.own is None:  # unreachable: every no-origin case returned above; kept for the type checker
        return StoreRoute(None, None, None, False, refusal=_which_remote_message(clone))
    return _unlinked_route(cfg, clone, clone.own, rel, tables)


def _cross_compartment_refusal(
    cfg: Config, clone: CloneIdentity, rel: str, links: Links, match: LinkMatch
) -> str | None:
    """Refuse a write that would cross from one client's compartment into another's.

    A repository linked in client A's store, written from a clone under client B's root — or a
    client's clone linked into another client's store — would carry one client's work into the
    other's history. The flow rule says a contractor root is insulated from every other root, so
    this stops rather than notes. Reading still works; only the write is refused.
    """
    store_client = cfg.compartment_of(links.store)
    root = rel.split("/", maxsplit=1)[0]
    clone_client = root if root in cfg.client_roots() else None
    if store_client is None or store_client == clone_client:
        return None
    return (
        "plans: refused, because this would cross from one client's compartment into another's.\n"
        f"  clone:        {display_path(clone.root)}   (under {root})\n"
        f"  repository:   {match.identity}\n"
        f"  plans folder: {display_path(links.store.path / match.directory)}   ({store_client}'s store)\n"
        "  Each client's root is insulated from every other, so its plans may not be written from a\n"
        "  clone outside it. Plan from a clone under that client's root, or, if this clone really is\n"
        "  that repository and belongs elsewhere, ask the user which compartment it is in.\n"
        "  Reading its plans still works. Nothing was written."
    )


def _linked_route(cfg: Config, clone: CloneIdentity, rel: str | None, links: Links, match: LinkMatch) -> StoreRoute:
    """A repository the table knows: its folder, unless that store is looser than this clone's own.

    The two directions get opposite answers because only one of them can publish anything. Linked
    private while the clone path says shareable is the stricter store, used silently with a note;
    linked shareable while the clone path says private would send a private clone's plan to the
    store with a remote, so writes stop there.
    """
    note = "" if match.exact else f"matched {match.identity} (ignoring letter case)"
    route = StoreRoute(links.store, match.directory, match.identity, True, note)
    if not cfg.has_a_tier_boundary or rel is None:
        return route
    if (refusal := _cross_compartment_refusal(cfg, clone, rel, links, match)) is not None:
        return route._replace(refusal=refusal)
    path_tier = cfg.tier_of(rel)
    if links.store.tier == SHAREABLE and path_tier == SENSITIVE:
        return route._replace(refusal=_shareable_refusal_message(clone, rel, links, match))
    if links.store.tier == SENSITIVE and path_tier == SHAREABLE:
        stricter = "private: this repository is linked there; this clone's own folder would have chosen shareable"
        return route._replace(note="; ".join(filter(None, (note, stricter))))
    return route


def _unlinked_route(cfg: Config, clone: CloneIdentity, own: str, rel: str | None, tables: list[Links]) -> StoreRoute:
    """A repository the table does not know: the clone path, unless that would split a known one.

    Two things look new and are not — a first push (the first commit is linked under `local:`) and a
    renamed remote (the clone path's folder is linked to another name). Both stop and ask, because a
    silent new folder is exactly the split the table exists to prevent.
    """
    if clone.first_commit and own != clone.first_commit:
        for links in tables:
            if (match := links.lookup(clone.first_commit)) is not None:
                refusal = _known_before_message(clone, own, links, match)
                return StoreRoute(links.store, match.directory, own, False, refusal=refusal)
    if rel is None:
        return StoreRoute(None, None, own, False)
    store = cfg.store_for(rel)
    # A classified machine names a new repository's folder after the repository itself, so the
    # store carries no machine's directory names. That folder names the remote, never a private
    # root, so the clone-path naming check below does not apply.
    # Never where the clone-path folder already exists, unlinked: its plans would drop out of sight
    # behind a new empty folder. `links rename` moves such a folder deliberately instead.
    legacy = (store.path.expanduser() / rel).is_dir()
    folder = identity_folder(own) if cfg.classified and not legacy else rel
    if folder == rel and names_a_private_root(cfg, store, rel):
        return StoreRoute(store, rel, own, False, refusal=_private_name_message(cfg, clone, rel))
    links = next(table for table in tables if table.store.path == store.path)
    if links.identities_of(folder):
        return StoreRoute(store, folder, own, False, refusal=_folder_taken_message(clone, own, links, folder))
    return StoreRoute(store, folder, own, False)


def record_link(routing: Routing) -> str:
    """Link this repository to the folder a write just used, the first time it writes there.

    Committed on the spot through the private index, like every other store write, so a link never
    sits uncommitted where a parallel session's next commit could carry it under another message.
    Returns the line to print, or "" when there was nothing to record.
    """
    if routing.linked or not (routing.store and routing.folder and routing.identity):
        return ""
    links = read_links(routing.store).linked(routing.identity, routing.folder)
    message = f"links: {routing.identity} -> {routing.folder}"
    return f"linked:  {routing.identity} -> {routing.folder}  ({save_links(links, message)})"


def save_links(links: Links, message: str, extra: Sequence[Path] = ()) -> str:
    """Write a table and commit it, with any plan files that moved alongside, as one store commit.

    Returns how it went, for the caller's output line. A store that is not a git repository yet, or
    a commit that fails, leaves the table written and says so rather than raising: the link is the
    user's decision and must not be lost to a commit problem, which `doctor` reports separately.
    """
    path = write_links(links)
    root = links.store.path.expanduser()
    if not is_git_repo(root):
        return f"written to {path}; the store is not a git repository"
    try:
        commit = commit_paths(root, [path, *extra], message)
    except PlanError as exc:
        return f"written, NOT committed: {exc}"
    # The same `committed: <sha>` line `plans.py commit` prints, on a line of its own: it is the
    # receipt a session's own output carries, and `session-harvest`'s `filed` attributes a store
    # commit to a session by exactly that. Without it this session's own migration commit read as
    # somebody else's (2026-09-28).
    print(f"committed: {commit[:12]}  {message}")
    return f"committed in {display_path(root)}"


def _store_holding(cfg: Config, folder: str) -> Store | None:
    """The store a folder already lives in: linked there first, else present on disk there."""
    for store in cfg.stores():
        if folder in read_links(store).entries.values():
            return store
    return next((store for store in cfg.stores() if (store.path.expanduser() / folder).is_dir()), None)


def _own_identity(clone: CloneIdentity) -> str:
    if clone.own is None:
        names = ", ".join(name for name, _ in clone.remotes)
        raise PlanError(
            f'this clone has several remotes ({names}) and none called "origin", so it has no name of\n'
            "  its own yet. Say which repository it is first:  plans.py link --remote <name>"
        )
    return clone.own


def _refuse_a_looser_store(cfg: Config, store: Store, rel: str | None, what: str) -> None:
    """The same rule `store_route` applies, at the moment a link would create the situation."""
    if cfg.has_a_tier_boundary and rel is not None and store.tier == SHAREABLE and cfg.tier_of(rel) == SENSITIVE:
        raise PlanError(
            f"refused: {what} is in the SHAREABLE store, but this clone sits under a private folder\n"
            f"  ({rel.split('/')[0]}). Plans written from here could publish private work. Link it to a\n"
            f"  folder in the private store instead. More: {LINKS_DOC}#shareable-and-private"
        )


def _link_remote(cfg: Config, clone: CloneIdentity, routing: Routing, name: str) -> int:
    chosen = dict(clone.remotes).get(name) or (clone.origin if name == "origin" else None)
    if chosen is None:
        known = ", ".join(n for n, _ in clone.remotes) or "(none naming a hosted repository)"
        raise PlanError(f"no remote {name!r} naming a hosted repository here; remotes: {known}")
    for store in cfg.stores():
        if (match := read_links(store).lookup(chosen)) is not None:
            print(f"already linked: {match.identity} -> {match.directory}  ({TIER_WORDS[store.tier]} store)")
            return 0
    if routing.rel is None:
        raise PlanError(f"{clone.root} is not under projects_root, so name a folder:  plans.py link --to <folder>")
    store = cfg.store_for(routing.rel)
    links = read_links(store)
    if links.identities_of(routing.rel):
        raise PlanError(
            f"{routing.rel} is already another repository's folder ({', '.join(links.identities_of(routing.rel))}).\n"
            "  If this clone is that repository:  plans.py link --to " + routing.rel + "\n"
            "  If it is a different one:          plans.py link --new <another folder>"
        )
    status = save_links(links.linked(chosen, routing.rel), f"links: {chosen} -> {routing.rel}")
    print(f"linked:  {chosen} -> {routing.rel}  ({TIER_WORDS[store.tier]} store; {status})")
    return 0


def _link_to(cfg: Config, clone: CloneIdentity, routing: Routing, folder: str) -> int:
    identity = _own_identity(clone)
    check_link_directory(folder)
    store = _store_holding(cfg, folder)
    if store is None:
        raise PlanError(
            f"no store holds a folder {folder!r} yet. To give this repository a new folder:\n"
            f"  plans.py link --new {folder}"
        )
    _refuse_a_looser_store(cfg, store, routing.rel, folder)
    links = read_links(store)
    others = links.identities_of(folder)
    updated = links.linked(identity, folder)
    if updated is links:
        print(f"already linked: {identity} -> {folder}  ({TIER_WORDS[store.tier]} store)")
        return 0
    status = save_links(updated, f"links: {identity} -> {folder}")
    print(f"linked:  {identity} -> {folder}  ({TIER_WORDS[store.tier]} store; {status})")
    if others:
        print(f"aliases: {', '.join(others)} — kept, so plans already recording them stay linked")
    return 0


def _link_new(cfg: Config, clone: CloneIdentity, routing: Routing, folder: str) -> int:
    identity = _own_identity(clone)
    if routing.rel is None:
        raise PlanError(f"{clone.root} is not under projects_root, so its store cannot be chosen from its path")
    folder = check_link_directory(folder or routing.rel)
    store = cfg.store_for(routing.rel)
    if names_a_private_root(cfg, store, folder):
        raise PlanError(
            f"{folder} would sit in the SHAREABLE store under {folder.partition('/')[0]}, a private root,\n"
            "  and the next push would publish that name. Name a folder under a root you may publish."
        )
    if (holder := _store_holding(cfg, folder)) is not None:
        owners = ", ".join(read_links(holder).identities_of(folder)) or "no repository"
        raise PlanError(
            f"{folder} already exists in the {TIER_WORDS[holder.tier]} store (linked to {owners}).\n"
            f"  Name a different folder for this repository:  plans.py link --new {folder}-2"
        )
    status = save_links(read_links(store).linked(identity, folder), f"links: {identity} -> {folder}")
    print(f"linked:  {identity} -> {folder}  ({TIER_WORDS[store.tier]} store; {status})")
    return 0


def _link_move_to_private(cfg: Config, routing: Routing) -> int:
    """Move a repository's whole folder, its local attachments and its links to the private store."""
    if not cfg.has_a_tier_boundary:
        raise PlanError("this machine keeps one store, so there is no private store to move to")
    source = routing.store
    folder = routing.folder
    if not (routing.linked and source is not None and folder is not None and source.tier == SHAREABLE):
        raise PlanError("this repository is not linked in the shareable store, so there is nothing to move")
    target = cfg.sensitive_store
    src_root, dst_root = source.path.expanduser(), target.path.expanduser()
    src_dir, dst_dir = src_root / folder, dst_root / folder
    if dst_dir.exists() and any(dst_dir.iterdir()):
        raise PlanError(f"{dst_dir} already holds files; merge by hand, then link it with --to {folder}")

    src_links, dst_links = read_links(source), read_links(target)
    identities = src_links.identities_of(folder)
    for identity in identities:
        dst_links = dst_links.linked(identity, folder)
    src_links = replace(src_links, entries={k: v for k, v in src_links.entries.items() if v != folder})

    tracked = (git(["ls-files", "--", folder], src_root) or "").splitlines() if is_git_repo(src_root) else []
    if src_dir.is_dir():
        dst_dir.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src_dir), str(dst_dir))
    src_local, dst_local = src_root / ATTACHMENTS_DIR / folder, dst_root / ATTACHMENTS_DIR / folder
    if src_local.is_dir():
        dst_local.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src_local), str(dst_local))
        exclude_attachments(target.path)

    moved = sorted(path for path in dst_dir.rglob("*") if path.is_file()) if dst_dir.is_dir() else []
    what = f"{folder} ({len(moved)} file(s)) from the shareable store"
    print(f"moved:   {what} to the private store")
    print(f"private: {save_links(dst_links, f'links: move {what}', moved)}")
    removed = [src_root / line for line in tracked if line]
    print(f"shareable: {save_links(src_links, f'links: move {what} to the private store', removed)}")
    if git(["remote"], src_root):
        print("warning: the shareable store has a remote. Its HISTORY still holds these plans; if it was")
        print("         pushed while they were there, they are published, and removing them from the tip")
        print("         does not unpublish them. That is a history rewrite, and a decision for the user.")
    return 0


def _show_link(cfg: Config, clone: CloneIdentity, routing: Routing, *, as_json: bool = False) -> int:
    if as_json:
        linked_store = routing.store if routing.folder is not None else None
        aliases = read_links(linked_store).identities_of(routing.folder) if linked_store and routing.folder else []
        payload = {
            "clone": str(clone.root),
            "identity": clone.own,
            "remotes": dict(clone.remotes),
            "folder": routing.folder,
            "store": str(linked_store.path) if linked_store else None,
            "linked": routing.linked,
            "aliases": [alias for alias in aliases if alias != routing.identity],
            "note": routing.note or None,
            "refusal": routing.refusal or None,
        }
        print(json.dumps(payload, indent=2))
        return NEEDS_DECISION if routing.refusal else 0
    print(f"clone:    {display_path(clone.root)}")
    print(f"identity: {clone.own or '(undecided — several remotes, no origin)'}")
    for name, identity in clone.remotes:
        print(f"remote:   {name} -> {identity}")
    if routing.folder is not None and routing.store is not None:
        how = "linked" if routing.linked else "not linked yet; the first store write links it"
        print(f"folder:   {routing.folder}  ({routing.tier_label} store, {how})")
        others = [i for i in read_links(routing.store).identities_of(routing.folder) if i != routing.identity]
        if others:
            print(f"aliases:  {', '.join(others)}")
    if routing.note:
        print(f"note:     {routing.note}")
    if routing.refusal:
        print("store writes are stopped until this is decided:")
        print(routing.refusal)
        return NEEDS_DECISION
    return 0


# --------------------------------------------------------------------------------------------
# the tables as a whole: surveyed, repaired, and folders merged or claimed


# A `repo:` value already in identity form: `<host>/<owner>/<repo>`, a dotted host and no scheme.
IDENTITY_SHAPE = re.compile(r"[^/\s:]+\.[^/\s:]+(?:/[^/\s]+)+")


def repo_value_identity(cfg: Config, value: str) -> str | None:
    """The identity a plan's `repo:` value names, whichever of its historical shapes it is in.

    Three shapes have been written there: a raw remote URL (until 2026-09-28), a clone path under
    `projects_root` (the fallback for a clone with no remote), and the identity itself (since).
    """
    value = value.strip()
    if not value:
        return None
    if value.startswith((LOCAL_IDENTITY, FILE_IDENTITY)):
        return value
    if (remote := parse_remote(value)) is not None:
        return remote_identity(remote)
    if (clone := cfg.projects_root / value).is_dir() and (found := clone_identity(clone)) is not None:
        return found.own
    return value if IDENTITY_SHAPE.fullmatch(value) else None


def store_plan_folders(store: Store) -> dict[str, list[Path]]:
    """Every folder in a store that directly holds plan files, with those files.

    The store's own areas (`_unscoped`, `_attachments`, anything dotted) are not repository
    folders. A plan's committed attachments sit in a sibling directory named for its stem, and an
    attached markdown file there is evidence, not a plan, so those directories are skipped.
    """
    root = store.path.expanduser()
    found: dict[str, list[Path]] = {}
    if not root.is_dir():
        return found
    for path in sorted(root.rglob("*.md")):
        rel = path.relative_to(root)
        if len(rel.parts) < 2 or rel.parts[0].startswith(("_", ".")):
            continue
        if (path.parent.parent / f"{path.parent.name}.md").is_file():
            continue  # inside a plan's attachment directory
        found.setdefault(path.parent.relative_to(root).as_posix(), []).append(path)
    return found


def empty_store_folders(store: Store) -> list[Path]:
    """Folders holding no file at all, outermost only — what `absorb` and moves leave behind."""
    root = store.path.expanduser()
    if not root.is_dir():
        return []
    empty = {
        path
        for path in root.rglob("*")
        if path.is_dir()
        and not path.relative_to(root).parts[0].startswith(("_", "."))
        and not any(child.is_file() for child in path.rglob("*"))
    }
    return sorted(path for path in empty if path.parent not in empty)


class LinkFinding(NamedTuple):
    group: str  # first | automatic | decision | left
    text: str
    commands: tuple[str, ...] = ()


@dataclass
class LinkSurvey:
    """What `links fix` found in one store, and the automatic repairs it would make."""

    store: Store
    links: Links
    findings: list[LinkFinding] = field(default_factory=list)
    to_link: dict[str, str] = field(default_factory=dict)  # identity -> folder
    rewrites: dict[Path, str] = field(default_factory=dict)  # plan file -> identity for `repo:`
    empty: list[Path] = field(default_factory=list)


def _folder_identities(cfg: Config, folder: str, files: list[Path]) -> tuple[dict[str, str], list[Path], int]:
    """The identities a folder's plans record, by comparison key; the plans whose `repo:` needs
    writing (a raw URL, a path, or none at all); and how many name something unresolvable.

    A plan with no `repo:` at all adopts the folder's one identity, since it was written there by
    the same routing; a value that resolves to nothing is a question, never a guess.
    """
    identities: dict[str, str] = {}
    rewrite: list[Path] = []
    unresolved = 0
    for path in files:
        value = str(parse_frontmatter(plan_text(path, strict=False)).get("repo", ""))
        identity = repo_value_identity(cfg, value) if value else None
        if not value:
            rewrite.append(path)
        elif identity is None:
            unresolved += 1
        else:
            identities.setdefault(identity_key(identity), identity)
            if value != identity:
                rewrite.append(path)
    if not identities and (clone := clone_identity(cfg.projects_root / folder)) is not None and clone.own:
        # Nothing recorded, but a clone sits at exactly this path: the old one-folder-per-path
        # assumption, used once as evidence and never again as a rule.
        identities[identity_key(clone.own)] = clone.own
    return identities, rewrite, unresolved


def with_repo_field(text: str, identity: str) -> str:
    """A plan's text with `repo:` set to this identity, after `status:`, inside the frontmatter.

    Placing it by text substitution put it into the body when only the body had an `updated:` line,
    and added nothing when the frontmatter had none.
    """
    return rewrite_frontmatter(text, {"repo": identity}, after="status")


def _survey_linked(cfg: Config, survey: LinkSurvey, folder: str, files: list[Path]) -> None:
    names = survey.links.identities_of(folder)
    keys = {identity_key(name): name for name in names}
    for path in files:
        value = str(parse_frontmatter(plan_text(path, strict=False)).get("repo", ""))
        identity = repo_value_identity(cfg, value) if value else None
        if identity is None:
            continue
        spelled = keys.get(identity_key(identity))
        if spelled is None:
            survey.findings.append(
                LinkFinding(
                    "decision",
                    f"{folder}/{path.name} records {identity}, but {folder} is linked to {', '.join(names)}",
                    (f"plans.py links claim {folder} {identity}   # if they are the same repository",),
                )
            )
        elif value != spelled:
            survey.rewrites[path] = spelled


def _survey_unlinked(cfg: Config, survey: LinkSurvey, folder: str, files: list[Path], seen: dict[str, str]) -> None:
    identities, rewrite, unresolved = _folder_identities(cfg, folder, files)
    held = f"{len(files)} plan(s)"
    if not identities:
        survey.findings.append(
            LinkFinding(
                "decision",
                f"{folder} ({held}): no plan records a repository and no clone sits at that path",
                (f"plans.py links claim {folder} <identity>   # e.g. github.com/<owner>/<repo>",),
            )
        )
        return
    if len(identities) > 1 or unresolved:
        unknown = f", and {unresolved} plan(s) naming something unrecognised" if unresolved else ""
        listed = ", ".join(sorted(identities.values())) + unknown
        survey.findings.append(
            LinkFinding(
                "decision",
                f"{folder} ({held}) holds plans for several repositories: {listed}",
                (f"plans.py links claim {folder} <identity>   # the one this folder is for",),
            )
        )
        return
    identity = next(iter(identities.values()))
    if cfg.has_a_tier_boundary and survey.store.tier == SHAREABLE and cfg.tier_of(folder) == SENSITIVE:
        survey.findings.append(
            LinkFinding(
                "first",
                f"{folder} ({held}) is in the SHAREABLE store, but {folder.partition('/')[0]} is a private root",
                ("plans.py link --move-to private   # run from a clone of it, once it is linked",),
            )
        )
        return
    for store in cfg.stores():
        if (match := read_links(store).lookup(identity)) is not None and match.directory != folder:
            where = f"{TIER_WORDS[store.tier]} store"
            survey.findings.append(
                LinkFinding(
                    "decision",
                    f"{folder} ({held}) is {identity}, which is already linked to {match.directory} ({where})",
                    (f"plans.py links merge {folder} --into {match.directory}",)
                    if store.path == survey.store.path
                    else (),
                )
            )
            return
    key = identity_key(identity)
    if key in seen:
        survey.findings.append(
            LinkFinding(
                "decision",
                f"{folder} ({held}) and {seen[key]} both hold plans for {identity}",
                (f"plans.py links merge {folder} --into {seen[key]}",),
            )
        )
        return
    seen[key] = folder
    survey.to_link[identity] = folder
    survey.rewrites.update(dict.fromkeys(rewrite, identity))


def survey_links(cfg: Config) -> list[LinkSurvey]:
    """Every store's table against what is actually in the store — read-only."""
    surveys = [LinkSurvey(store, read_links(store)) for store in cfg.stores()]
    tables = {survey.store.path: survey.links for survey in surveys}
    homes: dict[str, list[str]] = {}
    for links in tables.values():
        for identity in links.entries:
            homes.setdefault(identity_key(identity), []).append(display_path(links.path))
    for survey in surveys:
        for group in survey.links.case_clashes():
            survey.findings.append(
                LinkFinding("decision", f"{', '.join(group)} differ only in letter case, in {survey.links.path}")
            )
        seen: dict[str, str] = {}
        for folder, files in store_plan_folders(survey.store).items():
            if folder in survey.links.entries.values():
                _survey_linked(cfg, survey, folder, files)
            else:
                _survey_unlinked(cfg, survey, folder, files, seen)
        survey.empty = empty_store_folders(survey.store)
    first = surveys[0]
    for key, places in homes.items():
        if len(places) > 1:
            first.findings.append(LinkFinding("first", f"{key} is linked in more than one store: {', '.join(places)}"))
    return surveys


def _print_survey(survey: LinkSurvey, *, prune: bool) -> None:
    label = f"  [{TIER_WORDS[survey.store.tier]}]" if survey.store.tier != SINGLE else ""
    print(f"\nstore:   {display_path(survey.store.path.expanduser())}{label}")
    automatic = [f"link {identity} -> {folder}" for identity, folder in sorted(survey.to_link.items())]
    if survey.rewrites:
        automatic.append(f"rewrite repo: in {len(survey.rewrites)} plan(s) to the repository's identity")
    groups = (
        ("before anything else", [f for f in survey.findings if f.group == "first"]),
        ("automatic — applied with --yes", [LinkFinding("automatic", text) for text in automatic]),
        ("needs your decision", [f for f in survey.findings if f.group == "decision"]),
    )
    for title, findings in groups:
        if findings:
            print(f"  {title} ({len(findings)})")
            for finding in findings:
                print(f"    - {finding.text}")
                for command in finding.commands:
                    print(f"        {command}")
    if survey.empty:
        verb = "to remove" if prune else "left alone — --yes --prune-empty removes them"
        print(f"  empty folders ({len(survey.empty)}, {verb})")
        for path in survey.empty:
            print(f"    - {path.relative_to(survey.store.path.expanduser()).as_posix()}")
    if not (survey.findings or automatic or survey.empty):
        print("  nothing to do")


def _has_work(survey: LinkSurvey, *, prune: bool) -> bool:
    return bool(survey.to_link or survey.rewrites or (prune and survey.empty))


def _refuse_dirty_stores(surveys: list[LinkSurvey], *, prune: bool) -> None:
    """Every store that would change must be clean, checked for all of them before any is touched."""
    for survey in surveys:
        root = survey.store.path.expanduser()
        if _has_work(survey, prune=prune) and is_git_repo(root) and (dirty := git(["status", "--porcelain"], root)):
            raise PlanError(
                f"{display_path(root)} has uncommitted changes, so another session may be holding a file there:\n"
                f"{dirty}\n  Nothing was changed. Run links fix --yes again once that session has committed."
            )


def _apply_survey(survey: LinkSurvey, *, prune: bool) -> None:
    root = survey.store.path.expanduser()
    if not _has_work(survey, prune=prune):
        return
    links = survey.links
    for identity, folder in survey.to_link.items():
        links = links.linked(identity, folder)
    for path, identity in survey.rewrites.items():
        path.write_text(with_repo_field(plan_text(path), identity), encoding="utf-8", newline="\n")
    if prune:
        for path in survey.empty:
            shutil.rmtree(path)
    message = f"links: {len(survey.to_link)} folder(s) linked, repo: rewritten in {len(survey.rewrites)} plan(s)"
    print(f"applied: {display_path(root)} — {save_links(links, message, sorted(survey.rewrites))}")


def _links_fix(cfg: Config, *, apply: bool, prune: bool) -> int:
    surveys = survey_links(cfg)
    if apply:
        _refuse_dirty_stores(surveys, prune=prune)
    for survey in surveys:
        _print_survey(survey, prune=prune and apply)
    if not apply:
        print("\ndry run: nothing was changed. Apply the automatic group:  plans.py links fix --yes")
        return 0
    for survey in surveys:
        _apply_survey(survey, prune=prune)
    return 0


def _links_show(cfg: Config, *, as_json: bool = False) -> int:
    if as_json:
        payload = []
        for store in cfg.stores():
            links = read_links(store)
            folders = store_plan_folders(store)
            payload.append(
                {
                    "store": str(links.path),
                    "tier": store.tier,
                    "links": [
                        {"identity": identity, "folder": folder, "plans": len(folders.get(folder, []))}
                        for identity, folder in sorted(links.entries.items(), key=lambda item: (item[1], item[0]))
                    ],
                    "unlinked": sorted(set(folders) - set(links.entries.values())),
                }
            )
        print(json.dumps(payload, indent=2))
        return 0
    for store in cfg.stores():
        links = read_links(store)
        label = f"  [{TIER_WORDS[store.tier]}]" if store.tier != SINGLE else ""
        print(f"store:   {display_path(links.path)}{label}")
        folders = store_plan_folders(store)
        for identity, folder in sorted(links.entries.items(), key=lambda item: (item[1], item[0])):
            print(f"  {identity}  ->  {folder}  ({len(folders.get(folder, []))} plan(s))")
        unlinked = sorted(set(folders) - set(links.entries.values()))
        if unlinked:
            print(f"  not linked yet ({len(unlinked)} folder(s) holding plans) — plans.py links fix")
    return 0


def _links_merge(cfg: Config, source: str, target: str) -> int:
    """Fold one folder into another in the same store: plans, attachments and links."""
    check_link_directory(source)
    check_link_directory(target)
    store = _store_holding(cfg, source)
    if store is None:
        raise PlanError(f"no store holds a folder {source!r}")
    holder = _store_holding(cfg, target)
    if holder is not None and holder.path != store.path:
        raise PlanError(f"{target} is in the other store; moving between stores is: plans.py link --move-to private")
    root = store.path.expanduser()
    if is_git_repo(root) and (dirty := git(["status", "--porcelain"], root)):
        raise PlanError(f"{display_path(root)} has uncommitted changes:\n{dirty}\n  Nothing was changed.")
    src_dir, dst_dir = root / source, root / target
    local_src, local_dst = root / ATTACHMENTS_DIR / source, root / ATTACHMENTS_DIR / target
    children = sorted(src_dir.iterdir()) if src_dir.is_dir() else []
    local_children = sorted(local_src.iterdir()) if local_src.is_dir() else []
    clashes = [c.name for c in children if (dst_dir / c.name).exists()]
    clashes += [f"{ATTACHMENTS_DIR}/{c.name}" for c in local_children if (local_dst / c.name).exists()]
    if clashes:
        raise PlanError(
            f"both folders hold {', '.join(clashes)} — a merge of content, not a move. Resolve those by hand "
            "(rename one with plans.py rename), then merge again. Nothing was changed."
        )
    tracked = (git(["ls-files", "--", source], root) or "").splitlines() if is_git_repo(root) else []
    for child, landing in [(c, dst_dir) for c in children] + [(c, local_dst) for c in local_children]:
        landing.mkdir(parents=True, exist_ok=True)
        shutil.move(str(child), str(landing / child.name))
    for emptied in (src_dir, local_src):
        if emptied.is_dir() and not any(emptied.iterdir()):
            emptied.rmdir()
    links = read_links(store)
    entries = {identity: (target if folder == source else folder) for identity, folder in links.entries.items()}
    links = replace(links, entries=entries)
    moved = [dst_dir / c.name for c in children]
    files = [f for path in moved for f in ([path] if path.is_file() else sorted(path.rglob("*"))) if f.is_file()]
    removed = [root / line for line in tracked if line]
    status = save_links(links, f"links: merge {source} into {target}", files + removed)
    print(f"merged:  {source} -> {target}  ({len(children)} item(s); {status})")
    return 0


def _links_claim(cfg: Config, folder: str, value: str) -> int:
    check_link_directory(folder)
    identity = repo_value_identity(cfg, value)
    if identity is None:
        raise PlanError(f"{value!r} is not a repository identity (e.g. github.com/<owner>/<repo>) or a remote URL")
    store = _store_holding(cfg, folder)
    if store is None:
        raise PlanError(f"no store holds a folder {folder!r}")
    if cfg.has_a_tier_boundary and store.tier == SHAREABLE and cfg.tier_of(folder) == SENSITIVE:
        raise PlanError(f"{folder} is in the shareable store under a private root; move it first, then claim it")
    status = save_links(read_links(store).linked(identity, folder), f"links: {identity} -> {folder}")
    print(f"linked:  {identity} -> {folder}  ({TIER_WORDS[store.tier]} store; {status})")
    return 0


class FolderMove(NamedTuple):
    """One linked folder `links rename` would move: where it is, where it goes, and whose it is."""

    source: Store
    folder: str
    target: Store
    target_folder: str
    identities: tuple[str, ...]
    conflict: str  # empty when the move can go ahead


def _primary_identity(identities: list[str]) -> str:
    """The name a folder is renamed after: a remote's, before a `local:` or `file://` one."""
    hosted = [name for name in identities if not name.startswith((LOCAL_IDENTITY, FILE_IDENTITY))]
    return (hosted or identities)[0]


def planned_moves(cfg: Config) -> list[FolderMove]:
    """Every linked folder still named after a machine's directories, or outside its client's store.

    Only on a classified machine — elsewhere a clone-path name is still the convention, and
    renaming would be churn nobody asked for. A clone-path folder's first segment is the root it
    was filed from, which is how a client's folder still sitting in the shared sensitive store is
    recognised; a folder already named by identity carries no root and stays in the store it is in.
    """
    if not cfg.classified:
        return []
    clients = set(cfg.client_roots())
    moves: list[FolderMove] = []
    for store in cfg.stores():
        links = read_links(store)
        for folder in sorted(set(links.entries.values())):
            identities = links.identities_of(folder)
            target_folder = identity_folder(_primary_identity(identities))
            root = folder.split("/")[0]
            moving_out = cfg.compartment_of(store) is None and root in clients
            target = cfg.client_store(root) if moving_out else store
            if target.path == store.path and target_folder == folder:
                continue
            taken = read_links(target).identities_of(target_folder)
            exists = (target.path.expanduser() / target_folder).exists()
            conflict = ""
            if taken and set(taken) != set(identities):
                conflict = f"{target_folder} is already linked to {', '.join(taken)}"
            elif exists and target_folder != folder:
                conflict = f"{target_folder} already exists in {display_path(target.path)}"
            moves.append(FolderMove(store, folder, target, target_folder, tuple(identities), conflict))
    return moves


def _links_rename(cfg: Config, *, apply: bool) -> int:
    moves = planned_moves(cfg)
    if not moves:
        print("nothing to rename: every linked folder is named by its repository and in its compartment's store")
        return 0
    for move in moves:
        held = len(plans_in(move.source.path.expanduser() / move.folder, "store"))
        where = "" if move.target.path == move.source.path else f"  into {display_path(move.target.path)}"
        print(f"{'skip' if move.conflict else 'move'}  {display_path(move.source.path)}/{move.folder}")
        print(f"      -> {move.target_folder}{where}   ({held} plan(s))")
        if move.conflict:
            print(f"      left alone: {move.conflict}")
    ready = [move for move in moves if not move.conflict]
    if not apply:
        print(f"\ndry run: {len(ready)} folder(s) would move. Nothing was written. plans.py links rename --yes")
        return 0
    for move in ready:
        _apply_move(cfg, move)
    print(f"\nmoved {len(ready)} folder(s). Run plans.py sync to publish the shareable store's moves.")
    return 1 if len(ready) < len(moves) else 0


def _tracked(repo: Path, rel: str) -> bool:
    return bool(git(["ls-files", "--", rel], repo))


def _apply_move(cfg: Config, move: FolderMove) -> None:
    """Move one folder and its links, committing each store it touched — attachments ride along.

    A physical move rather than `git mv`, so plans nobody committed yet move too. Each store's
    commit carries exactly its side: the source loses the folder and the links, the target gains
    them. Attachments are outside git, keyed by folder, and moved to the new key.
    """
    source_root, target_root = move.source.path.expanduser(), move.target.path.expanduser()
    src, dst = source_root / move.folder, target_root / move.target_folder
    tracked = _tracked(source_root, move.folder)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dst))
    old_attachments = source_root / ATTACHMENTS_DIR / move.folder
    if old_attachments.is_dir():
        new_attachments = target_root / ATTACHMENTS_DIR / move.target_folder
        new_attachments.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(old_attachments), str(new_attachments))
    for parent in src.parents:  # tidy the empty clone-path directories left behind
        if parent == source_root or any(parent.iterdir()):
            break
        parent.rmdir()

    # The folder the plans left, not the identities: after a rename the identity is the new folder
    # name, so a subject built from it read "X -> X" and the store's log stopped saying what moved.
    message = f"links: {move.folder} -> {move.target_folder}, named by repository"
    source_links = read_links(move.source)
    remaining = {name: folder for name, folder in source_links.entries.items() if folder != move.folder}
    if move.target.path == move.source.path:
        entries = {**remaining, **dict.fromkeys(move.identities, move.target_folder)}
        print(save_links(replace(source_links, entries=entries), message, [src, dst] if tracked else [dst]))
        return
    print(
        save_links(
            replace(source_links, entries=remaining),
            f"{message}, moved to its client's store",
            [src] if tracked else [],
        )
    )
    if not is_git_repo(target_root):
        _install_store(cfg, move.target)
    target_links = read_links(move.target)
    entries = {**target_links.entries, **dict.fromkeys(move.identities, move.target_folder)}
    print(
        save_links(replace(target_links, entries=entries), f"{message}, moved from the shared sensitive store", [dst])
    )


def cmd_links(args: argparse.Namespace, ws: Workspace) -> int:
    """Every store's link table: shown, repaired (`fix`), or changed a folder at a time."""
    cfg = ws.require_config()
    if args.action == "fix":
        return _links_fix(cfg, apply=args.yes, prune=args.prune_empty)
    if args.action == "rename":
        return _links_rename(cfg, apply=args.yes)
    if args.action == "merge":
        if len(args.names) != 1 or not args.into:
            raise PlanError("usage: plans.py links merge <folder> --into <folder>")
        return _links_merge(cfg, args.names[0], args.into)
    if args.action == "claim":
        if len(args.names) != 2:
            raise PlanError("usage: plans.py links claim <folder> <identity>")
        return _links_claim(cfg, *args.names)
    return _links_show(cfg, as_json=args.json)


def cmd_link(args: argparse.Namespace, ws: Workspace) -> int:
    """Which repository this clone is, and which store folder holds its plans — shown or changed."""
    cfg = ws.require_config()
    routing = ws.routing
    clone = clone_identity(routing.repo_root) if routing.repo_root else None
    if clone is None:
        raise PlanError(f"{args.path} is not inside a git repository")
    if args.remote:
        return _link_remote(cfg, clone, routing, args.remote)
    if args.to:
        return _link_to(cfg, clone, routing, args.to)
    if args.new is not None:
        return _link_new(cfg, clone, routing, args.new)
    if args.move_to:
        return _link_move_to_private(cfg, routing)
    return _show_link(cfg, clone, routing, as_json=args.json)


def resolve(start: Path, cfg: Config) -> Routing:
    root = repo_root_of(start)
    if root is None:
        return Routing("needs-decision", f"{start} is not inside a git repository", None, None, None, "no rule", None)

    # The store mirror is keyed on the REPOSITORY, never on this particular checkout, so every
    # worktree of a repo shares one mirror and one `absorb` queue and a plan written on a feature
    # branch is visible from main. `repo_root` below deliberately stays the checkout: `mode = "repo"`
    # then still writes into the worktree's own `plans/`, where the file travels with the branch it
    # was committed on — which is already the right answer there, and is why this is an asymmetry
    # rather than a blanket "resolve every worktree to its main checkout".
    #
    # Measured 2026-09-04 before this line existed: `where` from a worktree returned `verdict: ok`
    # into `<store>/<root>/<repo>/.claude/worktrees/<name>`, a directory the main checkout's `list`
    # and `absorb` never look in — and a plan filed *for* that repo by another session landed in the
    # main mirror, which the worktree session's `absorb` never looks in. Both directions silent.
    main = linked_worktree_of(root) or root
    try:
        rel = main.resolve().relative_to(cfg.projects_root.resolve()).as_posix()
    except (ValueError, OSError):
        rel = None

    # Read from the repository, not from the checkout: every worktree of a repo shares its remote,
    # the same reason `main` above is the repository rather than this particular tree.
    remote = remote_of(main)
    rule, source = match_rule(cfg, rel, remote)
    # The store lookup lives here and nowhere else: every command that writes, reads, moves or
    # archives a store-held plan goes through `routing.store`/`store_dir`, so one substitution
    # routes all of them and none of them has to know a tier or a link table exists.
    clone = clone_identity(main)
    place = store_route(cfg, clone, rel) if clone is not None else StoreRoute(None, None, None, False)
    store_dir = None if place.store is None or place.folder is None else place.store.path / place.folder
    ok = Routing(
        "ok",
        "",
        root,
        rel,
        rule,
        source,
        store_dir,
        remote,
        store=place.store,
        folder=place.folder,
        identity=place.identity,
        linked=place.linked,
        note=place.note,
        refusal=place.refusal,
    )

    def decide(reason: str) -> Routing:
        return replace(ok, verdict="needs-decision", reason=reason)

    if rule is not None and rule.write == "repo" and (refusal := foreign_org_refusal(cfg, remote, rel, source)):
        return decide(refusal)
    if rule is not None and "repo" in rule.read and repo_ownership(cfg, rel, remote) == SHARED:
        return decide(
            f"{rel} is shared — an organisation you contribute to, with its own tracker — so its plans "
            f"go to the store and never into the repo, whatever {source} says. Remove that entry, or "
            f"classify the root as your own: plans.py config set ownership.{(rel or '').split('/')[0]} own"
        )

    if rule is None and source == OWNERSHIP_UNDECIDED_SOURCE and store_dir is not None and plans_in(store_dir, "store"):
        # The store side of the same evidence `_ownership_rule` reads in the repo: plans already
        # filed in the store for this repo are the choice it made before ownership decided anything.
        return replace(ok, rule=Rule(("store",), "store"), source=OWNERSHIP_STORE_SOURCE)
    if rule is None and source == OWNERSHIP_UNDECIDED_SOURCE:
        return decide(
            f"{rel} is your own repo and has no plans yet. Ask the user once, for this repo only: keep "
            f"its plans in the repo (a committed plans/ directory) or in the store outside it? Then "
            f"record it: plans.py config set repos.{rel} repo   (or store)"
        )
    if rule is None:
        reason = f"no rule matches {rel or root} and no default is set in {cfg.path}" if cfg.exists else no_config(cfg)
        return decide(reason)
    # A link-table decision stops store *writes* and nothing else, so it is carried on an ok route
    # rather than turned into a verdict: every writer into the store checks it (`write_dir`,
    # `require_store_write`), while `list`, `refs` and the rest keep working — a reader deciding
    # what to do about the message needs to see the plans it is about.
    if "store" in rule.read and store_dir is None and not place.refusal:
        reason = (
            f"{root} is not under projects_root ({cfg.projects_root}), so its store path cannot be "
            f'mirrored; move the clone under it or give this repo a mode = "repo" entry'
        )
        return decide(reason)
    return ok


def no_config(cfg: Config) -> str:
    return f"this machine is not set up: no config file at {cfg.path}"


# What every command says on a machine with no config. It used to say `config init` in one place,
# `install` in another, and offer "repo | store | both" as though one repo's route were the question,
# when the question is the whole machine's onboarding (measured from zero, 2026-12-09).
ONBOARDING_NEXT = (
    "next:    plans.py install --explain — put each decision to the user, record each answer with "
    "config set, then plans.py install"
)


def route_choices() -> str:
    """The line after an undecided route: onboarding first on a bare machine, the route otherwise."""
    if not config_path().exists():
        return ONBOARDING_NEXT
    return "choices: repo | store | both — ask the user, then record it with plans.py config set repos.<path> <choice>"


def require_ok(routing: Routing) -> Routing:
    if routing.verdict != "ok":
        raise NeedsDecision(routing.reason)
    return routing


# --------------------------------------------------------------------------------------------
# plan files


@dataclass(frozen=True)
class PlanFile:
    path: Path
    where: str
    status: str
    updated: str
    tags: Counter[str]
    depends_on: tuple[str, ...] = ()
    migrated: bool = False
    source_plan: str = ""
    # What `decode_plan` found the file in; anything but `utf-8` is for `fix` to convert.
    encoding: str = PLAN_ENCODING
    # The plan's own `# ` heading, so a listing can say what a plan is about without a Read: before
    # 2026-12-09 every "what is this one?" cost a second command per plan.
    title: str = ""
    # `wait: YYYY-MM-DD`, a snooze written by `set-status --wait`: `list` hides the plan until then
    # and counts it, so a deliberately parked idea stops costing a row without vanishing.
    wait: str = ""
    # The whole text, kept for `search`, which would otherwise read every file a second time.
    text: str = field(default="", repr=False, compare=False)

    @property
    def group(self) -> str:
        for known in STATUS_ORDER:
            if self.status.startswith(known):
                return known
        return "unknown"


def status_is_known(status: str) -> bool:
    """Whether a status line is in the vocabulary at all. `blocked on …` and `superseded by …` carry
    a free-form reason; everything else has to match exactly, or it is drift."""
    return status in STATUS_EXACT or status.startswith(STATUS_PREFIXES)


def now_utc() -> str:
    """This minute as ISO 8601 in UTC, `2026-12-09T14:05:00Z` — the one shape a stamped moment takes."""
    return datetime.now(UTC).replace(second=0, microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def normalized_status(status: str, *, force: bool = False) -> str:
    """The status `set-status` writes: in the vocabulary, with its keyword lowercased, on one line.

    `set-status` is the only command that runs the gate, and it accepted anything: `ready` and
    `done` exited 0, and a real plan carried `ready` as drift (2026-12-09). `Planned` slipped past
    a gate that compared case-sensitively. `--force` still writes an unknown status, as drift that
    `list` and `doctor` report, but never one spanning lines.
    """
    status = status.strip()
    if any(ord(char) < 0x20 for char in status):
        raise PlanError("a status is one line: drop the line break and re-run")
    lowered = status.lower()
    if lowered in STATUS_EXACT:
        return lowered
    for prefix in STATUS_PREFIXES:
        if lowered.startswith(prefix):
            return prefix + status[len(prefix) :]
    if force:
        return status
    known = ", ".join(STATUS_EXACT)
    raise PlanError(
        f"{status!r} is not a status. Use one of {known}, or 'blocked on <reason>' or "
        "'superseded by <plan>'. (set-status --force writes it anyway, as drift that list and doctor report)"
    )


def today() -> str:
    # tz-aware on purpose (ruff DTZ), then converted back to the machine's local calendar date,
    # which is the date a person reading the filename means.
    return datetime.now(UTC).astimezone().date().isoformat()


# --------------------------------------------------------------------------------------------
# reading plan text, and the frontmatter block
#
# A plan is UTF-8, without a byte-order mark, with LF line ends: every writer here produces that,
# and `fix` converts a plan that arrived otherwise. Readers still accept a BOM, UTF-16 and cp1252,
# because the failure they replace was a crash: one cp1252 plan in a sibling repo raised
# UnicodeDecodeError out of `list` and `doctor` in every repo on the machine (reproduced 2026-12-09).
# Attachments are not plans and are read as they come; see `scannable_text`.


def decode_plan(raw: bytes) -> tuple[str, str]:
    """`raw` as text, and the encoding it was in: `utf-8`, `utf-8-bom`, `utf-16` or `cp1252`.

    The last is the fallback for bytes that are not UTF-8 at all, which is what a Windows editor or
    PowerShell 5's `Out-File` writes. cp1252 decodes every byte, so this never raises.
    """
    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return raw.decode("utf-16", errors="replace"), "utf-16"
    if raw.startswith(codecs.BOM_UTF8):
        try:
            return raw[len(codecs.BOM_UTF8) :].decode("utf-8"), "utf-8-bom"
        except UnicodeDecodeError:
            return raw[len(codecs.BOM_UTF8) :].decode("cp1252", errors="replace"), "cp1252"
    try:
        return raw.decode("utf-8"), PLAN_ENCODING
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace"), "cp1252"


def plan_text(path: Path, *, strict: bool = True) -> str:
    """A plan's text. `strict` refuses one that is not UTF-8 rather than guess at what it says.

    Strict is for a command acting on one named plan, which would otherwise write a guess back.
    Lenient is for a command reading many, where one odd file must not stop the rest.
    """
    text, encoding = decode_plan(path.read_bytes())
    if strict and encoding not in (PLAN_ENCODING, "utf-8-bom"):
        raise PlanError(f"{path} is {encoding}, not UTF-8 — `plans.py fix` converts it, then re-run")
    return text


def _frontmatter_end(lines: list[str]) -> int | None:
    """The index of the closing `---`, or None when the file has no complete frontmatter block.

    An opening fence with no closing one is not frontmatter. Read as one, `set-status` raised
    StopIteration on it and the parser took the whole file for keys (reproduced 2026-12-09).
    """
    if not lines or lines[0].lstrip(BOM).strip() != "---":
        return None
    return next((index for index, line in enumerate(lines[1:], start=1) if line.strip() == "---"), None)


def _frontmatter_entries(lines: list[str], end: int) -> list[tuple[str, list[str]]]:
    """Each top-level entry as `(key, its lines)`, an indented line belonging to the entry above.

    Grouping is what lets a key be dropped whole. A folded `status: >-` dropped line by line left its
    continuation lines under `updated:`, which YAML then read as part of that value.
    """
    entries: list[tuple[str, list[str]]] = []
    for line in lines[1:end]:
        if line[:1] in (" ", "\t") and entries:
            entries[-1][1].append(line)
            continue
        key = line.partition(":")[0].strip() if ":" in line and not line.lstrip().startswith("#") else ""
        entries.append((key, [line]))
    return entries


def _entry_value(raw: list[str]) -> str:
    """One entry's value: a plain or quoted scalar, a folded or literal block, or a block list."""
    value = raw[0].partition(":")[2].strip()
    rest = [line.strip() for line in raw[1:] if line.strip()]
    if value in (">", ">-", ">+", "|", "|-", "|+"):
        return ("\n" if value.startswith("|") else " ").join(rest)
    if not value and rest and all(item.startswith("- ") for item in rest):
        # A YAML block list, which is what Obsidian's Properties writes. Read in the inline shape the
        # rest of this file already parses, `[a, b]`, so neither spelling is the wrong one.
        return "[" + ", ".join(unquote_scalar(item[2:].strip()) for item in rest) + "]"
    return unquote_scalar(value)


def parse_frontmatter(text: str) -> dict[str, str]:
    """The flat `key: value` block between the opening and closing `---`, values unquoted."""
    lines = text.splitlines()
    end = _frontmatter_end(lines)
    if end is None:
        return {}
    return {key: _entry_value(raw) for key, raw in _frontmatter_entries(lines, end) if key}


def rewrite_frontmatter(
    text: str,
    put: dict[str, str] | None = None,
    drop: Iterable[str] = (),
    *,
    lead: tuple[str, ...] = (),
    after: str | None = None,
) -> str:
    """`text` with keys set (values rendered by `yaml_scalar`) and keys dropped, the body untouched.

    `lead` keys open the block in that order; any other key in `put` replaces its own entry in
    place, or when new goes after `after` (else at the end). Every key is matched by its parsed name,
    so `repo_alias` survives dropping `repo`, and a key's continuation lines go with it. The result
    is UTF-8 text with LF line ends and no BOM, which is the plan standard. A file with no complete
    frontmatter block is returned unchanged; callers that need one check first.
    """
    put = dict(put or {})
    lines = text.splitlines()
    end = _frontmatter_end(lines)
    if end is None:
        return text
    gone = set(drop) | set(put)
    rendered = {key: f"{key}: {yaml_scalar(value)}" for key, value in put.items()}
    front = [rendered[key] for key in lead if key in rendered]
    placed = set(lead) & set(rendered)
    for key, raw in _frontmatter_entries(lines, end):
        if key in gone:
            if key in rendered and key not in placed:
                front.append(rendered[key])
                placed.add(key)
            continue
        front.extend(raw)
        if key and key == after:
            front.extend(rendered[k] for k in rendered if k not in placed)
            placed.update(rendered)
    front.extend(rendered[k] for k in rendered if k not in placed)
    return "\n".join(["---", *front, *lines[end:], ""])


# A YAML plain scalar cannot open with one of these, and cannot contain `: ` or ` #` anywhere.
YAML_INDICATORS = tuple("-?:,[]{}#&*!|>'\"%@`")


def yaml_scalar(value: str) -> str:
    """`value` as a frontmatter scalar: plain where YAML reads it back unchanged, single-quoted where not.

    `blocked on <reason>` is free text by design, and a reason naming a config key or a syntax holds
    a colon naturally. Written plain, `status: blocked on accepting uses: $/` parses as a nested
    mapping. Confirmed 2026-09-28: a repo's CI `dprint check` failed on exactly that line, after
    `set-status` had accepted it and printed the transition. Quoting keeps the reason as written;
    single quotes because their only escape is a doubled `'`, which `unquote_scalar` reverses.
    """
    if any(ord(char) < 0x20 for char in value):
        # A newline written plain injected a second key: `set-status` given "blocked on a\nstatus:
        # landed" wrote a block the parser read as `landed`, past the gate (reproduced 2026-12-09).
        # Double quotes are the only YAML style that can carry a control character as an escape.
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        for char, escape in (("\n", "\\n"), ("\r", "\\r"), ("\t", "\\t")):
            escaped = escaped.replace(char, escape)
        return '"' + "".join(c if ord(c) >= 0x20 else f"\\x{ord(c):02x}" for c in escaped) + '"'
    # YAML ends a plain scalar at `: ` and at ` #`, and nowhere else inside it, so those decide. A bare
    # `:` was enough to quote until 2026-12-09, which wrapped every ISO timestamp in quotes.
    needs_quotes = (
        not value
        or value != value.strip()
        or value.startswith(YAML_INDICATORS)
        or ": " in value
        or value.endswith(":")
        or " #" in value
        or "\t#" in value
    )
    if not needs_quotes:
        return value
    return "'" + value.replace("'", "''") + "'"


_DOUBLE_ESCAPES = {"n": "\n", "r": "\r", "t": "\t", '"': '"', "\\": "\\", "/": "/", "0": "\0"}


def unquote_scalar(value: str) -> str:
    """The inverse of `yaml_scalar`, and YAML's reading of a hand-written value.

    Quotes come off only when they wrap the whole value: `blocked on 'upstream'` is a plain scalar
    that happens to end in a quote, and stripping from both ends read it back as
    `blocked on 'upstream`. A plain value ends at ` #`, where YAML's comment begins, which is also
    what turns the template's `source_plan: # …` placeholder into the empty value it means.
    """
    if len(value) >= 2 and value[0] == value[-1] == "'":
        return value[1:-1].replace("''", "'")
    if len(value) >= 2 and value[0] == value[-1] == '"':
        return re.sub(
            r"\\x([0-9a-fA-F]{2})|\\(.)",
            lambda m: chr(int(m.group(1), 16)) if m.group(1) else _DOUBLE_ESCAPES.get(m.group(2), m.group(0)),
            value[1:-1],
        )
    if value.startswith("#"):
        return ""
    return re.split(r"\s#", value, maxsplit=1)[0].rstrip()


def strip_frontmatter_key(text: str, key: str) -> str:
    """Drop `key:` from the frontmatter block, leaving the body untouched.

    The counterpart to the insertion `move --to store` makes. Scoped to the frontmatter block, so a
    body line that happens to begin with the key is never touched, and a file with no closing fence
    is returned unchanged rather than truncated.
    """
    return rewrite_frontmatter(text, drop=(key,))


def parse_depends_on(value: str) -> tuple[str, ...]:
    """`depends_on: [repo-a, repo-b]` — the flat inline list the convention specifies, nothing more."""
    return tuple(part.strip().strip("\"'") for part in value.strip().strip("[]").split(",") if part.strip())


# A `depends_on` entry naming a plan rather than a repo: a dated filename, with or without `.md` or a
# directory in front. Anything else is a repo name, which is what the field held before 2026-12-10.
PLAN_DEPENDENCY_RE = re.compile(r"(?:^|/)(\d{4}-\d{2}-\d{2}-[a-z0-9][a-z0-9-]*?)(?:\.md)?$")


def plan_dependencies(plan: PlanFile) -> tuple[str, ...]:
    """The plans this one waits on, as filename stems."""
    return tuple(m.group(1) for name in plan.depends_on if (m := PLAN_DEPENDENCY_RE.search(name)))


def repo_dependencies(plan: PlanFile) -> tuple[str, ...]:
    """The sibling repos this one waits on."""
    return tuple(name for name in plan.depends_on if not PLAN_DEPENDENCY_RE.search(name))


def read_plan(path: Path, where: str) -> PlanFile:
    text, encoding = decode_plan(path.read_bytes())
    fields = parse_frontmatter(text)
    return PlanFile(
        encoding=encoding,
        title=heading_of(text),
        text=text,
        path=path,
        where=where,
        status=fields.get("status", "(no status)"),
        updated=fields.get("updated", ""),
        tags=count_tags(text),
        depends_on=parse_depends_on(fields.get("depends_on", "")),
        wait=fields.get("wait", ""),
        migrated=bool(MIGRATED_RE.search(text)),
        # The emitted template leaves this as a `#` comment when nobody filled it in, and a comment
        # is not an answer — strip it back to blank so "unfilled" and "deliberately empty" read the
        # same to every caller, which is what they mean: no named owner to go and check.
        source_plan="" if fields.get("source_plan", "").lstrip().startswith("#") else fields.get("source_plan", ""),
    )


def heading_of(text: str) -> str:
    """The first `# ` heading after the frontmatter, as written; empty when the plan has none."""
    lines = text.splitlines()
    end = _frontmatter_end(lines)
    for line in lines[(end + 1) if end is not None else 0 :]:
        if line.startswith("# "):
            return line[2:].strip()
    return ""


GIST_WIDTH = 140


def gist_of(text: str) -> str:
    """The plan's first sentence of prose after its heading, on one line, or empty.

    Agents picking a plan for a piece of work chose right from this as often as from a summary written
    for the purpose (59% of 80 picks each, 2026-12-23), so no `summary:` field is asked of anyone.
    """
    lines = text.splitlines()
    end = _frontmatter_end(lines)
    for block in re.split(r"\n\s*\n", _without_fences("\n".join(lines[(end + 1) if end is not None else 0 :]))):
        prose = [line.strip() for line in block.splitlines() if not line.lstrip().startswith("#")]
        said = " ".join(filter(None, prose))
        if said and not said.startswith(("|", "<", "[NEEDS", "---")):
            said = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", said.lstrip(">-* "))
            said = re.sub(r"\*\*|`", "", said)
            return re.split(r"(?<=[.!?])\s+(?=[A-Z\"'(])", said, maxsplit=1)[0]
    return ""


def _without_fences(text: str) -> str:
    return re.sub(r"^```.*?^```[^\n]*$", "", text, flags=re.MULTILINE | re.DOTALL)


def holds_plans(directory: Path) -> bool:
    """Whether a directory has a plan file in it, without reading any: `plans_in` parses every file,
    and asking this through it was 0.16 s of `doctor`'s 0.83 s on this machine (2026-12-10)."""
    return directory.is_dir() and any(path.name != "README.md" for path in directory.glob("*.md"))


def plans_in(directory: Path, where: str) -> list[PlanFile]:
    if not directory.is_dir():
        return []
    return [read_plan(path, where) for path in sorted(directory.glob("*.md")) if path.name != "README.md"]


def plan_files(routing: Routing) -> list[PlanFile]:
    found: list[PlanFile] = []
    for where, directory in routing.read_dirs():
        found.extend(plans_in(directory, where))
    return found


class ScopedPlan(NamedTuple):
    """A plan together with the repo it belongs to, which is what a listing row is.

    `repo` is the path relative to `projects_root`, or `_unscoped` for the area that belongs to no
    repo yet — the same string the `--json` payload calls `repo`.
    """

    repo: str
    plan: PlanFile


def family_plans(cfg: Config, repos: list[str]) -> list[ScopedPlan]:
    """Every plan on the machine, paired with the repo it belongs to, plus the unscoped area.

    Both possible directories are read for every repo, rather than only the ones its rule names:
    discovery must not depend on the routing config being complete, or the one repo nobody has
    routed yet is exactly the one whose backlog stays invisible. Cheap because `repo_paths` stops
    at each `.git` — no repo's own contents are walked.
    """
    found: list[ScopedPlan] = []
    seen: set[Path] = set()

    def read(label: str, directory: Path, where: str) -> None:
        key = directory.expanduser().resolve()
        if key not in seen:
            seen.add(key)
            found.extend(ScopedPlan(label, plan) for plan in plans_in(directory, where))

    # Linked folders first, from the tables rather than from the clones: a folder whose repository
    # has no clone at a matching path — a parallel clone's, one checked out elsewhere, one on another
    # machine — was invisible to a listing that walked clone paths, which is half of what the link
    # table exists to fix. The clone-path folder is read after, for every repository not linked yet.
    for store in cfg.stores():
        for folder in sorted(set(read_links(store).entries.values())):
            read(folder, store.path / folder, "store")
    found.extend(repo_held_plans(cfg, repos))
    for rel in repos:
        read(rel, cfg.store_for(rel).path / rel, "store")
    found.extend(ScopedPlan(UNSCOPED_DIR, plan) for plan in plans_in(cfg.unscoped, "unscoped"))
    return found


def repo_held_plans(cfg: Config, repos: list[str]) -> list[ScopedPlan]:
    """Every repo's own `plans/`, one entry per plan per **repository** rather than per clone.

    Two clones of one repository hold the same committed plans, so reading every clone listed each
    plan once per checkout. Clones are grouped by the same identity the link table uses, and each
    plan filename is listed once: the copy with the newest `updated:`, so a clone that has pulled
    wins over one that has not, and on a tie the preferred clone's — the shallowest path, then the
    first alphabetically, which puts a main checkout ahead of `<repo>-<purpose>/<repo>` wrappers.
    A plan that exists in only one clone is still listed, since hiding uncommitted or unpulled work
    would be the worse error. Only clones actually holding plans are asked for an identity, so the
    git calls scale with plan-holding repos, not with the machine.
    """
    groups: dict[str, list[tuple[str, list[PlanFile]]]] = {}
    for rel in repos:
        held = plans_in(cfg.projects_root / rel / "plans", "repo")
        if not held:
            continue
        clone = clone_identity(cfg.projects_root / rel)
        key = identity_key(clone.own) if clone is not None and clone.own else f"{FILE_IDENTITY}{rel}"
        groups.setdefault(key, []).append((rel, held))
    found: list[ScopedPlan] = []
    for clones in groups.values():
        clones.sort(key=lambda entry: (entry[0].count("/"), entry[0]))
        label = clones[0][0]
        chosen: dict[str, PlanFile] = {}
        for _, held in clones:
            for plan in held:
                current = chosen.get(plan.path.name)
                if current is None or plan.updated > current.updated:
                    chosen[plan.path.name] = plan
        found.extend(ScopedPlan(label, plan) for plan in chosen.values())
    return found


def visible_dirs(cfg: Config, routing: Routing) -> list[PlanDir]:
    """Every directory a session in this repo can see a plan in, whatever the route says.

    The route decides where a *write* lands; a read that obeys it cannot see a plan filed into the
    store mirror from another repo, so `set-status` and friends could not act on one at all. Same
    argument, and the same fix, as the per-repo listing.
    """
    dirs = [PlanDir(where, found) for where in ("repo", "store") if (found := routing.dir_for(where)) is not None]
    return [*dirs, PlanDir("unscoped", cfg.unscoped)]


def locate(cfg: Config, routing: Routing, name: str) -> PlanFile:
    """Resolve a plan by path, or by bare filename across every directory this repo can see."""
    candidate = Path(name)
    if candidate.is_file():
        resolved = candidate.resolve()
        for where, directory in visible_dirs(cfg, routing):
            if resolved.parent == directory.resolve():
                return read_plan(resolved, where)
        return read_plan(resolved, "outside")

    visible = [plan for where, directory in visible_dirs(cfg, routing) for plan in plans_in(directory, where)]
    matches = [plan for plan in visible if plan.path.name == Path(name).name]
    if not matches and len(name) >= MIN_PARTIAL_NAME:
        # A unique part of the filename is enough, as zk, nb and adr-tools accept: an agent that
        # knows a plan by its topic should not have to list the directory first to spell its date.
        needle = name.lower().removesuffix(".md")
        matches = [plan for plan in visible if needle in plan.path.name.lower()]
        if len(matches) > 1:
            names = "\n  ".join(sorted(plan.path.name for plan in matches))
            raise PlanError(f"{name!r} matches {len(matches)} plans — name one:\n  {names}")
    if not matches:
        searched = ", ".join(str(d.path) for d in visible_dirs(cfg, routing)) or "(no readable directory)"
        raise PlanError(f"no plan named {name!r} in {searched}")
    if len(matches) > 1:
        joined = ", ".join(str(m.path) for m in matches)
        raise PlanError(f"{name!r} is ambiguous — pass a full path. Matches: {joined}")
    return matches[0]


# Below this a fragment matches too much to be a name, and a typo should fail rather than resolve.
MIN_PARTIAL_NAME = 4


class TagHit(NamedTuple):
    """One open `[TAG: ...]` line in a plan, with the line number to cite it by."""

    line: int
    text: str


def tag_lines(text: str) -> Iterator[tuple[int, str, str]]:
    """`(line number, tag name, line)` for every anchored tag outside a fenced code block.

    A fence is skipped because an example of the syntax inside one is not an open item, and it
    blocked `planned` with `--force`, which the convention forbids, as the only way past.
    """
    fence: str | None = None
    for number, line in enumerate(text.splitlines(), start=1):
        opened = FENCE_RE.match(line)
        if opened:
            marker = opened.group(1)
            fence = None if fence == marker else (fence or marker)
            continue
        if fence is None and (match := TAG_RE.match(line)):
            yield number, match.group(1), line


def count_tags(text: str) -> Counter[str]:
    return Counter(tag for _, tag, _ in tag_lines(text))


def open_tags(path: Path, tag: str) -> list[TagHit]:
    lines = tag_lines(plan_text(path, strict=False))
    return [TagHit(number, line.strip()) for number, name, line in lines if name == tag]


# --------------------------------------------------------------------------------------------
# confidentiality


@dataclass(frozen=True)
class LayoutProblem:
    """One thing wrong with the shape of the projects tree, as `doctor` should report it."""

    where: str
    kind: str
    detail: str


def looks_bare(path: Path) -> bool:
    """A bare repository: the git directory itself, with no working tree wrapped around it.

    Checked by shape rather than by asking git, to keep the walk free of a subprocess per
    directory. The three entries below are present in every bare repo and in no ordinary one.
    """
    return all((path / name).exists() for name in ("HEAD", "objects", "refs"))


def linked_worktree_of(path: Path) -> Path | None:
    """The repository this directory is a linked worktree of, or None if it is not one.

    In a linked worktree `.git` is a plain **file** whose whole content is
    `gitdir: <repo>/.git/worktrees/<name>`, so the question is answered by one small read at the
    path the walk already stats — no `git worktree list` subprocess per candidate. Measured
    2026-09-04 across all three layouts in the wild: VS Code's default `<repo>.worktrees/<name>`,
    the flat `<repo>-<branch>` beside the checkout, and Claude Code's nested `.claude/worktrees/`.

    A submodule puts a `.git` file there too — `gitdir: ../../.git/modules/<path>`, relative where a
    worktree's is absolute — and is a repository in its own right, so the `worktrees` segment is
    what decides rather than the file's mere existence.
    """
    marker = path / ".git"
    if not marker.is_file():  # a directory (the main checkout), or absent
        return None
    try:
        content = marker.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None
    if not content.startswith("gitdir:"):
        return None
    gitdir = Path(content.removeprefix("gitdir:").strip())
    if not gitdir.is_absolute():
        gitdir = (path / gitdir).resolve()
    if gitdir.parent.name != "worktrees":
        return None  # a submodule's `.git/modules/<path>`, or something else entirely
    common = gitdir.parent.parent  # the git directory: `<repo>/.git`, or a bare repo
    return common.parent if common.name == ".git" else common


def is_repository(path: Path) -> bool:
    """Whether a directory is itself a repository rather than a directory holding them.

    Ordinary or bare. Same shape test the walk uses, so "collection" means the same thing to
    discovery and to the confidentiality derivation — they disagreed at depth 1, which is what let a
    repo's own name be split as though it were an organisation.

    A linked worktree is not one. It is a second working tree of a repo already enrolled under its
    own path, and counting it again is what made one repo read as three.
    """
    return ((path / ".git").exists() and linked_worktree_of(path) is None) or looks_bare(path)


class ProjectsWalk(NamedTuple):
    """What one walk of the projects tree found: the repos, and what was wrong on the way."""

    repos: list[str]
    problems: list[LayoutProblem]


def walk_projects(cfg: Config) -> ProjectsWalk:
    """Every git repo under the projects root, plus everything wrong with the tree on the way.

    Stops descending the moment a `.git` is found, so a repo's own internal directory names never
    leak into the walk — collecting `src`, `tests` and `.venv` as if they identified a client is
    what makes a confidentiality gate noisy enough to be ignored.
    """
    if not cfg.projects_root.is_dir():
        return ProjectsWalk([], [])
    if (cfg.projects_root / ".git").exists():
        # Fatal rather than reported: the walk would return `["."]`, collapsing the whole tree into
        # one repo, hiding every real one, and leaving `scan` with almost no terms — a
        # confidentiality gate that passes because it can no longer see anything. Every answer
        # downstream of this is wrong, so stopping beats continuing.
        raise PlanError(
            f"{cfg.projects_root} is itself a git repository, but it must be a plain directory "
            "holding repos. Every repo under it would be invisible and `scan` would derive almost "
            "no terms, so this is refused rather than reported."
        )

    walk = _Walk(cfg)
    walk.visit(cfg.projects_root, 0)
    return ProjectsWalk(walk.found, walk.problems)


@dataclass(frozen=True)
class _Walk:
    """The projects-tree walk, as an object so each step is its own small function."""

    cfg: Config
    found: list[str] = field(default_factory=list)
    problems: list[LayoutProblem] = field(default_factory=list)

    def note(self, path: Path, kind: str, detail: str) -> None:
        rel = path.relative_to(self.cfg.projects_root).as_posix()
        self.problems.append(LayoutProblem(rel, kind, detail))

    def children_of(self, path: Path, depth: int) -> list[Path] | None:
        """The directories worth descending into, or None when this path is not a collection."""
        if looks_bare(path):
            self.note(path, "bare repo", "a git directory with no working tree: neither a repo nor a collection")
            return None
        if depth >= MAX_REPO_DEPTH:
            # Only worth reporting when a repo is actually being lost. Every ordinary `src/` or
            # `docs/` sits at this depth too, and reporting all of them buried the real findings
            # 8-deep in noise on this author's machine — a gate nobody can read is a gate nobody
            # runs. One peek costs a single listing at the boundary.
            if self.hides_a_repo(path):
                self.note(path, "too deep", f"a repo below it is not searched: depth {MAX_REPO_DEPTH} is the limit")
            return None
        try:
            entries = sorted(path.iterdir())
        except OSError as exc:
            self.note(path, "unreadable", f"{type(exc).__name__}: nothing below it can be seen")
            return None
        return [child for child in entries if self.worth_visiting(child)]

    def hides_a_repo(self, path: Path) -> bool:
        """Whether anything one level below the depth limit is a repo. One listing, no recursion."""
        try:
            return any(
                (child / ".git").exists() and linked_worktree_of(child) is None
                for child in path.iterdir()
                if child.is_dir()
            )
        except OSError:
            return False

    def worth_visiting(self, child: Path) -> bool:
        if child.name.startswith(".") or not child.is_dir():
            return False
        # A Windows junction is not a symlink to `is_symlink()`, so one pointing at a repo enrolled it
        # a second time (reproduced 2026-12-09). `is_junction` exists from Python 3.12.
        if child.is_symlink() or getattr(child, "is_junction", lambda: False)():
            # Never followed. Git resolves symlinks, so a link to a repo inside the root just
            # enrolls the same repo a second time under a different path — measured 2026-08-29, one
            # plan file listed twice as two plans. A link to a repo outside the root is worse:
            # discovery accepts it while `where` refuses it as not under projects_root, so it is
            # counted and its name reaches the private-term list while being unusable.
            self.note(child, "symlink", "not followed; plan in the repo at its real path instead")
            return False
        return True

    def visit(self, path: Path, depth: int) -> bool:
        """Returns whether any repo was found at or beneath this path."""
        if (path / ".git").exists():
            main = linked_worktree_of(path)
            if main is not None:
                # Noted rather than silently dropped, on the symlink precedent above: a directory
                # that looks enrollable and deliberately is not needs to say so, or the next reader
                # files it as a discovery bug. Enrolling it instead gave one repo three rows, three
                # store mirrors and put its branch name in the private term list.
                self.note(path, "worktree", f"a linked worktree of {main}; plan in that checkout instead")
                return False
            self.found.append(path.relative_to(self.cfg.projects_root).as_posix())
            return True
        children = self.children_of(path, depth)
        if children is None:
            return False
        any_found = False
        for child in children:
            any_found = self.visit(child, depth + 1) or any_found
        if not any_found and depth > 0:
            # Informational, not a fault. A directory under a root holding no repos is simply not a
            # collection, and is correctly ignored — playgrounds, scratch folders and document
            # directories all land here legitimately. It is reported only under `--strict`, because
            # on a healthy machine it is the single largest source of output and acting on none of
            # it is the right answer.
            self.note(path, "no repos", "not a repo and holds none: ignored, which may be intended")
        return any_found


def repo_paths(cfg: Config) -> list[str]:
    return walk_projects(cfg).repos


def _root_name_terms(cfg: Config, public: set[str]) -> set[str]:
    """The names every non-public directory under the projects root contributes."""
    terms: set[str] = set()
    if not cfg.projects_root.is_dir():
        return terms
    for path in cfg.projects_root.iterdir():
        if not path.is_dir() or path.name in public or path.name.startswith("."):
            continue
        terms.add(path.name)
        if is_repository(path):
            # A repo cloned straight into the projects root is not an organisation, and splitting
            # its name is how ordinary words enter the term list. Measured 2026-08-29 against a
            # scratch root: `~/projects/loose-repo` contributed `loose`, `loose-repo` and **`repo`**
            # — a gate that flags the word "repo" in every document is a gate that gets switched
            # off, which is the exact failure the only-split-root-names rule was written to avoid.
            continue
        # An organisation appears in more forms than its directory name: a root called
        # `<org>.com-bitbucket-<something>` is the same client as an `@<org>.com` email address in
        # a doc. Splitting the root name on its separators catches both; the hosting words are
        # dropped because "github" and "com" identify nobody. Only ROOT names are split — splitting
        # repo names too would gate on ordinary words like "telemetry".
        terms.update(part for part in re.split(r"[.\-_]", path.name) if part.lower() not in HOSTING_WORDS)
    return terms


def private_terms(cfg: Config, repos: list[str], destination: str | None = None) -> list[str]:
    """Every name that must not appear in a repo you publish, derived from the machine itself.

    A hard-coded list would have to live somewhere, and the only places available are a published
    repo (the thing being protected) or a file nobody updates. Deriving from the directory layout
    instead means a new client root is covered the moment it is cloned, with nothing to maintain:
    every path component under a non-public root — the root, its projects, its repo names — is a
    name that identifies work that is not yours to disclose.

    `destination` is the root a write lands in, which makes this a flow check. Inside a contractor
    root, that client's own names and its own `[private_terms]` move freely between its repos, every
    other client's stay forbidden, and the names of your private repos are added — they may appear
    in your own plans, never in a client's.
    Anywhere else, every client's names and terms are forbidden, as before.
    """
    public = set(cfg.public_root_names())
    inside_client = destination is not None and cfg.activity_of(destination) == CONTRACTOR
    if inside_client and destination is not None:
        public.add(destination)
    terms = _root_name_terms(cfg, public)
    for rel in repos:
        parts = rel.split("/")
        if parts[0] not in public:
            terms.update(parts)
        elif inside_client and parts[0] != destination and cfg.activity_of(parts[0]) == PRIVATE:
            # Repo names only: a private root's own directory name is usually a word like
            # `personal`, and gating on it inside every client repo would be noise. On a flat
            # layout the first segment is the repo, so it is the name.
            terms.update(parts[1:] or parts)
    for root, names in cfg.client_terms.items():
        if root != destination:
            terms.update(names)
    terms.update(machine_terms())
    terms.update(cfg.private_extra)
    terms.difference_update(cfg.private_ignore)
    return sorted(term for term in terms if len(term) >= MIN_PRIVATE_TERM)


# Account and host names that identify nobody: a container's `root`, a CI runner's `runner`, a cloud
# image's default user. Gating on one would flag every page that says "root" in a repo published from
# that machine, and a gate that cries wolf is one somebody switches off.
GENERIC_MACHINE_NAMES = frozenset(
    {"root", "user", "admin", "administrator", "localhost", "runner", "ubuntu", "debian", "vscode", "codespace"}
    | {"docker", "node", "github", "build", "default", "guest"}
)


def machine_terms() -> set[str]:
    """This machine's own name and the account running on it, which the global rule forbids in a
    published repo as firmly as a client's name, and which nothing checked.

    Confirmed 2026-11-27: a plan filed for a public repo carried the Windows machine's hostname in a
    `--host <name>` command line, and `scan --mode staged` and `--mode tree` both reported 0 hits on
    the commit holding it. A personal `rg` before the push found it. The home path needs no term of
    its own, because it contains the username. Another machine's names cannot be derived from this
    one; they belong in `[private] extra`, and are never read out of `~/.ssh/config`, which the
    machine's agent permissions deny on purpose.
    """
    found: set[str] = set()
    for probe in (socket.gethostname, getpass.getuser):
        try:
            value = probe().strip()
        except (OSError, KeyError, ImportError):
            continue
        # `MY-PC.local` and `MY-PC.example.lan` are the same machine; its bare name is what leaks.
        name = value.split(".", 1)[0]
        if name and name.lower() not in GENERIC_MACHINE_NAMES:
            found.add(name)
    return found


# --- the owner's private repositories, which no folder on the machine need name ------------------------

OWN_NAMES_AGE = 24 * 3600  # how long a list from GitHub is taken before it is asked for again
# Repository names that are ordinary words, so that finding one in a line says nothing: `plans` is the store's
# own conventional name. Any other that is a word on this machine goes in `[private] ignore`.
ORDINARY_REPO_NAMES = frozenset(
    {"plans", "notes", "docs", "dotfiles", "config", "scripts", "tools", "test", "tests", "demo", "sandbox"}
    | {"playground", "website"}
)


class OwnRepos(NamedTuple):
    """The private repositories of the account `gh` is signed in to."""

    names: tuple[str, ...]  # each as `owner/name`
    unchecked: str | None  # what the scan could not check, or checked from an old list


def own_names_cache() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "plan-conveyor" / "private-repos.json"


def ask_github() -> tuple[str, ...]:
    """Raises `OSError` or `ValueError` with why, when GitHub cannot be asked."""
    command = ["gh", "repo", "list", "--visibility", "private", "--limit", "1000", "--json", "nameWithOwner"]
    gh = shutil.which("gh")
    if gh is None:
        raise OSError("gh is not installed")
    try:
        done = subprocess.run(
            [gh, *command[1:]],
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
        )
    except subprocess.TimeoutExpired as error:
        raise OSError("gh did not answer in 20 seconds") from error
    if done.returncode:
        raise OSError((done.stderr.strip().splitlines() or ["gh failed"])[0])
    return tuple(str(repo["nameWithOwner"]) for repo in json.loads(done.stdout))


def own_private_repos() -> OwnRepos:
    """From the cache while it is fresh, else from GitHub. No network and no login never fail a scan: the list
    there was is used, and what was not checked is said."""
    account = os.environ.get("GH_CONFIG_DIR", "")  # another one may be another account
    kept: dict[str, Any] = {}
    with contextlib.suppress(OSError, ValueError):
        kept = json.loads(own_names_cache().read_text(encoding="utf-8"))
    if kept.get("account") != account:
        kept = {}
    age = time.time() - float(kept.get("at") or 0)
    if kept and age < OWN_NAMES_AGE:
        return OwnRepos(tuple(kept["names"]), None)
    try:
        names = ask_github()
    except (OSError, ValueError, KeyError, TypeError) as error:
        if kept:
            old = f"your private repositories are taken from a list {age / 86400:.0f} day(s) old: {error}"
            return OwnRepos(tuple(kept["names"]), old)
        return OwnRepos((), f"the names of your private repositories on GitHub were NOT checked: {error}")
    with contextlib.suppress(OSError):
        own_names_cache().parent.mkdir(parents=True, exist_ok=True)
        said = json.dumps({"account": account, "at": time.time(), "names": names})
        own_names_cache().write_text(said, encoding="utf-8", newline="\n")
    return OwnRepos(names, None)


def own_repo_words(cfg: Config, root: Path | None) -> list[str]:
    """The names to match as whole words in what `root` publishes, saying on stderr what could not be checked.
    None for a repository that is itself one of the private ones: nothing it holds is published."""
    own = own_private_repos()
    if own.unchecked:
        print(f"not checked: {own.unchecked}", file=sys.stderr)
    if root is not None and own.names:
        url = git(["remote", "get-url", "origin"], root) or ""
        slug = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?/?$", url)
        if slug and slug.group(1).casefold() in {name.casefold() for name in own.names}:
            return []
    excepted = ORDINARY_REPO_NAMES | {word.casefold() for word in cfg.private_ignore}
    words = {name.rsplit("/", 1)[-1] for name in own.names}
    return sorted(word for word in words if len(word) >= MIN_PRIVATE_TERM and word.casefold() not in excepted)


class ScanHit(NamedTuple):
    """One line naming something that must not be published, and which term gave it away."""

    line: int
    term: str
    text: str


# Credentials, found in every scan whatever the machine's classification: secrets are the one thing
# no activity may publish, so detection is not a feature of any one of them (the user, 2026-11-25).
# Deliberately few and high-precision — each pattern is a vendor's documented token shape — because
# a secret check that cries wolf gets bypassed, and this one has no ignore list.
SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private key", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY")),
    ("AWS access key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("GitHub token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{60,})\b")),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("Anthropic key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}")),
    ("OpenAI key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9]{32,}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
)


def scan_text(text: str, terms: list[str], words: Sequence[str] = ()) -> list[ScanHit]:
    """Every secret and every private term in the text, terms case-insensitively. A term matches anywhere,
    one of `words` only as a whole word, of which a hyphen is a part.

    A secret is reported as `secret: <kind>` with the token itself redacted from the line, so the
    report never repeats what it found.
    """
    parts = [re.escape(term) for term in sorted(terms, key=len, reverse=True)]
    parts += [rf"(?<![\w-]){re.escape(word)}(?![\w-])" for word in sorted(words, key=len, reverse=True)]
    pattern = re.compile("|".join(parts), re.IGNORECASE) if parts else None
    hits: list[ScanHit] = []
    for number, line in enumerate(text.splitlines(), start=1):
        secret = next(((kind, found) for kind, rx in SECRET_PATTERNS if (found := rx.search(line))), None)
        if secret is not None:
            kind, found = secret
            hits.append(ScanHit(number, f"secret: {kind}", line.replace(found.group(0), "[redacted]").strip()))
            continue
        match = pattern.search(line) if pattern is not None else None
        if match:
            hits.append(ScanHit(number, match.group(0), line.strip()))
    return hits


class ScanTarget(NamedTuple):
    """One body of text to scan, under the label a hit in it is reported against."""

    label: str
    text: str


class UnreadPath(NamedTuple):
    """One path the scan enumerated and could not read, and whether it stands for a whole checkout.

    `nested` is carried rather than inferred from `why`, because the two cases want different
    advice: a nested checkout is a second scan to run, while a vanished or unreadable file is
    usually nothing to do. Confirmed 2026-09-04 by this scanner's own output — a staged deletion
    (still in `ls-files --cached`, gone from disk) was reported under "a nested checkout is one
    entry here", which is a true sentence about the wrong path.
    """

    name: str
    why: str
    nested: bool


class ScanPlan(NamedTuple):
    """What a scan read, and what it enumerated but could not read.

    The second half exists because a scanner that reports `0 hits` about a tree it did not fully
    read is worse than one that reports nothing: the number is the reason nobody looks again.
    """

    targets: list[ScanTarget]
    unread: list[UnreadPath]


def git_for_scan(args: list[str], root: Path, *, patch: bool = True) -> str:
    """What a scan reads from git — refusing, never answering `""`, when git could not be read.

    [PITFALL: **a scan that could not read reported `0 hit(s)`.** `git()` returns None on any
    failure, and the scan used to read it as `or ""`: an empty text has no hits, so a crash, a
    timeout or a broken repository printed the same verdict as a clean diff. Measured 2026-11-28: a
    decode failure did exactly that in a repo whose caller chained scan and commit with `;`, and the
    commit went in unscanned. Only an empty *success* is an empty diff.]
    """
    text = git(["-c", "core.quotePath=false", *args], root, timeout=PUSH_TIMEOUT)
    if text is None:
        raise PlanError(
            f"scan could not read `git {' '.join(args)}` in {root} — git failed or timed out, so nothing "
            "was scanned. Treat this as a refusal, not as a clean result."
        )
    # `--text` hands a UTF-16 file to the patch as bytes with a NUL after every ASCII character.
    # Dropping the NULs makes that text matchable, and costs nothing for a real UTF-8 patch.
    return text.replace("\x00", "") if patch else text


# What every scan of a history reads: a patch for each commit, a merge's own resolution included,
# and every file as text. Plain `git log -p` prints no diff for a merge, so a name that existed only
# in a conflict resolution scanned as 0 hits, and git shows a UTF-16 file as "Binary files differ",
# so its contents were never read (both reproduced 2026-12-09). `push` already passed `--cc`.
SCAN_LOG = ("log", "-p", "--cc", "--text")


def scannable_text(path: Path) -> str | None:
    """A file's text for the scan, in whatever encoding it arrived in, or None for a binary file.

    Attachments arrive as they come, so a UTF-16 transcript or a cp1252 note has to be read rather
    than skipped: before 2026-12-09 any file that did not decode as UTF-8 was taken for binary and
    scanned as 0 hits. A NUL byte in a file without a UTF-16 mark is what binary means here.
    """
    raw = path.read_bytes()
    if b"\x00" in raw[:8192] and not raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return None
    return decode_plan(raw)[0]


def plain_targets(path: Path) -> ScanPlan:
    """A file, or every file under a directory, that no repository holds yet, read as a plain tree.

    For checking something *before* it enters a repo: a transcript extracted into a scratchpad, a
    draft about to be filed into a store. Until 2026-11-25 the scan refused any path outside a
    repository, the only workaround was a hand-rolled `rg -f` over `--list-terms`, and the first such
    check reported every line of the file as a hit.
    """
    if not path.exists():
        raise PlanError(f"{path} does not exist")
    files = [path] if path.is_file() else sorted(p for p in path.rglob("*") if p.is_file() and ".git" not in p.parts)
    targets: list[ScanTarget] = []
    unread: list[UnreadPath] = []
    for file in files:
        name = file.name if file == path else file.relative_to(path).as_posix()
        try:
            text = scannable_text(file)
        except OSError as error:
            unread.append(UnreadPath(name, f"unreadable: {error.strerror or error}", nested=False))
            continue
        if text is not None:
            targets.append(ScanTarget(name, text))
    return ScanPlan(targets, unread)


def _added_side(patch: str) -> str:
    """A range's patch with its removal lines blanked, line numbers kept.

    A `-` line inside a range was published before the range began, so it is not what this range
    publishes. Counting it made a session's own redaction commits read as leaks: on 2026-11-30, 7
    of 9 hits in one session's range were the lines its redactions deleted. A name added and removed
    inside the range is still caught by its `+` line. `---` file headers are kept.
    """
    return "\n".join("" if line.startswith("-") and not line.startswith("---") else line for line in patch.split("\n"))


def _history_targets(root: Path, rev_range: str | None, commits: Sequence[str] | None) -> ScanPlan:
    if commits:
        patch = git_for_scan([*SCAN_LOG, "--no-walk=unsorted", *commits, "--"], root)
        return ScanPlan([ScanTarget(f"({len(commits)} named commit(s))", _added_side(patch))], [])
    if rev_range:
        return ScanPlan([ScanTarget(f"({rev_range})", _added_side(git_for_scan([*SCAN_LOG, rev_range], root)))], [])
    return ScanPlan([ScanTarget("(history)", git_for_scan([*SCAN_LOG, "--all"], root))], [])


def scan_targets(root: Path, mode: str, rev_range: str | None = None, commits: Sequence[str] | None = None) -> ScanPlan:
    """What to scan: the tracked working tree, the staged diff, what a push would publish, all of
    history, one range of it, or named commits of it.

    `outgoing` is the per-push gate, the one scan sessions actually run (decided 2026-11-29). It reads
    exactly `outgoing_range`, the range `push` already scans for a store, so a repo with old,
    already-owned hits in its history can still be checked for what is new. `--commits` is a harvest's
    retroactive "this session's commits" check: exactly those, so what a merge brought in is left to
    whoever made it, and of the merge itself only what it changed against its parents is read. A
    range from the session's first commit held 1167 commits, 23 of them its own, and timed out
    (2026-12-30).
    """
    if mode == "staged":
        return ScanPlan([ScanTarget("(staged diff)", git_for_scan(["diff", "--cached", "--text"], root))], [])
    if mode == "outgoing":
        outgoing = outgoing_range(root)
        if outgoing is None:
            return ScanPlan([], [])
        span, count, _ = outgoing
        label = f"(outgoing: {count} commit(s), {span})"
        return ScanPlan([ScanTarget(label, _added_side(git_for_scan([*SCAN_LOG, *span.split()], root)))], [])
    if mode == "history":
        return _history_targets(root, rev_range, commits)
    # Tracked *and* untracked-not-ignored: a plan file written a moment ago is exactly the thing
    # being scanned for, and it is not tracked yet. NUL-separated and unquoted, so a non-ASCII name
    # is a path rather than git's `"caf\303\251.md"` spelling of one, which could not be opened.
    listed = git_for_scan(["ls-files", "-z", "--cached", "--others", "--exclude-standard"], root, patch=False)
    targets: list[ScanTarget] = []
    unread: list[UnreadPath] = []
    for name in filter(None, listed.split("\x00")):
        path = root / name
        try:
            text = scannable_text(path)
            if text is not None:
                targets.append(ScanTarget(name, text))
        except IsADirectoryError:
            # A nested checkout — a linked worktree under `.claude/worktrees/`, a submodule — is
            # reported by `ls-files --others` as ONE directory entry with a trailing slash rather
            # than as its files. Measured 2026-09-04: reading it raises IsADirectoryError, which is
            # an OSError, which the binary skip below used to swallow whole, so a scan of a repo
            # with a worktree in it printed `0 hit(s)` for a second checkout it never opened.
            unread.append(UnreadPath(name, "a nested checkout, not scanned", nested=True))
        except OSError as exc:
            unread.append(UnreadPath(name, exc.strerror or "unreadable", nested=False))
    return ScanPlan(targets, unread)


# --------------------------------------------------------------------------------------------
# repo knowledge


@dataclass(frozen=True)
class RepoInfo:
    rel: str
    path: Path
    route: str
    about: str
    public: bool
    remote: Remote | None = None


def repo_summary(path: Path) -> str:
    """One line describing a repo, from its README's first real sentence — cheap and good enough.

    Deliberately not a grep of the repo: the point is to spend one small read per repo, not to
    search them. A repo whose README says nothing useful gets an [about] entry in the config.
    """
    for name in ("README.md", "readme.md", "AGENTS.md"):
        candidate = path / name
        if not candidate.is_file():
            continue
        for line in candidate.read_text(encoding="utf-8", errors="replace").splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith(("#", "---", "<!--", "[!", "|", "```")):
                return stripped[:160]
    return ""


def known_repos(cfg: Config, repos: list[str], remotes: dict[str, Remote | None]) -> list[RepoInfo]:
    """Every git repo under the projects root, with its route and a one-line description.

    `remotes` is passed in rather than read here so the route this reports is the one `where` would
    give: an `[orgs]` rule beats a `[roots]` one, and a listing that answered without the remote
    would disagree with the routing for exactly the repos the org layer exists to catch.
    """
    public = set(cfg.public_root_names())
    found: list[RepoInfo] = []
    for rel in repos:
        path = cfg.projects_root / rel
        remote = remotes.get(rel)
        rule = match_rule(cfg, rel, remote).rule
        found.append(
            RepoInfo(
                rel=rel,
                path=path,
                route=rule.write if rule else "unrouted",
                about=cfg.about.get(rel) or repo_summary(path),
                public=rel.split("/")[0] in public,
                remote=remote,
            )
        )
    return found


class OrgInfo(NamedTuple):
    """One remote owner on this machine, its repos, and whether anybody has decided about it."""

    org: str  # "<host>/<owner>", or "(no remote)" for local clones
    own: bool
    rule: str
    source: str
    writes_into_repos: bool
    repos: list[str]

    @property
    def decided(self) -> bool:
        """Whether the route came from a rule naming this repo or this organisation.

        A `[roots]` entry is not a decision *about the organisation* — it is a decision about a
        directory that this repo happens to sit in, which is the mistake the org layer exists to
        surface rather than to inherit.
        """
        return self.source.startswith(("orgs entry", "repos entry"))


NO_REMOTE = "(no remote)"


def known_orgs(cfg: Config, repos: list[str], remotes: dict[str, Remote | None]) -> list[OrgInfo]:
    """Every remote owner the machine's repos point at, grouped, with the route its repos get.

    Grouped by owner rather than listed per repo because the decision is per organisation: whether
    that org keeps plans in its repositories is one answer covering every clone of theirs, and
    asking it once per repo is how a walkthrough becomes unanswerable.
    """
    members: dict[str, list[str]] = {}
    for rel in repos:
        remote = remotes.get(rel)
        members.setdefault(remote.org if remote and remote.org else NO_REMOTE, []).append(rel)
    found: list[OrgInfo] = []
    for org, rels in sorted(members.items()):
        first = remotes.get(rels[0])
        rules = [match_rule(cfg, rel, remotes.get(rel)) for rel in rels]
        writes = [name for name, match in zip(rels, rules, strict=True) if match.rule and match.rule.write == "repo"]
        described = sorted({match.rule.describe() if match.rule else "(no rule — asks)" for match in rules})
        sources = sorted({match.source for match in rules})
        found.append(
            OrgInfo(
                org=org,
                own=cfg.owns(first),
                rule=" / ".join(described),
                source=" / ".join(sources),
                writes_into_repos=bool(writes),
                repos=sorted(rels),
            )
        )
    return found


def org_problems(cfg: Config, orgs: list[OrgInfo]) -> list[str]:
    """Organisations whose repos would get a `plans/` directory without anybody having said so.

    Reported rather than refused here, because `doctor` is the command that says what is wrong on a
    machine and `where` is the one that refuses per repo. Silent while `own_accounts` is unset — the
    single line saying so is worth more than one row per repo asserting foreignness it cannot know.
    """
    real = [org for org in orgs if org.org != NO_REMOTE]
    if not cfg.own_accounts:
        exposed = [org for org in real if org.writes_into_repos]
        if not exposed:
            return []
        return [
            f"own_accounts is unset, so none of the {len(exposed)} organisation(s) whose repos are "
            "routed `repo` has had its ownership checked — config set own_accounts "
            '["<your-account>"], then plans.py orgs'
        ]
    found = [
        f"{org.org} is not one of your accounts, {len(org.repos)} repo(s) here, and {org.source} "
        f"routes them `repo` — decide it: config set orgs.{org.org} store"
        for org in real
        if not org.own and org.writes_into_repos and not org.decided
    ]
    # A tier question rather than a routing one, and only a contractor device has tiers to confuse.
    # A foreign org's plans landing in the half that may have a remote is the leak the split exists
    # to prevent, and nothing else reports it: the routing is correct, the filing is not.
    for org in real:
        if org.own or not cfg.split_by_sensitivity:
            continue
        shareable = [rel for rel in org.repos if cfg.tier_of(rel) == SHAREABLE]
        if shareable:
            found.append(
                f"{org.org} is not one of your accounts but {len(shareable)} of its repo(s) sit "
                f"under a shareable root ({', '.join(sorted({rel.split('/')[0] for rel in shareable}))}), "
                "so their store plans go in the tier that may have a remote"
            )
    return found


# --------------------------------------------------------------------------------------------
# retired plans
#
# Retirement deletes the file, and git history is the archive. That is only a cheap trade if
# getting a retired plan back is one command rather than an archaeology session, which is what
# this section is: the deletion commits, a content search across them, and the `git show` that
# prints the file as it was the moment before it went.


# `git log --name-only` interleaves commit headers with the paths they touched, so the header's
# fields are joined by a separator no path can contain — which is also how the two line kinds are
# told apart. Not a leading record separator: Python counts \x1c-\x1f as whitespace, so `git()`'s
# own `.strip()` eats one off the front of the output and the first commit parses as a path.
UNIT = "\x1f"

# ERE metacharacters. A search phrase is escaped with these before it reaches git's pickaxe, which
# takes POSIX extended regex, not Python's.
ERE_SPECIAL = re.compile(r"([.^$*+?()\[\]{}|\\])")

HEADING_RE = re.compile(r"^#{1,6}\s")
BULLET_RE = re.compile(r"^([-*]|\d+[.)])\s")

# How much of a `## Migrated to` entry a listing row shows before eliding it.
TARGET_WIDTH = 110


@dataclass(frozen=True)
class Source:
    """One git history that can hold retired plans: a repo's own `plans/`, or the store's mirror."""

    where: str
    root: Path
    prefix: str  # directory inside that root where plans live, trailing slash included
    tier: str = ""  # which half of the store, for the rows; empty for a repo's own history

    @property
    def label(self) -> str:
        return self.tier or self.where


class RepoPlanCount(NamedTuple):
    """One repo and how many plans it holds, for `doctor`'s listing and its JSON payload."""

    repo: str
    plans: int


@dataclass(frozen=True)
class Retired:
    """A plan file as of the commit that deleted it."""

    repo: str
    where: str
    root: Path
    path: str
    sha: str
    date: str
    subject: str
    status: str = ""
    migrated: tuple[str, ...] = ()
    live: str = ""  # set when a file of this name exists now: moved, not retired

    @property
    def name(self) -> str:
        return self.path.rsplit("/", 1)[-1]

    @property
    def restore(self) -> str:
        # `^` is the commit before the deletion, which is the last one that still had the file.
        return f"git -C {self.root} show {self.sha[:12]}^:{self.path}"


def is_git_repo(path: Path) -> bool:
    return path.is_dir() and git(["rev-parse", "--git-dir"], path) is not None


def archive_sources(ws: Workspace, routing: Routing | None) -> list[Source]:
    """Which histories to search: this repo's route, or every repo on the machine plus both stores.

    Both stores, never just one: the split is where a plan lives, not what a session may look for,
    and an `archive --all` that searched one tier would report a plan as unrecoverable while its
    deletion commit sat in the other repository.
    """
    cfg = ws.config
    # The tier is carried only where there are two of them: it labels a row so a reader can tell
    # which history a retired plan came out of, and on a one-store machine "store" is that answer.
    tier_of_store = (lambda store: store.tier) if cfg.split_by_sensitivity else (lambda _: "")
    if routing is None:
        found = [Source("repo", cfg.projects_root / rel, "plans/") for rel in ws.repos]
        return [*found, *(Source("store", store.path, "", tier_of_store(store)) for store in cfg.stores())]
    found = []
    for read in routing.read_dirs():
        if read.where == "repo" and routing.repo_root is not None:
            found.append(Source("repo", routing.repo_root, "plans/"))
        elif read.where == "store" and routing.store is not None and routing.folder is not None:
            found.append(Source("store", routing.store.path, f"{routing.folder}/", tier_of_store(routing.store)))
    return found


def source_label(cfg: Config, source: Source, path: str) -> str:
    """Which repo a retired plan belonged to, whichever history it turned up in."""
    if source.where == "store":
        return path.rsplit("/", 1)[0] if "/" in path else UNSCOPED_DIR
    try:
        return source.root.resolve().relative_to(cfg.projects_root.resolve()).as_posix()
    except (ValueError, OSError):
        return source.root.name


def is_plan_path(path: str) -> bool:
    """Whether a path in a plans directory is a plan, or a file attached to one.

    An attachment lives in a directory named for its plan's stem, or under the store's attachments
    area, and deleting one must not read as a retirement — `archive` would offer it back as a plan
    that never existed. Written as two exclusions rather than as "the filename must be
    date-prefixed", so a plan named before this convention is still found.
    """
    segments = path.split("/")
    if ATTACHMENTS_DIR in segments[:-1]:
        return False
    if len(segments) > 1 and PLAN_NAME_RE.fullmatch(f"{segments[-2]}.md"):
        return False
    return path.endswith(".md") and segments[-1] != "README.md"


def deleted_plans(cfg: Config, source: Source) -> list[Retired]:
    """Every plan file deleted from one history, newest deletion first, one entry per path.

    A path deleted, restored and deleted again keeps only the latest deletion — that is the commit
    whose parent holds the file's final state, and the earlier one is reachable from `--file`.
    """
    pathspec = source.prefix or "."
    out = git(
        ["log", "--diff-filter=D", "--name-only", f"--format=%H{UNIT}%as{UNIT}%s", "--", pathspec],
        source.root,
    )
    found: list[Retired] = []
    seen: set[str] = set()
    sha = date = subject = ""
    for line in (out or "").splitlines():
        if UNIT in line:
            sha, _, rest = line.partition(UNIT)
            date, _, subject = rest.partition(UNIT)
            continue
        path = line.strip()
        if not path or not sha or not is_plan_path(path) or path in seen:
            continue
        seen.add(path)
        found.append(
            Retired(
                repo=source_label(cfg, source, path),
                where=source.label,
                root=source.root,
                path=path,
                sha=sha,
                date=date,
                subject=subject,
            )
        )
    return found


def pickaxe_paths(source: Source, phrase: str) -> set[str]:
    """Paths whose content ever gained or lost `phrase`, as git's pickaxe reports them.

    The words are joined by a whitespace class rather than searched literally: plan prose is
    reflowed by the repo's formatter, so any phrase long enough to be worth searching for has
    probably been split across a line break somewhere in its history.
    """
    pattern = "[[:space:]]+".join(ERE_SPECIAL.sub(r"\\\1", word) for word in phrase.split())
    if not pattern:
        return set()
    out = git(
        ["log", "--pickaxe-regex", f"-S{pattern}", "--name-only", "--format=", "--", source.prefix or "."],
        source.root,
    )
    return {line.strip() for line in (out or "").splitlines() if line.strip()}


def migrated_targets(text: str) -> tuple[str, ...]:
    """The `## Migrated to` entries — where a retired plan's content actually went.

    Continuation lines are folded back into the entry above them: every plan in a repo with a
    formatter has its bullets wrapped, and a listing that prints each wrapped line as its own
    destination reads as though the content went to twice as many places as it did.
    """
    lines = text.splitlines()
    start = next((index for index, line in enumerate(lines) if MIGRATED_RE.match(line)), None)
    if start is None:
        return ()
    found: list[str] = []
    current = ""
    for line in lines[start + 1 :]:
        if HEADING_RE.match(line):
            break
        stripped = line.strip()
        if stripped and not BULLET_RE.match(stripped):
            current = f"{current} {stripped}".strip()
            continue
        if current:
            found.append(current)
        current = BULLET_RE.sub("", stripped, count=1) if stripped else ""
    if current:
        found.append(current)
    return tuple(found)


def fill_details(entry: Retired) -> Retired:
    """The plan's final state: its status, and what it says it was migrated to. One blob read."""
    text = git(["show", f"{entry.sha}^:{entry.path}"], entry.root)
    if text is None:
        return entry
    return replace(entry, status=parse_frontmatter(text).get("status", ""), migrated=migrated_targets(text))


def plan_pathspec(source: Source, name: str) -> str:
    """Where one plan file sits in a history. The store searched whole has no prefix to anchor on,
    so the name is matched at any depth — git's own `*` spans `/` in a pathspec."""
    return f"{source.prefix}{name}" if source.prefix else f"*/{name}"


class HistoryEntry(NamedTuple):
    """One commit that touched a plan file."""

    sha: str
    date: str
    subject: str


def plan_history(source: Source, name: str) -> list[HistoryEntry]:
    """Every commit that touched one plan path, newest first."""
    out = git(["log", f"--format=%H{UNIT}%as{UNIT}%s", "--", plan_pathspec(source, name)], source.root)
    found: list[HistoryEntry] = []
    for line in (out or "").splitlines():
        sha, _, rest = line.partition(UNIT)
        date, _, subject = rest.partition(UNIT)
        found.append(HistoryEntry(sha, date, subject))
    return found


def retired_plans(cfg: Config, sources: list[Source], search: str | None) -> list[Retired]:
    found: list[Retired] = []
    for source in sources:
        entries = deleted_plans(cfg, source)
        if search and entries:
            matched = pickaxe_paths(source, search)
            entries = [entry for entry in entries if entry.path in matched]
        found.extend(entries)
    found.sort(key=lambda entry: (entry.date, entry.name), reverse=True)
    return found


def live_plans(ws: Workspace, routing: Routing | None) -> dict[str, Path]:
    """Plan files that exist right now, by filename — the same scope the archive is searched at."""
    if routing is None:
        return {entry.plan.path.name: entry.plan.path for entry in ws.family_plans}
    return {plan.path.name: plan.path for plan in plan_files(routing)}


def mark_live(ws: Workspace, routing: Routing | None, entries: list[Retired]) -> list[Retired]:
    """Flag entries whose filename exists now — a plan moved between repo and store, not retired."""
    live = live_plans(ws, routing)
    return [
        entry if (current := live.get(entry.name)) is None else replace(entry, live=str(current)) for entry in entries
    ]


# --------------------------------------------------------------------------------------------
# commands


class Workspace:
    """Everything one invocation needs, resolved once and handed to every command.

    Before this existed, each command opened with the same prologue — read the config from disk,
    resolve this repo's routing, assert it is routable — and then passed both down through three or
    four call layers as parameters. Nothing was wrong with any single site; what it cost was that a
    signature could not say whether a function wanted the config for a path, a rule, a tier or a
    root, and that a command needing two derived answers walked the projects tree twice to get them.

    Per invocation, deliberately, and never a module-level instance: this is not process-wide state,
    and the test suite constructs one per fake home. A module singleton would be exactly the shared
    global the suite avoids today by passing `--path`.

    Everything is a `cached_property`, so constructing one costs nothing — a command that never asks
    for the config never reads it, which is what keeps `install` working on a machine that has none.
    """

    def __init__(self, path: Path) -> None:
        self.path: Path = path

    @cached_property
    def config(self) -> Config:
        return load_config()

    @cached_property
    def routing(self) -> Routing:
        """Where this repo's plans are read from and written to. Resolved once, verdict included."""
        return resolve(self.path, self.config)

    @cached_property
    def projects(self) -> ProjectsWalk:
        """One walk of the projects tree per invocation, however many answers derive from it.

        Measured 2026-09-01, before this existed: `doctor` walked it **five** times in one run — the
        family listing, the enrolled-roots loop, the layout problems, the undecided-roots list and
        the ignored-directories count — and `archive --all` twice. Nothing was wrong with any single
        call; they simply could not know about each other.

        A failed walk is not cached, which is what `doctor` depends on: the one fatal layout error
        is raised on each access, so the caller that catches it still catches it.
        """
        return walk_projects(self.config)

    @cached_property
    def repos(self) -> list[str]:
        """Every repo under the projects root, by path relative to it."""
        return self.projects.repos

    @cached_property
    def family_plans(self) -> list[ScopedPlan]:
        """Every plan on the machine, paired with the repo it belongs to."""
        return family_plans(self.config, self.repos)

    @cached_property
    def private_terms(self) -> list[str]:
        """Every name that must not reach a repo you publish, derived from this machine's layout."""
        return private_terms(self.config, self.repos)

    @cached_property
    def remotes(self) -> dict[str, Remote | None]:
        """Each repo's remote owner, one git call each, resolved once for the whole invocation.

        The expensive property here, and the reason it is one: `doctor`, `orgs` and `repos` all want
        it, and every routing answer they print depends on it, so re-reading per caller would be
        both slow and a way for two of them to disagree.
        """
        return {rel: remote_of(self.config.projects_root / rel) for rel in self.repos}

    @cached_property
    def known_repos(self) -> list[RepoInfo]:
        """Every repo under the projects root, with its route and a one-line description."""
        return known_repos(self.config, self.repos, self.remotes)

    @cached_property
    def known_orgs(self) -> list[OrgInfo]:
        """Every remote owner on this machine, with the route its repos get and who decided it."""
        return known_orgs(self.config, self.repos, self.remotes)

    def require_routable(self) -> Routing:
        """The routing, or the needs-decision exit — the three-line prologue eight commands opened
        with. A method rather than a property because it can refuse, and a property that raises is a
        surprise at the point of reading an attribute."""
        return require_ok(self.routing)

    def require_config(self) -> Config:
        """The config, or the needs-decision exit — for a writer that never consults a verdict.

        `new --for` and `new --unscoped` do not, where plain `new` refuses through its routing.
        Without this `--for` succeeded on an unconfigured machine and filed into the sensitive tier,
        since no `shareable_roots` makes every root sensitive: a personal repo's plan landed in the
        store with no remote (2026-09-27, during a rename that had moved the config ahead of the
        code reading it). The tier default is right for an unrouted root on a configured machine;
        a missing config means a broken install instead.
        """
        if not self.config.exists:
            raise NeedsDecision(no_config(self.config))
        return self.config


def _print_where_remote(cfg: Config, remote: Remote | None) -> None:
    """Who this repo belongs to — and, just as important, whether that was checked at all.

    Three states rather than two, because "no own_accounts is configured" and "this is not yours"
    read identically on a line that only prints the owner, and they take opposite actions.
    """
    if remote is None:
        print("remote:  (none) — nothing says who this repo belongs to, so ownership is unchecked")
        return
    if not cfg.own_accounts:
        print(f"remote:  {remote.org or remote.url}  (own_accounts unset: ownership unchecked)")
        return
    print(f"remote:  {remote.org or remote.url}  ({'yours' if cfg.owns(remote) else 'NOT one of your accounts'})")


def _print_where_link(routing: Routing) -> None:
    """Which repository this clone is, and whether its store folder is recorded or only the default.

    Said on every `where` because it is the answer to "why did my plan go there?" once a folder can
    differ from the clone path — and "not linked yet" is worth seeing too: the first store write
    records it, and a reader who knows that is not surprised by the commit it makes.
    """
    if routing.identity is None and routing.folder is None:
        return
    print(f"identity: {routing.identity or '(undecided — see reason)'}")
    if routing.folder is not None and routing.store is not None:
        how = "linked" if routing.linked else "clone path; linked on the first store write"
        print(f"folder:  {routing.folder}  ({how}, {routing.tier_label} store)")
    if routing.note:
        print(f"note:    {routing.note}")
    if routing.refusal:
        # Store writes only: reading still works, so the verdict above can say ok while this says
        # a write would stop — and for a repo routed to its own `plans/`, before a `--to store`.
        print("store writes are stopped until this is decided:")
        print(routing.refusal)


def _where_payload(cfg: Config, routing: Routing) -> dict[str, object]:
    """`where --json`: everything the text form says, as fields an agent can act on."""
    rule = routing.rule
    return {
        "verdict": routing.verdict,
        "reason": routing.reason,
        "repo_root": str(routing.repo_root) if routing.repo_root else None,
        "worktree_of": str(main) if routing.repo_root and (main := linked_worktree_of(routing.repo_root)) else None,
        "rel": routing.rel,
        "remote": None
        if routing.remote is None
        else {
            "url": routing.remote.url,
            "host": routing.remote.host,
            "owner": routing.remote.owner,
            "org": routing.remote.org,
            "own_account": cfg.owns(routing.remote),
            "checked": bool(cfg.own_accounts),
        },
        "rule": None if rule is None else {"read": list(rule.read), "write": rule.write},
        "source": routing.source,
        "write_dir": None
        if rule is None or routing.verdict != "ok" or routing.writes_refused
        else str(routing.write_dir),
        "read_dirs": {where: str(path) for where, path in routing.read_dirs()},
        "tier": routing.store.tier if routing.store else cfg.tier_of(routing.rel),
        "store": str((routing.store or cfg.store_for(routing.rel)).path),
        "folder": routing.folder,
        "identity": routing.identity,
        "linked": routing.linked,
        "note": routing.note or None,
        "store_write_refused": routing.refusal or None,
        "config": str(cfg.path),
    }


def cmd_where(args: argparse.Namespace, ws: Workspace) -> int:
    cfg = ws.config
    routing = ws.routing
    if args.json:
        print(json.dumps(_where_payload(cfg, routing), indent=2))
        return 0 if routing.verdict == "ok" and not routing.writes_refused else NEEDS_DECISION

    print(f"verdict: {routing.verdict}")
    if routing.verdict != "ok":
        print(f"reason:  {routing.reason}")
        print(route_choices())
    print(f"repo:    {routing.repo_root or '(none)'}")
    worktree_main = linked_worktree_of(routing.repo_root) if routing.repo_root else None
    if worktree_main:
        # Said here and in `doctor`, and nowhere else. The routing commands just do the right thing
        # rather than printing a line on every call from a perfectly healthy worktree — but `rel`
        # below names a directory this session is not standing in, and unexplained that reads as a
        # bug rather than as the deliberate sharing it is.
        print(f"worktree: this checkout is a linked worktree of {worktree_main}")
        print("          store plans are shared with it; a `repo` plan stays here, on this branch")
    print(f"rel:     {routing.rel or '(not under projects_root)'}")
    _print_where_remote(cfg, routing.remote)
    _print_where_link(routing)
    if routing.rule:
        print(f"rule:    {routing.rule.describe()}  ({routing.source})")
    if routing.rel and routing.rel in cfg.roots and routing.source != f'roots entry "{routing.rel}"':
        # The moment the inert entry actually bites, said where the confusion happens rather than
        # only in `doctor`: the rule line above says `(default)` while the config names this repo.
        print(f'note:    [roots] "{routing.rel}" names this repo, not a directory of repos, so it')
        print(f"         matched nothing. Use: config set repos.{routing.rel} <repo|store>")
    if routing.verdict == "ok" and routing.rule:
        print(f"write:   {'(stopped — see above)' if routing.writes_refused else routing.write_dir}")
        for where, path in routing.read_dirs():
            print(f"read:    {where:<6} {path}")
    print(f"config:  {cfg.path}{'' if cfg.exists else ' (does not exist)'}")
    if cfg.split_by_sensitivity:
        tier = routing.store.tier if routing.store else cfg.tier_of(routing.rel)
        print("device:  contractor — the store splits by sensitivity")
        declared = routing.rel is not None and cfg.declared_tier(routing.rel) is not None
        how = f" (declared in [tiers] of {cfg.path.name})" if declared else ""
        print(f"tier:    {tier} — this repo's store-held plans live in the {tier} half{how}")
        for store in cfg.stores():
            print(f"store:   {store.tier:<10} {store.path} (from {store.source})")
    else:
        # Two devices keep one store, for opposite reasons; naming the wrong one tells a personal
        # machine it is bound by sanctioned_remotes, which it is not.
        why = "one organisation" if cfg.device == WORK else "only your own work"
        print(f"device:  {cfg.device} — {why}, so one store and no tier to choose")
        print(f"store:   {cfg.store.path} (from {cfg.store.source})")
    return 0 if routing.verdict == "ok" and not routing.writes_refused else NEEDS_DECISION


def transcript_root() -> Path:
    base = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(base).expanduser() if base else Path.home() / ".claude") / "projects"


def encode_project_dir(path: Path) -> str:
    """How Claude Code names a project's transcript directory: every non-alphanumeric becomes `-`.

    Verified against this machine's own directories 2026-08-29 — `/home/u/projects/github.com-x/y`
    becomes `-home-u-projects-github-com-x-y`, so dots collapse to dashes like separators do.
    """
    return re.sub(r"[^A-Za-z0-9]", "-", str(path))


def _candidate_repos(cfg: Config) -> Iterator[Path]:
    """cwd's repo first — the overwhelmingly common answer — then every repo under the root.

    A generator so the projects-root walk only happens when cwd is *not* the session's repo, which
    is exactly the drifted case and the only one worth paying for.
    """
    here = repo_root_of(Path.cwd())
    if here is not None:
        yield here
    for rel in repo_paths(cfg):
        yield cfg.projects_root / rel


def claude_session_repo(cfg: Config) -> Path | None:
    """The session's repo per Claude Code's own transcript layout, or None under anything else.

    Claude Code writes each session's transcript to `<config>/projects/<encoded project path>/`, so
    the directory holding this session's file names the repo the session belongs to — decided when
    the session began and unaffected by any later `cd`.

    The encoding is lossy (several characters all become `-`), so candidates are encoded and
    compared rather than the directory name being decoded, which would be ambiguous.

    On Windows the comparison ignores case. Confirmed 2026-11-25: Claude Code named the directory
    `c--Users-...` with a lowercase drive letter while the repo resolved to `C:\\Users\\...`, so an
    exact match never succeeded and doctor always reported no session anchor.
    """
    transcript = claude_transcript()
    if transcript is None:
        return None
    fold = str.casefold if WINDOWS else str
    encoded = fold(transcript.parent.name)
    return next((repo for repo in _candidate_repos(cfg) if fold(encode_project_dir(repo)) == encoded), None)


def claude_transcript() -> Path | None:
    """This session's transcript, when Claude Code exported an id naming exactly one that exists.

    Also what `new --for` writes as `source_session`, which it used to leave for the filer to type.
    Confirmed 2026-09-27: a background-job session typed its **job** id there, read off the task
    output paths it had open, on two plans — a value naming no transcript, and nothing in the file
    could show it was wrong. The variable held the right stem all along.
    """
    session_id = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", session_id):
        return None
    try:
        matches = list(transcript_root().glob(f"*/{session_id}.jsonl"))
    except OSError:
        return None
    return matches[0] if len(matches) == 1 else None


class SessionAnchor(NamedTuple):
    """Where this session lives, and which of the three signals said so."""

    repo: Path | None
    source: str


def session_anchor(cfg: Config) -> SessionAnchor:
    """The repo this session belongs to, and which signal said so.

    Three tiers, most trustworthy first, because the guard that uses this is only as good as its
    weakest input and a caller deserves to know which one it got:

    1. `$PLAN_CONVEYOR_SESSION_REPO` — the vendor-neutral escape hatch. Any harness can export it at
       session start, and it is the only tier available to one that is not Claude Code.
    2. Claude Code's session transcript, which is exact and needs no setup.
    3. cwd — the weak tier. It is what the guard used before an anchor existed, and it cannot detect
       a drifted directory, since the thing being checked and the thing checking it both moved.

    Never `--path`: that names what a command is *about*, not where the session lives.
    """
    var, override = setting("SESSION_REPO")
    if override:
        root = repo_root_of(Path(override).expanduser())
        if root is None:
            raise PlanError(f"${var} is {override!r}, which is not inside a git repository")
        return SessionAnchor(root, f"${var}")
    found = claude_session_repo(cfg)
    if found is not None:
        return SessionAnchor(found, "this session's transcript")
    return SessionAnchor(repo_root_of(Path.cwd()), "cwd (no session anchor — see doctor)")


def session_repo(cfg: Config) -> Path | None:
    return session_anchor(cfg).repo


def session_is_anchored(cfg: Config) -> bool:
    """Whether the answer came from a real anchor rather than the drift-prone fallback."""
    return not session_anchor(cfg).source.startswith("cwd")


def is_foreign(target: Path | None, cfg: Config) -> bool:
    here = session_repo(cfg)
    return target is not None and here is not None and here.resolve() != target.resolve()


def warn_cross_repo(target: Path, cfg: Config, action: str) -> None:
    """Say so when a command is about to touch a working tree that is not the session's.

    Not a refusal: these act on files that already exist, and there are legitimate reasons. But
    parallel sessions on one machine share a working tree, so a file appearing in someone else's is
    worth a line every single time rather than a surprise later.
    """
    if is_foreign(target, cfg):
        print(f"WARNING: {action} touches {target}, which is not the repo this session is in.")
        print("         Parallel sessions share a working tree. Prefer doing this from a session")
        print("         inside that repo; if you continue, tell the user what landed where.")


def resolve_repo_argument(value: str, cfg: Config) -> Path:
    """A repo named either by path or by its path relative to `projects_root`.

    Both spellings appear in practice — an agent that just ran `list --scope family` has the
    relative form in hand, and one that resolved a directory has the absolute.
    """
    direct = Path(value).expanduser()
    if direct.is_dir():
        return direct
    candidate = cfg.projects_root / value
    if candidate.is_dir():
        return candidate
    # A bare name (`tools`) or the tail of a path (`acme/tools`): what an agent has in hand after
    # reading a README or a remote. Measured 2026-12-09: 6 of 37 failed plans.py calls on this
    # machine were `--for` with such a name, each followed by a hunt for the full path.
    tail = value.strip("/").replace("\\", "/")
    matches = sorted(rel for rel in repo_paths(cfg) if rel == tail or rel.endswith(f"/{tail}"))
    if len(matches) == 1:
        return cfg.projects_root / matches[0]
    if matches:
        listed = "\n".join(f"  new <topic> --for {rel}" for rel in matches)
        raise PlanError(f"{value!r} names {len(matches)} repos under {cfg.projects_root}; say which:\n{listed}")
    names = {rel.rsplit("/", 1)[-1]: rel for rel in repo_paths(cfg)}
    close = [names[n] for n in difflib.get_close_matches(tail.rsplit("/", 1)[-1], list(names), n=3)]
    hint = f"\n  did you mean: {', '.join(close)}" if close else ""
    raise PlanError(f"no repo at {value!r}: tried {direct}, {candidate} and every repo named so under the root{hint}")


def _refuse_a_foreign_tree(topic: str, cfg: Config, routing: Routing) -> None:
    """Refused rather than warned: `--for` is the correct way to record something against another
    repo, so writing a new file into its tree has no remaining legitimate use."""
    anchored = session_is_anchored(cfg)
    source = "this session started in" if anchored else "cwd says this session is in"
    drifted = "\n  If that IS the repo you are in:    cwd has drifted; cd back and re-run without --path."
    hint = "" if anchored else drifted
    raise PlanError(
        f"{source} {session_repo(cfg)}, but this would create a plan in {routing.repo_root} "
        f"— a tree a parallel session may be holding.\n"
        f"  If the plan belongs to that repo:  new {topic} --for {routing.rel or routing.repo_root}"
        f"{hint}"
    )


def _new_unscoped(args: argparse.Namespace, ws: Workspace, cfg: Config) -> int:
    if args.to or args.for_repo:
        raise PlanError("--unscoped belongs to no repo, so it cannot be combined with --to or --for")
    code = write_plan(cfg.unscoped, args.topic, args.status, "unscoped", None, cfg, body=args.body)
    inside = ws.routing
    if inside.rule is not None and inside.repo_root is not None:
        # A plan created unscoped from inside a routed repo is very likely that repo's, and the
        # unscoped area is where `absorb` never looks. Confirmed 2026-09-13: filed there to keep a
        # busy tree clean, it sat unoffered for three hours until a harvest moved it.
        print(f"note:    you are in {inside.rel or inside.repo_root} — if this is that repo's plan,")
        print(f"         `new {args.topic} --to store` keeps it out of the tree and absorb offers it there")
    return code


def cmd_new(args: argparse.Namespace, ws: Workspace) -> int:
    if not TOPIC_RE.match(args.topic):
        raise PlanError(f"topic {args.topic!r} must be kebab-case: lowercase letters, digits and single hyphens")
    cfg = ws.require_config()
    _refuse_supersedes_elsewhere(args)
    args.status = normalized_status(args.status)
    if args.body is not None:
        args.body = finished_body(args.body, args.topic, args.status)
    if args.unscoped:
        return _new_unscoped(args, ws, cfg)
    if args.for_repo:
        return file_for_repo(args, ws)
    routing = ws.routing
    if routing.rule and routing.rule.write == "repo" and is_foreign(routing.repo_root, cfg):
        _refuse_a_foreign_tree(args.topic, cfg, routing)
    if args.to is None:
        ws.require_routable()
        target = routing.write_dir
        where = routing.rule.write if routing.rule else ""
    else:
        _refuse_an_undecided_repo_route(args.to, routing)
        chosen = routing.dir_for(args.to)
        if chosen is None:
            raise PlanError(f"cannot write to {args.to!r} for this repo: {routing.reason or 'no such directory'}")
        target, where = chosen, args.to

    identity = None
    if where == "store":
        routing.require_store_write()
        # The repository's identity, not the clone path: it is the link table's key, it survives the
        # clone being moved or renamed, and every clone of the repository records the same string.
        identity = routing.identity or routing.rel
    belongs = routing.rel or (str(routing.repo_root) if routing.repo_root else None)
    tier_store = routing.store.path if where == "store" and routing.store else None
    # Found before anything is written, so a mistyped name refuses with nothing half-done.
    old = locate(cfg, routing, args.supersedes) if args.supersedes else None
    code = write_plan(
        target, args.topic, args.status, where, identity, cfg, belongs_to=belongs, store=tier_store, body=args.body
    )
    if where == "store" and (linked := record_link(routing)):
        print(linked)
    _after_new(args.topic, target, routing, old)
    return code


def finished_body(text: str, topic: str, status: str) -> str:
    """What `new --body` puts below the frontmatter, refused before anything is written.

    Without it a plan took `new`, a Read of the skeleton and a Write over it: 355 such calls after 246
    uses, which is one reason plans were made by hand, with a status of their own (2026-12-25).
    """
    text = text.replace("\r\n", "\n").strip("\n")
    if not text.strip():
        raise PlanError("--body is empty; leave it out to get the skeleton")
    if text.startswith("---\n"):
        raise PlanError("--body is the text below the frontmatter, which `new` writes: drop the `---` block")
    gates = next((tags for prefix, tags in STATUS_GATES.items() if status.startswith(prefix)), ())
    if blocking := [line.strip() for _, name, line in tag_lines(text) if name in gates]:
        raise PlanError(f"open tags block status {status!r}, so nothing was written:\n" + "\n".join(blocking))
    return text if text.startswith("# ") else f"{plan_heading(topic)}\n\n{text}"


def plan_heading(topic: str) -> str:
    return f"# {topic.replace('-', ' ').capitalize()}"


def _refuse_an_undecided_repo_route(to: str, routing: Routing) -> None:
    """`--to repo` only where this repo's own route already keeps plans in its tree.

    `--to` exists to keep a plan *out* of a busy tree (`--to store`). Before 2026-12-10 it also let
    `--to repo` write a `plans/` directory into a repository no rule routes: the behaviour tier
    caught claude-haiku-5-5 doing exactly that, twice in two runs, straight after the plain `new`
    stopped with exit 3 to ask the user. Whether a repo keeps plans in its tree is that question.
    """
    if to == "repo" and not (routing.rule and "repo" in routing.rule.read):
        raise NeedsDecision(
            f"{routing.rel or routing.repo_root} has no route that keeps plans in its own tree, so --to repo "
            "would make that decision for the user. Ask them where this repo's plans go, record it with "
            "plans.py config set, then run new again."
        )


def _after_new(topic: str, target: Path, routing: Routing, old: PlanFile | None) -> None:
    """What a new plan settles about the ones already there: what it replaces, and what it resembles."""
    written = target / f"{today()}-{topic}.md"
    if old is not None:
        supersede(old.path, written)
    similar = near_duplicates(topic, plan_files(routing), exclude=written.name)
    for plan in similar:
        print(f"similar:  {plan.path.name} ({plan.status}) — {plan.title or '(no title)'}")
    if similar:
        print("          if this is the same work, delete the new file and update that plan in place")


# Words that say nothing about what a plan is for, dropped before comparing topics.
PLAN_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}-")
DUPLICATE_STOPWORDS = frozenset({
    "the", "and", "for", "with", "from", "into", "onto", "plan", "plans", "add", "fix", "make",
    "use", "when", "what", "how", "why", "new", "old", "one", "two", "not",
})  # fmt: skip


def _topic_words(text: str) -> set[str]:
    return {w for w in re.split(r"[^a-z0-9]+", text.lower()) if len(w) >= 3 and w not in DUPLICATE_STOPWORDS}


def near_duplicates(topic: str, plans: list[PlanFile], *, exclude: str = "") -> list[PlanFile]:
    """Open plans whose topic and title share most of a new topic's words.

    A warning, never a refusal: two plans on one subject is the failure the convention says to avoid
    ("promote in place, never split one topic into two"), but only the author knows whether this is
    that or a genuinely separate piece of work. Stdlib word overlap, as beads' `find-duplicates`
    does: at least two shared words, and at least 60% of the new topic's.
    """
    wanted = _topic_words(topic)
    if len(wanted) < 2:
        return []
    found = []
    for plan in plans:
        if plan.path.name == exclude or plan.status.startswith(TERMINAL_STATUSES):
            continue
        theirs = _topic_words(PLAN_DATE_RE.sub("", plan.path.stem) + " " + (plan.title or ""))
        shared = wanted & theirs
        if len(shared) >= 2 and len(shared) / len(wanted) >= 0.6:
            found.append(plan)
    return found


def _refuse_supersedes_elsewhere(args: argparse.Namespace) -> None:
    if args.supersedes and (args.unscoped or args.for_repo):
        raise PlanError("--supersedes replaces a plan of this repo; it cannot be combined with --unscoped or --for")


def supersede(old: Path, new: Path) -> None:
    """Both directions of a replacement, written by the tool: the new plan says what it replaces,
    and the old one's status and a closing section say what replaced it. By hand, one of the three
    edits gets forgotten, and a `superseded by` status naming nothing is a dead end (adr-tools
    writes both links for the same reason)."""
    text = new.read_text(encoding="utf-8")
    # A `--body` may have no Context section; every plan has its title.
    place = r"^## Context\n\n" if re.search(r"^## Context\n\n", text, re.MULTILINE) else r"^# .*\n\n"
    said = re.sub(place, lambda at: f"{at[0]}Supersedes `{old.name}`.\n\n", text, count=1, flags=re.MULTILINE)
    new.write_text(said, encoding="utf-8", newline="\n")
    status = f"superseded by {new.name}"
    old_text = rewrite_frontmatter(plan_text(old), {"status": status, "updated": today()}, lead=("status", "updated"))
    old_text = old_text.rstrip("\n") + f"\n\n## Superseded by\n\n`{new.name}`, {today()}.\n"
    old.write_text(old_text, encoding="utf-8", newline="\n")
    print(f"supersedes: {old}")
    print(f"            status -> {status}; commit both: plans.py commit {new.name} {old.name} --body '<why>'")


def file_for_repo(args: argparse.Namespace, ws: Workspace) -> int:
    """File a plan against a repo this session is not working in, without touching its tree.

    Always the store mirror, never the repo's own `plans/`, whatever that repo's route says. That is
    the whole point: writing into another repo's working tree is the foreign commit this exists to
    stop, on a machine where parallel sessions share one tree. The owning repo picks it up later,
    from inside itself, committing only to itself.
    """
    if args.to:
        raise PlanError("--for already decides where the file goes (the target's store mirror); drop --to")
    cfg = ws.config
    target_root = resolve_repo_argument(args.for_repo, cfg)
    routing = resolve(target_root, cfg)
    if routing.repo_root is None:
        raise PlanError(f"{target_root} is not inside a git repository")

    here = ws.routing.repo_root
    if here is not None and here.resolve() == routing.repo_root.resolve():
        # Both routes named, because `--for` is reached for two reasons and plain `new` answers only
        # one. A session told to stay out of a busy tree tried `--for` for exactly that, was sent to
        # plain `new` — which writes into that tree — and filed the plan unscoped instead, where
        # `absorb` never looked, for three hours (2026-09-13).
        raise PlanError(
            f"--for names the repo this session is already in; use plain `new {args.topic}`, or "
            f"`new {args.topic} --to store` to keep it out of a working tree another session is holding"
        )
    routing.require_store_write()
    store_dir = routing.store_dir
    store = routing.store
    if store_dir is None or store is None:
        raise PlanError(
            f"{routing.repo_root} is not under projects_root ({cfg.projects_root}), so it has no store "
            "mirror to file into; move the clone under it or plan in that repo directly"
        )

    source = ws.routing
    code = write_plan(
        store_dir,
        args.topic,
        args.status,
        "store",
        routing.identity or routing.rel,
        cfg,
        store=store.path,
        source_repo=source.rel or (named_from_home(source.repo_root) if source.repo_root else None),
        body=args.body,
    )
    print(f"filed for: {routing.rel or routing.repo_root}")
    if linked := record_link(routing):
        print(linked)
    if cfg.split_by_sensitivity:
        print(f"tier:      {store.tier}")
    if routing.rule and routing.rule.write == "repo":
        print("note:      that repo keeps its own plans, so this is in transit — a session working")
        print("           there absorbs it with: plans.py move <file> --to repo")
    # The trailing pathspec is not decoration. The store is one working tree with one index, shared
    # by every session on this machine, and the commit-immediately rule puts several of them inside
    # that window at once. Without it, whatever a parallel session has staged rides along under this
    # commit's message. Measured twice in one session, 2026-08-29.
    first = "" if args.body else "write the plan, then "
    print(f"commit:    {first}commit it straight away —")
    print("           plans.py commit <the path above> -m '<repo>: <what it is>'")
    print("           which commits that file alone, through a private index, so a parallel")
    print("           session's staged work can neither ride along nor be disturbed.")
    return code


def named_from_home(folder: Path) -> str:
    """A folder outside the projects root as a plan may carry it: from `~`, else by its name alone.

    Its full path holds the account's name, which the store's push scan refuses, and one refused commit
    keeps every session's plans off the remote: for an hour on 2026-12-27, filing from the store itself.
    """
    try:
        return f"~/{folder.resolve().relative_to(Path.home().resolve()).as_posix()}"
    except ValueError:
        return folder.name


def write_plan(
    target: Path,
    topic: str,
    status: str,
    where: str,
    repo: str | None,
    cfg: Config,
    *,
    belongs_to: str | None = None,
    store: Path | None = None,
    source_repo: str | None = None,
    body: str | None = None,
) -> int:
    path = target / f"{today()}-{topic}.md"
    if path.exists():
        raise PlanError(f"{path} already exists — update it in place rather than opening a second file")

    lines = ["---", f"status: {yaml_scalar(status)}", f"updated: {today()}"]
    if repo:
        lines.append(f"repo: {repo}")
    # Inbound provenance, the mirror of `depends_on`. Emitted only when filing across repos, because
    # that is the case where the evidence lives in a session the reading repo cannot see. The fields
    # are written as blanks rather than left out: a template that asks is the only thing measured to
    # work here. Twice now a session filed a cross-repo plan that paraphrased the incident instead of
    # citing it — once 2026-08-23 by an agent that had every reason to do better, once 2026-09-01 by
    # the session that was reading the plan describing that failure. Judgement is not the lever.
    # `source_plan` is the fourth and answers a different question from the other three. They point
    # at the *evidence*; it points at whoever still owns the **decision**. A filed plan is a snapshot,
    # and the filing repo can change its mind after it is absorbed — confirmed 2026-09-04, where a
    # repo filed a placement decision, the user overturned it there the same day, and the absorbing
    # session implemented the superseded version faithfully, wrote it into a shipped docstring and a
    # contributing page, retired the plan and pushed. Nobody made a mistake: the filing session wrote
    # the correction down where it belonged and could not write into the other repo, and the
    # absorbing session implemented exactly what it was handed. What was missing was a named place to
    # look. Blank is a legitimate answer and means "this reports a fact, not a proposal".
    if source_repo is not None:
        transcript = claude_transcript()
        lines += [
            f"source_repo: {source_repo}",
            f"source_session: {transcript.name}" if transcript else "source_session: # transcript filename, or blank",
            # Stamped, not asked: the filing *is* the moment, to the minute, and a hand-typed value
            # came in four shapes across 57 plans (2026-12-09). ISO 8601 in UTC, one shape.
            f"source_moment: {now_utc()}",
            "source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact",
        ]
    # The `# ` title, scaffolded rather than left to habit. 39 of this corpus's 48 plans had grown
    # one anyway and nothing ever asked for it, so the nine without were the drift — and since
    # 2026-09-22 it is load-bearing: `commit` reads the title for the subject of the commit that
    # files the plan, and falls back to this slug, which is the unusable default that made 369 of
    # 403 measured calls pass `-m` by hand. Seeded from the topic so the fallback is never worse
    # than the old behaviour, and phrased as a placeholder because a slug is not a sentence.
    lines += ["---", "", body or f"{plan_heading(topic)}\n\n## Context", ""]
    if source_repo is not None and not body:
        lines += [
            "## Evidence",
            "",
            "<!-- The point of a cross-repo capture: cite the turns, do not summarise them.",
            "     - the transcript path, and an ISO timestamp *and* a distinctive quoted phrase",
            "       (either alone can miss in a multi-megabyte file)",
            "     - the user's correction, verbatim",
            "     - the repro: what was asked, what happened, what should have happened -->",
            "",
        ]
    if not body:
        lines += ["## Open questions", "", "## Recommended direction", ""]

    target.mkdir(parents=True, exist_ok=True)
    # Exclusive create: the exists() check above and this write are two steps, and two sessions
    # filing one topic on one day would otherwise both write, the second silently replacing the first.
    try:
        with path.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write("\n".join(lines))
    except FileExistsError:
        raise PlanError(f"{path} already exists — update it in place rather than opening a second file") from None
    print(f"created: {path}")
    print(f"where:   {where}")
    if belongs_to:
        # Named on every create, not only when something looks wrong. The cross-repo guard compares
        # against cwd, and cwd can drift — when it does, both sides of that comparison drift with it
        # and the guard cannot fire at all. Saying which repo the plan just became the property of
        # is the one check that survives drift, because it depends on nothing that drifted.
        print(f"repo:    {belongs_to}")
    holding = store or cfg.store.path
    if where in {"store", "unscoped"} and not (holding / ".git").is_dir():
        print(f"note:    {holding} is not a git repository yet — plans.py install")
    if where == "unscoped":
        print("note:    belongs to no repo yet — plans.py graduate <file> --to <repo> when it does")
    return 0


def is_within(path: Path, parent: Path) -> bool:
    try:
        return path.resolve().is_relative_to(parent.resolve())
    except OSError:
        return False


def auto_scope(cfg: Config, routing: Routing) -> str:
    """`repo` when the session sits in a routed repo, `family` otherwise.

    Inside either store the answer is `family`: a store is a git repository, so `resolve` finds a
    repo root there, but it is not a project and a session that has cd'd into it is asking about
    everything rather than about the store's own directory.
    """
    if routing.repo_root is not None and any(is_within(routing.repo_root, s.path) for s in cfg.stores()):
        return "family"
    return "repo" if routing.verdict == "ok" else "family"


def repo_scope_plans(cfg: Config, routing: Routing) -> list[ScopedPlan]:
    """Everything about the repo the session is in, plus the plans that belong to no repo yet.

    Deliberately not `routing.read_dirs()`. A route decides where a *write* lands; letting it decide
    what a *read* can see is what kept unscoped plans invisible from every repo on a machine whose
    roots are all `mode = "repo"` — the set with no other route back to attention was the one set
    nothing surfaced. Same argument `family_plans` already makes: discovery must not depend on the
    routing config being complete.
    """
    label = routing.rel or (routing.repo_root.name if routing.repo_root else "(repo)")
    found: list[ScopedPlan] = []
    for where in ("repo", "store"):
        directory = routing.dir_for(where)
        if directory is not None:
            found.extend(ScopedPlan(label, plan) for plan in plans_in(directory, where))
    found.extend(ScopedPlan(UNSCOPED_DIR, plan) for plan in plans_in(cfg.unscoped, "unscoped"))
    return found


def cmd_list(args: argparse.Namespace, ws: Workspace) -> int:
    """What is open, at whichever breadth the question was asked at.

    One command rather than two: a per-repo index and a machine-wide one differ only in breadth, and
    `--scope` is that axis. Ownership stays per-repo either way — this is a view, nothing is written.
    """
    cfg = ws.config
    routing = ws.routing
    scope = args.scope if args.scope != "auto" else auto_scope(cfg, routing)
    entries = _plans_at_scope(ws, scope)
    all_entries = entries
    entries = _select(entries, args)
    if args.ready:
        entries = _ready(entries, ws)
    if args.count:
        return _print_counts(entries, scope, as_json=args.json)
    if args.json:
        print(json.dumps([_plan_payload(entry) for entry in entries], indent=2))
        return 0

    print(f"scope:   {scope}{' (auto)' if args.scope == 'auto' else ''}")
    if scope == "repo":
        store = routing.store or cfg.store_for(routing.rel)
        tier = f"  [{store.tier}]" if cfg.split_by_sensitivity else ""
        print(f"repo:    {routing.rel or routing.repo_root}")
        print(f"store:   {store.path}{tier}")
    else:
        print(f"root:    {cfg.projects_root}")
        for store in cfg.stores():
            print(f"store:   {store.path}{f'  [{store.tier}]' if cfg.split_by_sensitivity else ''}")
    if not entries:
        # Not necessarily an empty repo: a `plans/` holding nothing but landed plans is a
        # retirement backlog, and "(no plan files)" on its own would be a lie of omission.
        print("\n(no open plans)")
        _print_status_drift(all_entries)
        _print_retirements_owed(all_entries, args)
        return 0

    elided = _print_rows(entries, show_repo=scope != "repo", limit=_idea_limit(args, cfg), args=args)
    if scope == "repo":
        _print_absorbable(routing)
        _print_inbound_dependencies(ws, routing)
    elif scope == "family":
        _print_family_dependencies(entries)
    _print_status_drift(all_entries)
    _print_footer(cfg, entries, elided, args)
    _print_retirements_owed(all_entries, args)
    return 0


def _ready(entries: list[ScopedPlan], ws: Workspace) -> list[ScopedPlan]:
    """Open plans nothing open is blocking: not `blocked on …`, and every plan named in `depends_on`
    already at a terminal status or retired.

    A retired plan is deleted, so a name no plan answers to counts as done. That is the convention
    working, not a guess, and `doctor` is where a mistyped name would surface. The family is read
    only when some plan names another, because a dependency may live in a different repo.
    """
    entries = [pair for pair in entries if pair.plan.group not in ("blocked", *TERMINAL_STATUSES)]
    if not any(plan_dependencies(pair.plan) for pair in entries):
        return entries
    still_open = {pair.plan.path.stem for pair in ws.family_plans if pair.plan.group not in TERMINAL_STATUSES}
    return [pair for pair in entries if not still_open.intersection(plan_dependencies(pair.plan))]


def _print_retirements_owed(entries: list[ScopedPlan], args: argparse.Namespace) -> None:
    """Terminal-status plans are hidden from the rows but never silently.

    `plans/` is a working set that empties out, so a `landed` plan still sitting in one is a
    retirement owed — the single most useful thing this command can point at. Hiding it with no
    trace is what the pre-scope `list` avoided by showing terminal rows outright; the count says the
    same thing in one line instead of N.
    """
    if args.all or args.status:
        return
    owed = [pair for pair in entries if pair.plan.group in TERMINAL_STATUSES]
    if owed:
        print(f"{len(owed)} plan(s) at a terminal status await retirement — --all to see them")
    waiting = [pair.plan for pair in entries if pair.plan.group not in TERMINAL_STATUSES and is_waiting(pair.plan)]
    if waiting:
        soonest = min(plan.wait for plan in waiting)
        print(f"{len(waiting)} plan(s) snoozed with wait:, the soonest back on {soonest} — --all to see them")


def _idea_limit(args: argparse.Namespace, cfg: Config) -> int:
    """`--limit` wins over the configured cap; 0 means no cap at either level."""
    return cfg.idea_limit if args.limit is None else args.limit


def _select(entries: list[ScopedPlan], args: argparse.Namespace) -> list[ScopedPlan]:
    """An explicit --status wins over the open-work default, so `--status landed` still works."""
    if args.status:
        entries = [pair for pair in entries if pair.plan.status.startswith(args.status)]
    elif not args.all:
        entries = [pair for pair in entries if pair.plan.group not in TERMINAL_STATUSES and not is_waiting(pair.plan)]
    if args.tag:
        entries = [pair for pair in entries if pair.plan.tags.get(args.tag)]
    if getattr(args, "search", None):
        entries = [pair for pair in entries if search_lines(pair.plan, args.search) is not None]
    if args.stale is not None:
        entries = [pair for pair in entries if _is_stale(pair.plan, args.stale)]
    if args.since is not None:
        entries = [pair for pair in entries if _moved_since(pair.plan, args.since)]
    return entries


def search_lines(plan: PlanFile, query: str) -> list[tuple[int, str]] | None:
    """The plan's lines matching any word of `query`, or None unless every word is in the plan.

    Plain, case-insensitive AND over the whole text, title and filename included. Measured
    2026-12-09: reading every plan on a synthetic machine of 2,100 took about 0.7 s, so an index
    would buy nothing yet; zk's SQLite cache is the shape to reach for if that changes.
    """
    words = [word.lower() for word in query.split() if word]
    haystack = f"{plan.path.name}\n{plan.text}".lower()
    if not words or not all(word in haystack for word in words):
        return None
    return [
        (number, line.strip())
        for number, line in enumerate(plan.text.splitlines(), start=1)
        if any(word in line.lower() for word in words)
    ]


def cmd_search(args: argparse.Namespace, ws: Workspace) -> int:
    """Which live plans mention every one of these words, and the lines where they do.

    Before this, "which plans mention X" had no command at all and was answered with Grep, which
    misses the store and `_unscoped` and reads retired history no better (2026-12-09).
    """
    cfg = ws.config
    routing = ws.routing
    scope = args.scope if args.scope != "auto" else auto_scope(cfg, routing)
    if scope == "repo":
        ws.require_routable()
        entries = repo_scope_plans(cfg, routing)
    else:
        entries = ws.family_plans
    if not args.all:
        entries = [pair for pair in entries if pair.plan.group not in TERMINAL_STATUSES]
    query = " ".join(args.words)
    hits = [(pair, lines) for pair in entries if (lines := search_lines(pair.plan, query)) is not None]
    hits.sort(key=lambda hit: (-len(hit[1]), hit[0].repo, hit[0].plan.path.name))
    if args.json:
        payload = [
            _plan_payload(pair) | {"lines": [{"line": number, "text": text} for number, text in lines]}
            for pair, lines in hits
        ]
        print(json.dumps(payload, indent=2))
        return 0
    for (rel, plan), lines in hits[: args.limit or None]:
        print(f"{rel}  {plan.path.name}  [{plan.status}]")
        if plan.title:
            print(f"  {_clip(plan.title, TITLE_WIDTH)}")
        if args.gist and (gist := gist_of(plan.text)):
            print(f"  {_clip(gist, GIST_WIDTH)}")
        for number, text in lines[: args.lines]:
            print(f"    {number}: {_clip(text, TITLE_WIDTH)}")
        if len(lines) > args.lines:
            print(f"    … {len(lines) - args.lines} more matching line(s)")
    shown = len(hits) if not args.limit else min(len(hits), args.limit)
    print(f"\n{len(hits)} plan(s) match {query!r} at {scope} scope{'' if args.all else ', open plans only'}", end="")
    print(f"; showing {shown} — --limit 0 for all" if shown < len(hits) else "")
    return 0


class AboutPlan(NamedTuple):
    """An open plan that concerns a file, and what says so."""

    entry: ScopedPlan
    lines: list[int]
    commits: list[str]


def repo_file(repo: Path, asked: str) -> str:
    """`asked` as a path in `repo`: one that exists, the tail of one tracked file, or one git remembers.

    Raises rather than guesses, because "no plan is about it" is the wrong answer to a mistyped path.
    """
    for base in (Path.cwd(), repo):
        path = (base / asked).resolve()
        if path.is_file() and _inside(repo, path):
            return path.relative_to(repo.resolve()).as_posix()
    plain = Path(asked).as_posix().removeprefix("./")
    tracked = (git(["ls-files", "-z"], repo) or "").split("\0")
    ends = [name for name in tracked if name == plain or name.endswith(f"/{plain}")]
    if len(ends) == 1:
        return ends[0]
    if ends:
        raise PlanError(f"{asked} could be any of {', '.join(ends[:8])}; give more of the path")
    if git(["log", "-1", "--format=%h", "--", plain], repo):
        return plain
    raise PlanError(f"{asked} is no file in {repo}, and no commit there ever touched it")


def names_for(repo: Path, file: str) -> re.Pattern[str]:
    """Matches the ways a plan's text writes `file`: its path, or a tail of it, with at least one
    folder, that no other tracked file shares (`game/flight.py` for `src/x/game/flight.py`)."""
    parts = file.split("/")
    others = [name for name in (git(["ls-files", "-z"], repo) or "").split("\0") if name != file]
    tails = [file]
    for start in range(1, len(parts) - 1):
        tail = "/".join(parts[start:])
        if any(name.endswith(f"/{tail}") or name == tail for name in others):
            break
        tails.append(tail)
    spelled = "|".join(re.escape(tail) for tail in tails)
    return re.compile(rf"(?<![\w./-])(?:\./)?(?:{spelled})(?![\w/-]|\.\w)")


def plans_about(repo: Path, entries: list[ScopedPlan], file: str) -> tuple[list[AboutPlan], list[str]]:
    """The plans among `entries` that concern `file`, the best attested first, and the names of the
    plans cited by its commits that are not among them: closed, or retired."""
    named = names_for(repo, file)
    cited: dict[str, list[str]] = {}
    log = git(["log", "--follow", "--no-merges", "--format=%x1d%cs%x1f%B", "--", file], repo, timeout=60)
    for record in (log or "").split("\x1d"):
        date, _, message = record.partition("\x1f")
        for name in dict.fromkeys(PLAN_NAME_RE.findall(message)):
            cited.setdefault(name, []).append(date)
    found = []
    for entry in entries:
        lines = [number for number, line in enumerate(entry.plan.text.splitlines(), start=1) if named.search(line)]
        commits = cited.pop(entry.plan.path.name, [])
        if lines or commits:
            found.append(AboutPlan(entry, lines, commits))
    found.sort(key=lambda hit: (-len(hit.commits), -len(hit.lines), hit.entry.plan.path.name))
    return found, sorted(cited, reverse=True)


def cmd_about(args: argparse.Namespace, ws: Workspace) -> int:
    """The open plans that concern a file, from their text and from the commits to it that name them.

    For before an edit, and to see that two agents are about to meet in one file. Measured 2026-12-23
    on 193 plans and 1,077 files: text and history together find 49% of the plans a file's commits
    name, and a `touches:` field filled in for the purpose found 20%, so there is no such field.
    """
    routing = ws.require_routable()
    if routing.repo_root is None:
        raise PlanError("about needs a repo: run it inside one, or pass --path")
    entries = [pair for pair in repo_scope_plans(ws.config, routing) if pair.plan.group not in TERMINAL_STATUSES]
    root = routing.repo_root
    files = dict.fromkeys(repo_file(root, asked) for asked in args.files)
    answers = [(file, *plans_about(root, entries, file)) for file in files]
    if args.json:
        payload = [
            {
                "file": file,
                "plans": [_plan_payload(hit.entry) | {"lines": hit.lines, "commits": hit.commits} for hit in found],
                "closed": closed,
            }
            for file, found, closed in answers
        ]
        print(json.dumps(payload, indent=2))
        return 0
    for file, found, closed in answers:
        print(f"{file}: {len(found)} open plan(s)")
        for hit in found:
            _print_about(hit)
        if closed:
            more = f" and {len(closed) - 3} more" if len(closed) > 3 else ""
            print(f"  closed or retired, cited by its commits: {', '.join(closed[:3])}{more} — archive --show <file>")
    print("\nFrom the plans' text and the commits naming them: about half of what concerns a file shows here.")
    return 0


def _print_about(hit: AboutPlan) -> None:
    plan = hit.entry.plan
    print(f"  {plan.path.name}  [{plan.status}]")
    if gist := gist_of(plan.text) or plan.title:
        print(f"    {_clip(gist, GIST_WIDTH)}")
    why = []
    if hit.commits:
        why.append(f"{len(hit.commits)} commit(s) to it name the plan, the latest {hit.commits[0]}")
    if hit.lines:
        more = f" and {len(hit.lines) - 5} more" if len(hit.lines) > 5 else ""
        why.append(f"named on line {', '.join(map(str, hit.lines[:5]))}{more}")
    print(f"    {'; '.join(why)}")


# --- check: which open plans has later work made untrue ---------------------------------------------------

CHECK_PATH_RE = re.compile(r"[\w.-]+(?:/[\w.-]+)+")
CHECK_PLAN_RE = re.compile(r"\d{4}-\d{2}-\d{2}-[\w.-]+?\.md")
CHECK_MERGE_RE = re.compile(r"^Merge (?:remote-tracking )?branch '([^']+)'")
CHECK_SHOWN = 4  # events named per reason; the rest are a count
CHECK_LINE = 160  # characters of a plan's line quoted beside a passing mention
CHECK_TINY = 2  # lines changed: a reworded comment or a moved reference
SHORTEST_BRANCH = 8  # `main` or `dev` in a sentence is no reference to a branch
CHANGED = "a file it names changed since"


@dataclass(frozen=True)
class CheckedCommit:
    sha: str
    when: int
    message: str
    files: tuple[tuple[str, str], ...]  # (git's status letter, path)
    lines: dict[str, int]  # added and deleted, by path; none for a binary


@dataclass
class CheckFinding:
    plan: str
    status: str
    reasons: dict[str, list[str]] = field(default_factory=dict)
    # The plan's line and the commit, where all there is is one changed file that the plan names once, or that
    # hardly changed.
    passing: str = ""

    @property
    def strong(self) -> bool:
        """Whether more than a changed file speaks against the plan. On the 193 plans that were corrected by
        hand on 2026-12-23 these were 69, 66 of them rightly, with 90% of the wrong statuses. In runs after a
        batch of work, 5 of 136 plans listed with the changed files among the reasons were corrected."""
        return set(self.reasons) != {CHANGED}


def _checked_git(repo: Path, *args: str) -> str:
    out = git(["-c", "core.quotepath=off", *args], repo, timeout=60)
    if out is None:
        raise PlanError(f"check could not read the history: git {args[0]} failed in {repo}")
    return out


def _commits_to_check(repo: Path, since: str | None, not_before: int | None) -> list[CheckedCommit]:
    window = [f"{since}..HEAD" if since else "HEAD"]
    window += [f"--since={not_before}"] if not_before is not None else []
    log = _checked_git(repo, "log", *window, "--no-renames", "--raw", "--numstat", "--format=%x01%h%x02%ct%x02%B%x02")
    found: list[CheckedCommit] = []
    for block in log.split("\x01")[1:]:
        sha, when, message, files = block.split("\x02", 3)
        rows = [line.split("\t") for line in files.splitlines() if "\t" in line]
        # `--raw` rows start with a colon and end in the status letter; `--numstat` rows are two counts.
        letters = tuple((row[0][-1], row[1]) for row in rows if row[0].startswith(":"))
        lines = {row[2]: int(row[0]) + int(row[1]) for row in rows if len(row) == 3 and row[0].isdigit()}
        found.append(CheckedCommit(sha, int(when), message.strip(), letters, lines))
    return sorted(found, key=lambda commit: -commit.when)


def _last_edits(plans: Sequence[PlanFile]) -> dict[Path, int]:
    """When each plan was last committed, in whichever repository holds it. A plan that is uncommitted or being
    edited is left out: it is newer than any commit."""
    edits: dict[Path, int] = {}
    for folder in {plan.path.parent for plan in plans}:
        top = Path(_checked_git(folder, "rev-parse", "--show-toplevel"))
        for block in _checked_git(folder, "log", "--format=%x01%ct", "--name-only", "--", ".").split("\x01")[1:]:
            when, *names = block.splitlines()
            for name in filter(None, names):
                edits.setdefault((top / name).resolve(), int(when))
        for name in _checked_git(folder, "diff", "--name-only", "HEAD", "--", ".").splitlines():
            edits.pop((top / name).resolve(), None)
    return edits


def _change_text(path: str, touched: Sequence[CheckedCommit]) -> str:
    """`path (newest commit, how much)`: a reworded comment and a rewrite read alike without it."""
    size = sum(commit.lines.get(path, 0) for commit in touched)
    amount = f", {size} line{'s' * (size != 1)}" if size else ""
    return f"{path} ({touched[0].sha}{amount}{f' in {len(touched)} commits' if len(touched) > 1 else ''})"


def _passing_mention(text: str, events: Mapping[str, Sequence[CheckedCommit]]) -> str:
    if len(events) != 1:
        return ""
    ((path, touched),) = events.items()
    if text.count(path) != 1 and not 0 < sum(c.lines.get(path, 0) for c in touched) <= CHECK_TINY:
        return ""
    number, line = next((n, line) for n, line in enumerate(text.splitlines(), 1) if path in line)
    at = max(0, min(line.index(path) - CHECK_LINE // 3, len(line) - CHECK_LINE))
    subject = touched[0].message.splitlines()[0]
    return f"line {number}: {line[at : at + CHECK_LINE].strip()}\n  {_change_text(path, touched)}: {subject}"


def _reasons_against(plan: PlanFile, later: Sequence[CheckedCommit]) -> tuple[dict[str, list[str]], str]:
    """What the commits after a plan's last edit say against it, and its line where that is one passing mention."""
    cited = {path.rstrip(".") for path in CHECK_PATH_RE.findall(plan.text)}  # one may end a sentence
    events: dict[str, list[CheckedCommit]] = {}
    gone: set[str] = set()
    named: list[str] = []
    merged: dict[str, list[str]] = {}
    for commit in later:  # newest first
        for letter, path in commit.files:
            if path in cited and not path.endswith(".md"):  # prose moves without the work moving
                if path not in events and letter == "D":
                    gone.add(path)
                events.setdefault(path, []).append(commit)
        touched = {Path(path).name for _, path in commit.files}
        if plan.path.name in set(CHECK_PLAN_RE.findall(commit.message)) - touched:
            named.append(f"{commit.sha} {commit.message.splitlines()[0]}")
        if merge := CHECK_MERGE_RE.match(commit.message):
            branch = merge[1].removeprefix("origin/")  # `origin/develop` merged is a branch brought up to date
            names = {branch, branch.removeprefix("worktree-")}
            if any(len(name) >= SHORTEST_BRANCH and name in plan.text for name in names):
                merged.setdefault(branch, []).append(commit.sha)
    reasons = {
        "a file it names was removed since": [f"{p} ({c[0].sha})" for p, c in sorted(events.items()) if p in gone],
        CHANGED: [_change_text(p, c) for p, c in sorted(events.items()) if p not in gone],
        "a commit named it and left it alone": named,
        "a branch it names was merged since": [
            f"{branch} ({shas[0]}{f', {len(shas)} times' if len(shas) > 1 else ''})" for branch, shas in merged.items()
        ],
    }
    kept = {why: rows for why, rows in reasons.items() if rows}
    return kept, _passing_mention(plan.text, events) if list(kept) == [CHANGED] else ""


def check_findings(
    plans: Iterable[PlanFile], commits: Sequence[CheckedCommit], edits: Mapping[Path, int]
) -> list[CheckFinding]:
    """The open plans that disagree with `commits`, most reasons first. Every reason but the status is an event
    later than the plan's own last commit, so correcting a plan silences it. A check on the text alone ("names a
    file that does not exist") goes on firing on a correct plan that mentions its history."""
    found: list[CheckFinding] = []
    for plan in plans:
        finding = CheckFinding(plan.path.name, plan.status)
        if not status_is_known(plan.status):
            finding.reasons["status is not one of the convention's words"] = [plan.status or "(none)"]
        edited = edits.get(plan.path.resolve())
        if edited is not None and plan.group not in TERMINAL_STATUSES:
            against, finding.passing = _reasons_against(plan, [c for c in commits if c.when > edited])
            finding.reasons |= against
        if finding.reasons:
            found.append(finding)
    return sorted(found, key=lambda finding: (-len(finding.reasons), finding.plan))


def _ready_to_retire(repo: Path, plans: Iterable[PlanFile], edits: Mapping[Path, int]) -> list[str]:
    """Closed plans whose closing is on the remote. Without an upstream to ask, none is named."""
    ahead = git(["log", "@{upstream}..HEAD", "--format=", "--name-only"], repo)
    if ahead is None:
        return []
    held = {Path(path).name for path in ahead.splitlines()}
    closed = [plan.path for plan in plans if plan.group in TERMINAL_STATUSES and plan.path.resolve() in edits]
    return [path.name for path in closed if path.name not in held]


def cmd_check(args: argparse.Namespace, ws: Workspace) -> int:
    """The open plans that later commits speak against."""
    routing = ws.require_routable()
    if routing.repo_root is None:
        raise PlanError("check reads this repo's history; run it inside a repository")
    every = plan_files(routing)
    edits = _last_edits(every)
    commits = _commits_to_check(routing.repo_root, args.since, min(edits.values(), default=None))
    findings = check_findings(every, commits, edits)
    listed = [finding for finding in findings if finding.strong or args.all]
    changed = [finding.plan for finding in findings if not finding.strong]
    retire = _ready_to_retire(routing.repo_root, every, edits)
    if args.json:
        payload = {"repo": str(routing.repo_root), "since": args.since, "plans": len(every), "commits": len(commits)}
        payload |= {"findings": [asdict(f) for f in listed], "only_a_file_changed": changed, "ready_to_retire": retire}
        print(json.dumps(payload, indent=2))
        return 0
    print(f"{len(listed)} of {len(every)} plans to look at, against {len(commits)} commits")
    for finding in listed:
        print(f"\n{finding.plan}  [{finding.status[:60]}]")
        if finding.passing:
            print(f"  {finding.passing}")
            continue
        for why, rows in finding.reasons.items():
            more = f", +{len(rows) - CHECK_SHOWN} more" if len(rows) > CHECK_SHOWN else ""
            print(f"  {why}: {', '.join(rows[:CHECK_SHOWN])}{more}")
    if changed and not args.all:
        print(f"\n{len(changed)} more name a file that changed, and nothing else speaks against them: --all lists them")
    if listed:
        print("\nEach is a question: is the plan still true? Correct it if not; one that holds needs no edit.")
        print("Not seen here: work that moved to another plan, and a question that has been answered.")
    if retire:
        print(f"\nclosed and pushed, ready to retire ({len(retire)}): {', '.join(retire)}")
    return 0


def _is_stale(plan: PlanFile, days: int) -> bool:
    age = age_in_days(plan.updated)
    return age is None or age >= days


def _moved_since(plan: PlanFile, since: str) -> bool:
    """Whether a plan was updated on or after a date.

    An unstamped plan is excluded here and *included* by `--stale`, which is not an inconsistency:
    the questions are opposites. "What has nobody touched" must surface a file with no evidence of
    being touched; "what moved this week" must not claim a file moved when nothing says it did.
    """
    return bool(plan.updated) and plan.updated >= since


def iso_date(value: str) -> str:
    """Validate a YYYY-MM-DD argument at parse time, so a typo fails before anything is listed."""
    try:
        datetime.strptime(value, "%Y-%m-%d").replace(tzinfo=UTC)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{value!r} is not a YYYY-MM-DD date") from None
    return value


def age_in_days(updated: str) -> int | None:
    """Days since a plan's `updated` stamp, or None when it has none or it does not parse.

    None is not zero: a plan with no stamp is drift, and treating it as fresh would hide exactly the
    file most likely to have been abandoned.
    """
    try:
        stamped = datetime.strptime(updated, "%Y-%m-%d").replace(tzinfo=UTC).date()
    except ValueError:
        return None
    return (datetime.now(UTC).astimezone().date() - stamped).days


def _plan_payload(entry: ScopedPlan) -> dict[str, object]:
    rel, plan = entry
    return {
        "repo": rel,
        "path": str(plan.path),
        "title": plan.title,
        "gist": gist_of(plan.text),
        "where": plan.where,
        "status": plan.status,
        "updated": plan.updated,
        "tags": dict(plan.tags),
        "depends_on": list(plan.depends_on),
        "wait": plan.wait,
    }


def _print_rows(entries: list[ScopedPlan], *, show_repo: bool, limit: int, args: argparse.Namespace) -> int:
    """Render the grouped index, capping the `idea` tier only. Returns how many rows were elided.

    Only `idea` is capped. The live tiers are bounded by how much work can actually be in flight —
    measured 2026-08-29 on this author's machine, 19 live against 49 ideas — while `idea` grows
    without bound, so it is the only group whose output cost is unbounded. A limit that can hide
    in-progress work would make the command unsafe to trust, and a truncated answer to "what is
    next" is worse than an untruncated long one.
    """
    order = {name: index for index, name in enumerate((*STATUS_ORDER, "unknown"))}
    grouped: dict[str, list[ScopedPlan]] = {}
    for entry in sorted(entries, key=lambda pair: (order[pair.plan.group], pair.repo, pair.plan.path.name)):
        grouped.setdefault(entry.plan.status, []).append(entry)
    repo_width = max(len(entry.repo) for entry in entries) if show_repo else 0
    name_width = max(len(entry.plan.path.name) for entry in entries)

    elided = 0
    for status, group in grouped.items():
        shown = group
        if status == "idea" and limit > 0 and len(group) > limit:
            # Newest first inside the capped tier: an idea nobody has touched in months is the one
            # row a cap may drop without costing anything.
            shown = sorted(group, key=lambda pair: pair.plan.updated, reverse=True)[:limit]
            shown = sorted(shown, key=lambda pair: (pair.repo, pair.plan.path.name))
            elided += len(group) - limit
        # A free-form status can be a whole paragraph; the drift section prints it in full instead.
        heading = status if len(status) <= HEADING_WIDTH else status[: HEADING_WIDTH - 1] + "…"
        capped = f", showing {len(shown)}" if len(shown) != len(group) else ""
        print(f"\n{heading} ({len(group)}{capped})")
        for rel, plan in shown:
            tags = "  ".join(f"{count} {name}" for name, count in sorted(plan.tags.items()))
            prefix = f"  {rel.ljust(repo_width)}  " if show_repo else "  "
            line = f"{prefix}{plan.where:<8} {plan.path.name.ljust(name_width)}"
            age = age_in_days(plan.updated)
            stamp = f"updated {plan.updated or '?'}"
            if args.stale is not None:
                stamp += f" ({age}d)" if age is not None else " (no stamp)"
            print(f"{line}  {stamp}{'  ' + tags if tags else ''}")
            if plan.title:
                # On its own indented line: appended to a row it pushed the tags off the screen, and
                # the title is what the row is for when the slug alone does not say.
                print(f"{' ' * len(prefix)}  {_clip(plan.title, TITLE_WIDTH)}")
            if args.gist and (gist := gist_of(plan.text)):
                print(f"{' ' * len(prefix)}  {_clip(gist, GIST_WIDTH)}")
    return elided


TITLE_WIDTH = 96


def _clip(text: str, width: int) -> str:
    return text if len(text) <= width else text[: width - 1] + "…"


def _plans_at_scope(ws: Workspace, scope: str) -> list[ScopedPlan]:
    if scope == "repo":
        ws.require_routable()
        return repo_scope_plans(ws.config, ws.routing)
    if scope == "unscoped":
        return [ScopedPlan(UNSCOPED_DIR, plan) for plan in plans_in(ws.config.unscoped, "unscoped")]
    return ws.family_plans


def _print_counts(entries: list[ScopedPlan], scope: str, *, as_json: bool) -> int:
    """`list --count`: how many, by status group, and no rows — the cheap first look at a big store."""
    order = {name: index for index, name in enumerate((*STATUS_ORDER, "unknown"))}
    by_group = Counter(entry.plan.group for entry in entries)
    groups = {name: by_group[name] for name in sorted(by_group, key=order.__getitem__)}
    locations = len({entry.repo for entry in entries})
    if as_json:
        print(json.dumps({"scope": scope, "total": len(entries), "locations": locations, "by_status": groups}))
        return 0
    print(f"scope:   {scope}")
    for name, count in groups.items():
        print(f"  {name:<12} {count}")
    print(f"{len(entries)} plan(s) across {locations} location(s)")
    return 0


def _list_command(args: argparse.Namespace, **override: object) -> str:
    """The `list` invocation that reproduces this one with some flags changed, for a footer to print
    verbatim — Backlog.md's paging footer, because "--limit 0" alone loses the scope and filters."""
    flags = {
        "--scope": args.scope if args.scope != "auto" else None,
        "--status": args.status,
        "--tag": args.tag,
        "--search": args.search,
        "--stale": args.stale,
        "--since": args.since,
        "--limit": args.limit,
    } | override
    parts = ["plans.py list"]
    for flag, value in flags.items():
        if value is not None:
            parts.append(f"{flag} {shlex.quote(str(value))}")
    parts += [flag for flag in ("--all", "--ready") if getattr(args, flag[2:])]
    return " ".join(parts)


def _print_footer(cfg: Config, entries: list[ScopedPlan], elided: int, args: argparse.Namespace) -> None:
    totals = Counter(name for entry in entries for name in entry.plan.tags.elements())
    # DECISION records an answer rather than something left to do, so counting it as "open" made
    # the footer read 156 open items more than there were (2026-12-09).
    open_tags = "  ".join(f"{totals[name]} {name}" for name in TAG_NAMES if totals[name] and name != "DECISION")
    print(f"\n{len(entries)} plan(s) across {len({entry.repo for entry in entries})} location(s)")
    if elided:
        print(f"{elided} idea(s) not shown — {_list_command(args, **{'--limit': 0})}")
    if open_tags:
        print(f"open tags: {open_tags}")
    if totals["DECISION"]:
        print(f"recorded decisions: {totals['DECISION']}")

    public = set(cfg.public_root_names())
    if any(entry.repo.split("/")[0] not in public and entry.repo != UNSCOPED_DIR for entry in entries):
        print("Rows outside a public root name repos that are not yours to disclose — this listing is")
        print("for deciding what to work on, never for pasting into a repo you publish.")


def _blocked_by(entries: list[ScopedPlan]) -> dict[str, list[str]]:
    """`depends_on` as a blocked-by view, which is the only thing that ever made the field useful.

    A plan naming a sibling repo is waiting on work there; from that repo's own `plans/` directory
    the wait is invisible, which is the discovery gap this command exists to close. Keyed by the
    bare repo name the field carries, not by a path — `depends_on: [repo-tasks]` names a repo.
    """
    waiting: dict[str, list[str]] = {}
    for rel, plan in entries:
        for name in repo_dependencies(plan):
            waiting.setdefault(name, []).append(f"{rel}/{plan.path.name}")
    return waiting


def _print_family_dependencies(entries: list[ScopedPlan]) -> None:
    """Counts, not edges.

    Every edge printed here is one line, so the section grows with the corpus exactly the way the
    `idea` tier did — measured 2026-08-29, 22 of 81 lines in this author's family listing, the
    largest single section once the idea cap landed. Capping one tier only moves an unbounded cost
    unless the other unbounded section is bounded too. The edges themselves are actionable in one
    place, `--scope repo` inside the repo being waited on, so that is where they are printed.
    """
    waiting = _blocked_by(entries)
    if not waiting:
        return
    print("\nblocked by another repo (depends_on) — run --scope repo there for the plans")
    for name in sorted(waiting):
        print(f"  {name} <- {len(waiting[name])} plan(s)")


def _print_absorbable(routing: Routing) -> None:
    """A session that skipped the start-of-session proposal still sees the backlog here."""
    pending = absorbable(routing)
    if pending:
        print(f"\n{len(pending)} plan(s) filed for this repo await absorption — plans.py absorb")


def _print_inbound_dependencies(ws: Workspace, routing: Routing) -> None:
    """What other repos are waiting on *this* one — the actionable half, and bounded by definition.

    Needs the family pass: a repo's own `plans/` cannot contain the plan that names it. Cheap, since
    `repo_paths` stops at each `.git` without walking any repo's contents.
    """
    name = (routing.rel or "").split("/")[-1] or (routing.repo_root.name if routing.repo_root else "")
    dependents = sorted(_blocked_by(ws.family_plans).get(name, []))
    if not dependents:
        return
    print(f"\nwaiting on this repo ({len(dependents)})")
    for dependent in dependents:
        print(f"  {dependent}")


def _print_status_drift(entries: list[ScopedPlan]) -> None:
    """Statuses outside the vocabulary, at every scope.

    Family scope is the only view that catches drift in a repo nobody is working in, but it is the
    wrong *only* place to catch it: the session that can see a repo-scoped finding from family scope
    is in another repo and may not write to the one that owns it, while the session that can fix it
    saw a drifted status rendered as a group heading and read it as deliberate. The check needs
    nothing a single repo lacks — the vocabulary is a fixed enum — so it runs wherever `list` does.

    Takes the *unfiltered* set on purpose. A drift that begins with a terminal status
    (`landed 2026-08-30`) is grouped as terminal and dropped by the default open-work filter, so
    passing the displayed rows would hide the drift most likely to be asserting a plan is finished.
    """
    drifted = sorted({entry.plan.status for entry in entries if not status_is_known(entry.plan.status)})
    if not drifted:
        return
    vocabulary = " | ".join((*STATUS_EXACT, "blocked on …", "superseded by …"))
    print(f"\nstatus drift ({len(drifted)}) — not in the vocabulary: {vocabulary}")
    for status in drifted:
        files = [f"{rel}/{plan.path.name}" for rel, plan in entries if plan.status == status]
        print(f"  {status!r}: {', '.join(sorted(files))}")


def cmd_tags(args: argparse.Namespace, ws: Workspace) -> int:
    """Every anchored tag across the plans `list` reads at the same scope, or in one plan.

    Read the same set as `list`: it used to read only `plans/` and the store, so on one repo `tags`
    counted 24 DEFERRED where `list` counted 29, the difference being `_unscoped` (2026-12-09). And
    machine-wide, which it could not do at all: "what do the DEFERRED items across all repos say"
    took a `tags` call per repo.
    """
    cfg = ws.config
    if args.file:
        routing = ws.require_routable()
        entries = [ScopedPlan(routing.rel or "", locate(cfg, routing, args.file))]
    elif args.scope == "family":
        entries = ws.family_plans
    else:
        entries = repo_scope_plans(cfg, ws.require_routable())
    if args.status:
        entries = [pair for pair in entries if pair.plan.status.startswith(args.status)]
    wanted = [args.tag] if args.tag else list(TAG_NAMES)

    found = [
        {"repo": rel, "path": str(plan.path), "tag": tag, "line": number, "text": line.strip()}
        for rel, plan in entries
        for number, tag, line in tag_lines(plan.text or plan_text(plan.path, strict=False))
        if tag in wanted
    ]
    if args.json:
        print(json.dumps(found, indent=2))
        return 0

    for hit in found:
        print(f"{display_path(Path(str(hit['path'])))}:{hit['line']}: {hit['text']}")
    print(f"\n{len(found)} tag(s) across {len(entries)} file(s): {', '.join(wanted)}")
    return 0


def _require_absorbed_before_retiring(plan: PlanFile, routing: Routing, status: str) -> None:
    """A repo that keeps its own plans must retire them in its own history, not in the store's.

    Retirement deletes the file, and `archive` reads retired plans back out of the deletion commit.
    If a plan bound for a repo-routed repo is retired while still sitting in the store mirror, its
    whole record — drafting, landing, and the deletion — lands in the store's history while the
    repo's history has nothing, and `archive` run inside that repo finds it missing. One plan, two
    histories, and the cheap-deletion rule stops holding.

    Only the terminal statuses are blocked. Marking a filed plan `in-progress` before absorbing it
    is harmless, because nothing has been deleted yet.
    """
    terminal = status.startswith(TERMINAL_STATUSES)
    if terminal and plan.where == "store" and routing.rule is not None and routing.rule.write == "repo":
        raise PlanError(
            f"{plan.path.name} is still in the store, and {routing.rel or 'this repo'} keeps its own "
            f"plans — retiring it here would put its history in the store instead of the repo.\n"
            f"  Absorb it first, from a session in that repo:  plans.py absorb --apply\n"
            f"  then set the status and retire it there, so one plan has one history."
        )


def cmd_set_status(args: argparse.Namespace, ws: Workspace) -> int:
    cfg = ws.config
    routing = ws.require_routable()
    plan = locate(cfg, routing, args.file)
    args.status = normalized_status(args.status, force=args.force)
    _require_absorbed_before_retiring(plan, routing, args.status)

    gates = next((tags for prefix, tags in STATUS_GATES.items() if args.status.startswith(prefix)), ())
    if gates and not args.force:
        blocking = [hit for tag in gates for hit in open_tags(plan.path, tag)]
        if blocking:
            for tag_hit in blocking:
                # `text` already opens with the tag name, so printing it again reads as a doubling.
                print(f"{plan.path}:{tag_hit.line}: {tag_hit.text}")
            named = " and ".join(f"[{tag}: …]" for tag in gates)
            raise PlanError(
                f"{len(blocking)} open tag(s) block status {args.status!r} — it gates on {named}; "
                f"resolve them (or --force, which the convention does not) and re-run. "
                "Tell the user what is open rather than forcing it; plans.py guide tags has the gate"
            )

    text = plan_text(plan.path)
    if _frontmatter_end(text.splitlines()) is None:
        raise PlanError(f"{plan.path} has no frontmatter block (an opening and a closing `---`) to update")
    put = {"status": args.status, "updated": today()}
    drop: tuple[str, ...] = ()
    if args.wait == "none" or (args.wait is None and args.status.startswith(TERMINAL_STATUSES)):
        drop = ("wait",)  # a finished plan has nothing to wait for
    elif args.wait is not None:
        put["wait"] = args.wait
    updated = rewrite_frontmatter(text, put, drop, lead=("status", "updated"), after="updated")
    plan.path.write_text(updated, encoding="utf-8", newline="\n")
    if args.json:
        payload = {"path": str(plan.path), "from": plan.status, "to": args.status, "updated": today()}
        print(json.dumps(payload | ({"wait": put["wait"]} if "wait" in put else {}), indent=2))
        return 0
    print(f"updated: {plan.path}")
    print(f"status:  {plan.status} -> {args.status}")
    if "wait" in put:
        print(f"wait:    hidden from `list` until {put['wait']} (--all shows it)")
    return 0


def wait_date(value: str) -> str:
    """`--wait`: a future YYYY-MM-DD, or `none` to clear it."""
    if value == "none":
        return value
    value = iso_date(value)
    if value <= today():
        raise argparse.ArgumentTypeError(f"{value} is not in the future; a wait that has passed hides nothing")
    return value


def is_waiting(plan: PlanFile) -> bool:
    return bool(plan.wait) and plan.wait > today()


def _tag_span(text: str, line_number: int) -> tuple[int, int, int]:
    """`(start of the line, start of the `[`, one past the balancing `]`)` for the tag on a line.

    A tag wraps across lines in a reflowed plan, so its end is the bracket that balances its
    opening one, not the end of its first line.
    """
    lines = text.split("\n")
    line_start = sum(len(line) + 1 for line in lines[: line_number - 1])
    open_at = text.index("[", line_start)
    depth = 0
    for index in range(open_at, len(text)):
        depth += {"[": 1, "]": -1}.get(text[index], 0)
        if depth == 0:
            return line_start, open_at, index + 1
    raise PlanError(f"line {line_number}: the tag opened there is never closed with `]`")


def resolve_question(text: str, line_number: int, answer: str, when: str) -> str:
    """The plan with one `[NEEDS CLARIFICATION: …]` turned into a `[DECISION: …]`, question kept.

    Lossless on purpose: the question is the record of what was open and why, and a later reader
    deciding whether to reopen it needs it. The shape is the one these plans settled on by hand
    2026-11-29 ("The question as it stood: …").

    A tag that is a list item keeps the question as a nested item under it. As a paragraph it split
    the list in two and ran into the next item, which Markdown then read as the paragraph's
    continuation (first real use, 2026-12-10, in a plan whose open questions were bullets).
    """
    line_start, open_at, close_at = _tag_span(text, line_number)
    inner = text[open_at + 1 : close_at - 1]
    question = " ".join(inner.split(":", 1)[1].split())
    decided = f"[DECISION: {answer.strip()} (decided {when})]"
    marker = text[line_start:open_at]
    if re.fullmatch(r"\s*[-*+] ", marker):
        indent = " " * len(marker)
        return text[:open_at] + f"{decided}\n{indent}- The question as it stood: {question}" + text[close_at:]
    rest = text[close_at:]
    gap = "" if rest.startswith("\n\n") or not rest.strip() else "\n"
    return text[:open_at] + f"{decided}\n\nThe question as it stood: {question}{gap}" + rest


def cmd_resolve(args: argparse.Namespace, ws: Workspace) -> int:
    routing = ws.require_routable()
    plan = locate(ws.config, routing, args.file)
    text = plan_text(plan.path)
    open_questions = [(number, line) for number, name, line in tag_lines(text) if name == "NEEDS CLARIFICATION"]
    if not open_questions:
        raise PlanError(f"{plan.path.name} has no open [NEEDS CLARIFICATION: …] to resolve")
    if args.which is None:
        chosen = open_questions if len(open_questions) == 1 else []
    elif args.which.isdigit():
        chosen = [(n, line) for n, line in open_questions if n == int(args.which)]
    else:
        chosen = [(n, line) for n, line in open_questions if args.which.lower() in _tag_text(text, n).lower()]
    if len(chosen) != 1:
        listed = "\n".join(f"  line {n}: {line.strip()[:100]}" for n, line in open_questions)
        if args.which is None:
            what = f"{len(open_questions)} questions are open"
        else:
            what = (
                f"no question matches {args.which!r}" if not chosen else f"{len(chosen)} questions match {args.which!r}"
            )
        raise PlanError(f"{what}; name one by its line number or by words in it:\n{listed}")
    number = chosen[0][0]
    resolved = resolve_question(text, number, args.answer, today())
    # In place, no `lead`: `lead` puts the keys it is *given* first, so naming `status` there while
    # passing only `updated` moved `updated` above `status` (caught on this repo's own plan, 2026-12-10).
    resolved = rewrite_frontmatter(resolved, {"updated": today()})
    plan.path.write_text(resolved, encoding="utf-8", newline="\n")
    left = len(open_questions) - 1
    print(f"resolved: {plan.path}:{number}")
    print(f"open:     {left} question(s) left" + ("" if left else " — `planned` is no longer gated by one"))
    return 0


def _tag_text(text: str, line_number: int) -> str:
    _, open_at, close_at = _tag_span(text, line_number)
    return text[open_at:close_at]


def plan_references(text: str, exclude: str) -> list[str]:
    """Plan filenames a plan's own text names, other than itself.

    The dirty-store rule requires a plan written alongside an existing one to reference it, so the
    reference is the signal that two files cover one topic. Deterministic, unlike guessing from
    similar titles — and it costs the author nothing they were not already told to write.
    """
    return sorted({name for name in PLAN_NAME_RE.findall(text) if name != exclude})


def consolidation_pairs(routing: Routing, pending: list[PlanFile]) -> dict[str, list[str]]:
    """For each plan awaiting absorption, the plans it says it relates to that actually exist.

    Checked against both directories: a plan filed while the store was dirty may reference another
    filed plan, or one already committed in the repo.
    """
    known = {plan.path.name for plan in pending}
    repo_dir = routing.repo_dir
    known |= {path.name for path in repo_dir.glob("*.md")} if repo_dir and repo_dir.is_dir() else set()
    pairs: dict[str, list[str]] = {}
    for plan in pending:
        cited = plan_references(plan_text(plan.path, strict=False), plan.path.name)
        related = [name for name in cited if name in known]
        if related:
            pairs[plan.path.name] = related
    return pairs


def absorbable(routing: Routing) -> list[PlanFile]:
    """Plans filed for this repo that belong in its own tree.

    Only for a repo whose route writes to `repo`: for one routed to the store, the mirror *is* the
    permanent home and nothing is in transit. That is the whole distinction, read from route plus
    location rather than from a frontmatter field nobody would maintain.
    """
    if routing.rule is None or routing.rule.write != "repo" or routing.store_dir is None:
        return []
    return plans_in(routing.store_dir, "store")


def split_still_being_written(routing: Routing, pending: list[PlanFile]) -> tuple[list[PlanFile], list[PlanFile]]:
    """The filings ready to absorb, and the ones still untracked or modified in the store.

    An uncommitted filing may belong to a session that is still writing it. Confirmed 2026-11-08:
    `absorb --apply` ran moments after another session's `new --for`, moved the empty skeleton into
    the repo, and the filing session then wrote its real plan to the store path and committed it, so
    the repo held a blank plan and the store the real one under one name. These filings are held
    back, as `links fix --yes` refuses a dirty store, and the next `absorb` offers them once they are
    committed. A filing whose author crashed before committing is the cost, and `pending` shows it.
    """
    if not pending or routing.store_dir is None:
        return pending, []
    store_root = repo_root_of(routing.store_dir)
    if store_root is None:
        return pending, []
    # Not `status --porcelain`: `git()` strips its output, which ate the leading space of a first
    # ` M path` line and mis-sliced the path, so a committed filing being edited read as ready
    # (reproduced 2026-12-09) — the pitfall `pending_in` already names.
    try:
        rel = routing.store_dir.resolve().relative_to(store_root.resolve()).as_posix()
    except ValueError:
        return pending, []
    dirty = set(uncommitted_paths(store_root, rel))
    ready = [plan for plan in pending if plan.path.resolve() not in dirty]
    held = [plan for plan in pending if plan.path.resolve() in dirty]
    return ready, held


def _print_held(held: list[PlanFile]) -> None:
    if not held:
        return
    print(f"\n{len(held)} filing(s) not offered: uncommitted in the store, so its author may still be writing it:")
    for plan in held:
        print(f"  {plan.path.name}")
    print("  The next absorb offers each one once it is committed.")


def unannounced_filings(routing: Routing) -> list[tuple[PlanFile, str]]:
    """Plans another repo's session filed for a store-routed repo that nobody here has touched yet.

    For such a repo the mirror is the permanent home, so `absorbable` correctly finds nothing in
    transit, and a filing landed silently among the repo's own plans. Confirmed 2026-11-25: a
    correction filed for a store-routed repo sat unread through two `absorb` runs 17 days apart,
    found only because a harvest's `list` showed an unfamiliar title. On a corporate machine every
    repo is routed this way, so the arrival signal was missing exactly where it is needed most.

    The marker is `source_repo` naming a repo other than this one, which `new --for` writes and a
    native plan never carries. "Not yet touched" is read from the store's history: only the filing
    commit, or none if it was never committed. The first committed edit here, whether `set-status`, a
    note or a fold-in, stops it being reported, so there is no seen-marker to keep. An uncommitted one
    is returned too, and `cmd_absorb` holds it back through `split_still_being_written`.
    """
    if routing.rule is None or routing.rule.write != "store" or routing.store_dir is None:
        return []
    store_root = repo_root_of(routing.store_dir)
    if store_root is None:
        return []
    found: list[tuple[PlanFile, str]] = []
    for plan in plans_in(routing.store_dir, "store"):
        source = parse_frontmatter(plan_text(plan.path, strict=False)).get("source_repo", "").strip()
        if not source or source in (routing.rel, routing.identity):
            continue
        touched = git(["log", "--format=%H", "--", str(plan.path)], store_root)
        if touched is not None and len(touched.splitlines()) <= 1:
            found.append((plan, source))
    return found


def _print_unannounced(routing: Routing, filed: list[tuple[PlanFile, str]]) -> None:
    if not filed:
        return
    repo = routing.rel or routing.repo_root
    print(f"\n{len(filed)} plan(s) filed for {repo} by another repo's session, unread here:")
    for plan, source in filed:
        print(f"  {plan.path.name:<52} {plan.status}  from {source}")
    print("  This repo keeps its plans in the store, so these are already where they belong. Read each;")
    print("  the first committed edit to one (set-status, a note, a fold-in) stops it being reported.")


def retirements_owed(routing: Routing) -> tuple[list[PlanFile], list[PlanFile]]:
    """This repo's terminal plans, split into the ones stalled mid-retirement and the aged rest.

    `plans/` is defined as a working set that empties out, and nothing has ever asked anyone to empty
    it — the convention is missing a trigger, not a mechanism. Measured 2026-08-29, machine-wide:
    nine terminal plans across five repos, two of them reached that day, so the backlog grew faster
    than it drained while `list`'s footer printed throughout.

    The stalled half is separated because it is a different request. A plan carrying `## Migrated to`
    has had the expensive half done — triage, a home for the rationale, the section written and
    committed — and is waiting on reference fixes and a delete. It is both the cheapest to finish and
    the most likely to be lost, since no listing distinguishes it from one nobody has started.
    """
    terminal = [plan for plan in plan_files(routing) if plan.group in TERMINAL_STATUSES]
    stalled = [plan for plan in terminal if plan.migrated]
    aged = [
        plan
        for plan in terminal
        if not plan.migrated and (age_in_days(plan.updated) or 0) >= RETIREMENT_PROMPT_AFTER_DAYS
    ]
    aged.sort(key=lambda plan: plan.updated or "")
    return stalled, aged


def _retirement_payload(plan: PlanFile, *, stalled: bool) -> dict[str, object]:
    return {
        "path": str(plan.path),
        "name": plan.path.name,
        "status": plan.status,
        "updated": plan.updated,
        "days": age_in_days(plan.updated),
        "stalled_mid_retirement": stalled,
    }


def cmd_absorb(args: argparse.Namespace, ws: Workspace) -> int:
    """Take plans filed for this repo from the store into the repo's own `plans/`.

    Run from inside the repo that owns them, which is what keeps this from being a foreign commit:
    the session writes only to its own tree, and to the store only to remove what it just took.

    It also carries the retirement prompt, because it is the once-per-session call: already
    documented as the first thing a session runs, already silent when it has nothing to say, and
    therefore the only command in this skill guaranteed to reach a session that is not otherwise
    thinking about plans — which is exactly where the backlog accumulates.
    """
    routing = ws.require_routable()
    # First, so a plan filed on another machine is in the store before anything reads it. Without
    # it, "nothing waiting" and "never fetched" print the same nothing.
    refresh_stores(ws)
    pending, held = split_still_being_written(routing, absorbable(routing))
    pairs = consolidation_pairs(routing, pending) if pending else {}
    # The same hold for a store-routed repo's announcements: "read each" sends a session to a filing
    # whose author may still be writing it, and its first committed edit there races the author's.
    filed_here = unannounced_filings(routing)
    ready_here, held_here = split_still_being_written(routing, [plan for plan, _ in filed_here])
    ready_paths = {plan.path for plan in ready_here}
    filed_here = [(plan, source) for plan, source in filed_here if plan.path in ready_paths]
    held = held + held_here
    stalled, aged = retirements_owed(routing)

    if args.json:
        payload = [
            {
                "path": str(plan.path),
                "name": plan.path.name,
                "status": plan.status,
                "updated": plan.updated,
                "consolidate_with": pairs.get(plan.path.name, []),
            }
            for plan in pending
        ]
        unread = [
            {"path": str(plan.path), "name": plan.path.name, "status": plan.status, "source_repo": source}
            for plan, source in filed_here
        ]
        retirements = [_retirement_payload(plan, stalled=True) for plan in stalled]
        retirements += [_retirement_payload(plan, stalled=False) for plan in aged]
        result = {
            "repo": routing.rel,
            "absorbable": payload,
            "not_offered_uncommitted": [str(plan.path) for plan in held],
            "filed_unread": unread,
            "retirements_owed": retirements,
        }
        print(json.dumps(result, indent=2))
        return 0

    status = _absorb_filed(args, ws, routing, pending, pairs)
    _print_held(held)
    _print_unannounced(routing, filed_here)
    _print_retirement_prompt(stalled, aged)
    return status


def _absorb_filed(
    args: argparse.Namespace,
    ws: Workspace,
    routing: Routing,
    pending: list[PlanFile],
    pairs: dict[str, list[str]],
) -> int:
    cfg = ws.config
    if not pending:
        # Silence is the point: this runs at the top of a session, and a session with nothing
        # waiting should not be told so.
        if args.verbose:
            print(f"nothing filed for {routing.rel or routing.repo_root}")
        return 0

    if not args.apply:
        return _report_absorbable(routing, pending, pairs)

    _require_own_repo(routing, cfg)
    # `write_dir`, not `repo_dir`: reaching here means `absorbable` returned plans, which it only
    # does for a repo whose route writes to `repo` — so the two are the same directory, and this
    # spelling says why the plans are going there.
    target = routing.write_dir
    wanted = set(args.only) if args.only else None
    chosen = [plan for plan in pending if wanted is None or plan.path.name in wanted]
    moved, blocked = _take_plans(chosen, target)

    for entry in moved:
        print(f"absorbed: {entry.plan.path.name} -> {entry.destination}")
    for plan in blocked:
        print(f"CONFLICT: {plan.path.name} already exists in {target}; resolve it by hand — the two")
        print(f"          cover the same topic, which is a merge, not a rename. Filed copy: {plan.path}")
    hits = _print_private_hits(ws, routing, moved)
    if moved:
        store = routing.store or cfg.store_for(routing.rel)
        print(f"\n{len(moved)} absorbed. Run this repo's quality gate, then commit here and in {store.path}.")
        # The removal command spelled out, with the paths the caller would otherwise assemble by hand
        # from basenames — the step where a store-relative spelling once reached a same-named plan in
        # this repo and committed nothing (2026-09-12). `commit_target` resolves these in the store.
        root = store.path.expanduser()
        taken = " ".join(shlex.quote(entry.plan.path.relative_to(root).as_posix()) for entry in moved)
        print(f'The store\'s removals, as one commit: plans.py commit {taken} -m "<message>"')
    landed = {entry.plan.path.name for entry in moved}
    owed = {name: related for name, related in pairs.items() if name in landed}
    if owed:
        print()
        for name, related in owed.items():
            print(f"references: {name} cites {', '.join(related)} — now both in {target}")
        _print_consolidation_note()
    return 1 if blocked or hits else 0


def _print_private_hits(ws: Workspace, routing: Routing, moved: list[MovedPlan]) -> int:
    """Says what the scan finds in the plans just taken into a repo that is published, before anything
    commits them. A filed plan was written for a private store: one that named a private repository was
    absorbed and committed without a word, and the commit had to be rewritten (2026-12-30)."""
    root = routing.repo_root
    if root is None or (routing.rel or "").split("/")[0] not in ws.config.public_root_names():
        return 0
    terms = ws.private_terms
    words = [word for word in own_repo_words(ws.config, root) if word not in terms]
    hits = 0
    for entry in moved:
        folder = attachments_of(entry.destination)
        for path in (entry.destination, *([folder] if folder.is_dir() else [])):
            for target in plain_targets(path).targets:
                for hit in scan_text(target.text, terms, words):
                    if not hits:
                        print("\nPRIVATE: this repo is published, and what was just absorbed names what it must not.")
                        print("Redact these before the commit:")
                    where = entry.destination.name if path == entry.destination else f"{folder.name}/{target.label}"
                    print(f"  {where}:{hit.line}: [{hit.term}] {hit.text[:160]}")
                    hits += 1
    return hits


def _print_retirement_prompt(stalled: list[PlanFile], aged: list[PlanFile]) -> None:
    """The trigger `plans/` never had, on the one command a session runs without being asked.

    Two groups, printed as two different requests. Naming the cost is deliberate: retiring a plan is
    a judgement procedure — triage the content by lifecycle, find a home for the rationale, write
    `## Migrated to`, fix inbound references, delete — not a command, so this is an offer to spend a
    chunk of a session on something the user did not come here for. "Retiring these two will take
    most of a session" is a different question from "shall I tidy up?", and only the first can be
    answered honestly.
    """
    if not stalled and not aged:
        return
    if stalled:
        print(f"\n{len(stalled)} plan(s) STALLED mid-retirement — step 4 done, steps 5-6 never ran:")
        for plan in stalled:
            print(f"  {plan.path.name:<52} {plan.status}  has ## Migrated to")
        print("  Finish these first: refs <file>, fix what it finds, delete, commit. Minutes, not a session.")
    if aged:
        days_owed = RETIREMENT_PROMPT_AFTER_DAYS
        print(f"\n{len(aged)} plan(s) at a terminal status for {days_owed}+ days, awaiting retirement:")
        for plan in aged[:RETIREMENT_PROMPT_ROWS]:
            days = age_in_days(plan.updated)
            since = f"{days}d" if days is not None else "?"
            print(f"  {plan.path.name:<52} {plan.status:<12} {since}")
        if len(aged) > RETIREMENT_PROMPT_ROWS:
            print(f"  … and {len(aged) - RETIREMENT_PROMPT_ROWS} more — plans.py list --status landed")
        print("  Each is a chunk of a session, not a command — see 'Retiring a plan'.")
    print("\nPut this to the user as ONE question before starting, with the cost in it, and make")
    print("'not now' a real answer. Then carry on with what the session was for.")


def _require_own_repo(routing: Routing, cfg: Config) -> None:
    """Refuse to absorb into a repo this session does not belong to.

    Reporting for another repo is a harmless question; applying is the most destructive cross-repo
    write in the tool — several files into a tree that is not yours, plus deletions from the store.
    Absorption is defined as the session that owns the repo taking them in, so there is no
    legitimate cross-repo form of it. Found by live testing after the guard shipped, 2026-08-29:
    `new` and `graduate` were covered and this, the worst of the three, was not.
    """
    if is_foreign(routing.repo_root, cfg):
        raise PlanError(
            f"absorb --apply writes into {routing.repo_root}, which is not the repo this session "
            f"belongs to ({session_repo(cfg)}).\n"
            "  Absorption is done by the session working in the repo that owns the plans, so the\n"
            "  additions and the store's removals are committed by whoever is actually there.\n"
            "  Run it from a session inside that repo. Reporting without --apply is fine from here."
        )


def _report_absorbable(routing: Routing, pending: list[PlanFile], pairs: dict[str, list[str]]) -> int:
    print(f"{len(pending)} plan(s) filed for {routing.rel or routing.repo_root}, awaiting absorption:")
    owned = []
    for plan in pending:
        related = pairs.get(plan.path.name)
        note = f"  -> references {', '.join(related)}" if related else ""
        print(f"  {plan.path.name:<52} {plan.status}  updated {plan.updated or '?'}{note}")
        if plan.source_plan:
            owned.append((plan.path.name, plan.source_plan))
    # Printed at the moment of use rather than left for a reader to find in the frontmatter, on the
    # standing argument that a rule whose evidence the tool does not print is a rule the next run
    # re-derives differently. Not a watcher and not a staleness scan — both were refused with this,
    # because the corpus of filed plans is small and the failure is rare; what was missing was never
    # that looking is expensive, only that nobody knew there was somewhere to look.
    if owned:
        print()
        for name, source in owned:
            print(f"decision owned elsewhere: {name} -> {source}")
        print("  ^ these propose rather than report, and their source repo may have moved on. Read")
        print("    the named plan before implementing; if it is gone, plans.py archive --file <name>")
        print("    reads it back out of its own retirement commit.")
    if pairs:
        _print_consolidation_note()
    print("\nThe session that merges and pushes takes them in at the end of its batch, without asking;")
    print("one in a worktree takes only the plan it was started for (--only).")
    print("absorb them with --apply; each moves into this repo's plans/ and leaves the store.")
    print("Commit both: this repo (the additions) and the store (the removals). The removals are")
    print("one commit — `plans.py commit <path> <path> ... -m '<message>'` takes the whole set.")
    return 0


def _print_consolidation_note() -> None:
    """State the reference, never a cause, said once rather than per pair.

    A pairing is a citation and nothing more. It can mean two halves of one topic, split because a
    harvest found the store dirty and had to add a file rather than edit one another session might
    be holding — the case absorption exists to reconcile. It far more often means the two are simply
    related, and the newer plan usually says so in its own words. Measured across two absorptions,
    2026-08-29 and 2026-08-30: seven of twelve pairings were deliberate separations.

    So this prints what is known and stops. Asserting the cause is what makes an agent act on the
    common case, and the error is asymmetric: a missed genuine split costs one duplicated topic
    somebody notices later, while a wrong merge destroys a separation someone reasoned about in
    writing, taking the reasoning with it.
    """
    print("\nA reference is not by itself a reason to merge. Read both: two halves of one topic")
    print("(a store that was dirty when the second was written) get merged, keeping the name that")
    print("describes the merged subject; plans that merely cite each other stay apart, and often")
    print("say so in their own words. Nothing re-surfaces a genuine pair once absorbed.")


class MovedPlan(NamedTuple):
    """A plan and where it now is."""

    plan: PlanFile
    destination: Path


class TakenPlans(NamedTuple):
    """The outcome of absorbing a batch: what moved, and what a name collision held back."""

    moved: list[MovedPlan]
    blocked: list[PlanFile]


def _take_plans(chosen: list[PlanFile], target: Path) -> TakenPlans:
    """Move each plan into the target directory, skipping any whose name is already taken.

    A collision is never renamed around: two plans sharing a name is the moment a merge is wanted,
    and a silent rename hides exactly that.

    `repo:` is dropped on the way in. It exists because a plan in the store mirror has no directory
    naming its origin, and absorption gives it one back, so keeping the key leaves a second and
    redundant answer to a question the location now answers — the same argument the skill makes
    against marking in-transit plans at all.
    """
    moved: list[MovedPlan] = []
    blocked: list[PlanFile] = []
    for plan in chosen:
        destination = target / plan.path.name
        # The plan's own attachments travel with it, and a directory already sitting where they
        # would land blocks the absorption exactly as a name collision does — both mean two things
        # claim one name, which is a question for a person rather than a rename to make silently.
        if destination.exists() or attachments_landing_taken(plan.path, target):
            blocked.append(plan)
            continue
        target.mkdir(parents=True, exist_ok=True)
        text = strip_frontmatter_key(plan_text(plan.path), "repo")
        destination.write_text(text, encoding="utf-8", newline="\n")
        move_attachments(plan.path, target)
        plan.path.unlink()
        moved.append(MovedPlan(plan, destination))
    return TakenPlans(moved, blocked)


def _refuse_another_repos_plan(plan: PlanFile, routing: Routing) -> None:
    """A plan inside one repo's `plans/`, moved with `--path` naming another (cwd by default), used to
    be moved into the *other* repo's store mirror and stamped with its identity, with no warning.
    Confirmed 2026-11-08. Refusing and naming both is the least surprising answer, chosen by the user
    2026-11-29 over deriving the repo from the file. A store mirror is a git repository too, so only a
    repo's own `plans/` is compared."""
    owner = repo_root_of(plan.path.parent) if plan.path.parent.name == "plans" else None
    if owner is None or routing.repo_root is None or owner.resolve() == routing.repo_root.resolve():
        return
    raise PlanError(
        f"{plan.path} belongs to {owner}, but --path resolves to {routing.repo_root}. "
        f"Run it with --path {owner} to move that repo's plan."
    )


def cmd_move(args: argparse.Namespace, ws: Workspace) -> int:
    cfg = ws.config
    routing = ws.require_routable()
    plan = locate(cfg, routing, args.file)
    _refuse_another_repos_plan(plan, routing)
    target = routing.dir_for(args.to)
    if target is None:
        raise PlanError(f"this repo has no {args.to!r} directory: {routing.reason or 'not resolvable'}")
    destination = target / plan.path.name
    # The no-op check comes first: a plan already in the target *is* its destination, so the
    # exists() refusal below would otherwise fire on it and report a no-op as an error.
    if plan.path.parent.resolve() == target.resolve():
        print(f"unchanged: {plan.path} is already in {args.to}")
        return 0
    if destination.exists():
        raise PlanError(f"{destination} already exists")

    text = plan_text(plan.path)
    if args.to == "store":
        routing.require_store_write()
    if args.to == "store" and "repo" not in parse_frontmatter(text):
        text = with_repo_field(text, routing.identity or routing.rel or "")
    if args.to == "repo":
        # The other half of the round trip. Without it the key is added going out and never removed
        # coming back, so a repo-held plan carries a field the skill defines as meaning "in the
        # store" — drift that no single command performs, which is why it survived unnoticed.
        text = strip_frontmatter_key(text, "repo")
    target.mkdir(parents=True, exist_ok=True)
    destination.write_text(text, encoding="utf-8", newline="\n")
    carried = move_attachments(plan.path, target)
    plan.path.unlink()
    print(f"moved:   {plan.path}")
    print(f"to:      {destination}")
    if carried:
        print(f"with:    {carried}  (its attachments, moved with it)")
    if args.to == "store" and (linked := record_link(routing)):
        print(linked)
    if plan.where == "repo":
        print("note:    stage the deletion in the repo (git rm / git add -u on that path) and commit it")
    return 0


def cmd_rename(args: argparse.Namespace, ws: Workspace) -> int:
    """Give a plan a new topic, taking everything that is keyed on its old filename with it.

    A rename looks like `git mv` and is not, because three other things are named after the stem and
    none of them is visible from the file being moved:

    - its committed attachments, in a directory beside it named for the stem;
    - its local attachments, in `<store>/_attachments/<rel>/<stem>/`, which git never sees, so
      nothing would ever report them as broken;
    - every plan that cites it by filename, which is how the convention asks plans to reference each
      other in the first place.

    Done by hand, the first two are silently orphaned — the plan's own `## Attachments` rows go on
    naming files that are no longer where the rows say. This moves all of it and reports the third,
    which is a judgement call rather than a substitution (see `--update-refs`).
    """
    cfg = ws.config
    routing = ws.require_routable()
    plan = locate(cfg, routing, args.file)
    if not TOPIC_RE.match(args.topic):
        raise PlanError(f"topic {args.topic!r} must be kebab-case: lowercase letters, digits and single hyphens")

    old = plan.path
    stamp = old.stem[:10] if re.match(r"^\d{4}-\d{2}-\d{2}-", old.stem) else today()
    new = old.parent / f"{stamp}-{args.topic}.md"
    if new == old:
        raise PlanError(f"{old.name} already has that topic")
    if new.exists():
        raise PlanError(f"{new} already exists — two plans cannot claim one name; pick another topic")

    repo = repo_root_for(old)
    moved = rename_plan(cfg, routing, plan, new, repo)
    print(f"renamed:   {old.name}")
    print(f"to:        {new.name}")
    for _, destination, label in moved[1:]:
        print(f"with:      {display_path(destination)}  ({label}, moved with it)")
    _report_citations(rename_citations(cfg, routing, old.name), old.name, new.name, rewrite=args.update_refs)

    if args.commit and repo is not None:
        label = commit_label(cfg, repo, new)
        paths = [source for source, _, _ in moved] + [destination for _, destination, _ in moved]
        inside = [path for path in paths if _under(repo, path)]
        sha = commit_paths(repo, inside, f"{label}: rename {plan_topic(old)} to {args.topic}")
        print(f"\ncommitted: {sha[:12]} in {repo}")
        _report_after_commit(cfg, repo, [new])
    elif args.commit:
        print("\nnot committed: this plan is not inside a git repository")
    else:
        # Both names: the old one carries the deletion `git mv` staged. Naming only the new one left
        # both files in HEAD, under a subject that called the rename an addition (2026-12-09).
        print(f"\ncommit:    plans.py commit {old} {new} --body '<why the new name>'")
        print("           (or re-run with --commit next time)")
    return 0


def rename_plan(
    cfg: Config, routing: Routing, plan: PlanFile, new: Path, repo: Path | None
) -> list[tuple[Path, Path, str]]:
    """Move the plan and everything keyed on its stem, refusing before the first move if any lands
    on something that exists. All the collisions are checked up front: a rename that moved the plan
    and then found its attachments blocked would leave the two halves under different names."""
    old = plan.path
    moved: list[tuple[Path, Path, str]] = [(old, new, "the plan")]
    candidates = [("committed attachments", attachments_of(old), attachments_of(new))]
    if (place := _attachment_place(cfg, routing, plan)) is not None:
        local = ("local attachments", cfg.attachments_dir(*place, old.stem), cfg.attachments_dir(*place, new.stem))
        candidates.append(local)
    for label, source, landing in candidates:
        if not source.is_dir():
            continue
        if landing.exists():
            raise PlanError(f"{landing} already exists — this plan's {label} have nowhere to land")
        moved.append((source, landing, label))

    for source, destination, _ in moved:
        # `git mv` where git is holding the path, so the rename is staged rather than left as a
        # delete the index has not heard about; a plain rename everywhere else, which covers an
        # untracked plan written this session and the local attachments area git never sees.
        if (
            repo is not None
            and head_blob(repo, source) is not None
            and git(["mv", "--", str(source), str(destination)], repo) is not None
        ):
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        source.rename(destination)
    return moved


def _report_citations(citations: list[Path], old: str, new: str, *, rewrite: bool) -> None:
    """What still names the old filename, and either repoint it or say why that is your call."""
    if not citations:
        return
    if not rewrite:
        print(f"\n{len(citations)} file(s) still cite {old}:")
        for path in citations:
            print(f"  {path}")
        print("\n  --update-refs rewrites the filename in each. It is not automatic because a")
        print("  reference is sometimes better reworded than repointed — and because some of these")
        print("  may be prose about the plan rather than a link to it.")
        return
    for path in citations:
        path.write_text(plan_text(path).replace(old, new), encoding="utf-8", newline="\n")
        print(f"repointed: {path}")
    print(f"\n{len(citations)} file(s) now cite {new}. Read them: a citation that quoted a section")
    print("title still points at the old wording, which a filename substitution cannot fix.")


def _under(repo: Path, path: Path) -> bool:
    """Whether a path belongs to this repository's working tree — a local attachment does not."""
    try:
        path.resolve().relative_to(repo.resolve())
    except ValueError:
        return False
    return ATTACHMENTS_DIR not in path.parts


def rename_citations(cfg: Config, routing: Routing, name: str) -> list[Path]:
    """Files naming this plan, in the places a rename may legitimately touch.

    The session's own repo and the store directories it reads — deliberately not every repo on the
    machine, which is the boundary every other command here draws: a citation in a tree this session
    does not own is that repo's to fix, and rewriting it would be a silent foreign commit.
    """
    found: list[Path] = []
    if routing.repo_root is not None:
        listed = git(["grep", "-l", "-F", "--untracked", "--", name], routing.repo_root) or ""
        found.extend(routing.repo_root / line for line in listed.splitlines() if line)
    for _, directory in visible_dirs(cfg, routing):
        if not directory.is_dir():
            continue
        for path in sorted(directory.rglob("*.md")):
            if path not in found and name in plan_text(path, strict=False):
                found.append(path)
    return [path for path in found if path.name != name]


# --------------------------------------------------------------------------------------------
# attachments
#
# A plan's evidence — another agent's investigation, a failing run's log, a screenshot — arrives in
# `~/Downloads`, a scratch directory or a harness transcript that expires, and a plan citing one of
# those describes a file that stops existing while the sentence naming it still reads as true. So
# the file is copied somewhere stable and the plan records what it got, in one of two places: beside
# the plan and committed with it, or in the store's `_attachments/` area, which git never sees.
#
# Size chooses between them because it is the half a script can judge; `--commit` and `--local` are
# there because what a file is *for* is the half only the agent can. A local copy is the only copy,
# and `attach` says so rather than pretending otherwise — the durable-destination question belongs
# to the store's own durability plan, where it gets answered once for everything.


class Attached(NamedTuple):
    """One file that was copied in, and where it landed."""

    name: str
    destination: Path
    committed: bool
    size: int
    digest: str  # local only: git already answers this for anything committed


def human_size(size: int) -> str:
    """A size a reader can judge at a glance. Exact bytes are what the digest is for."""
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.0f} KB"
    return f"{size / (1024 * 1024):.1f} MB"


def file_digest(path: Path) -> str:
    """sha256, read in blocks — an attachment can be a multi-gigabyte dump.

    Recorded for a local attachment only, and it is what lets a later reader tell the cited file
    from a different file that happens to share its name. A committed attachment needs none: git
    hashes it already, and the plan and the file are in one history.
    """
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def display_path(path: Path) -> str:
    """`~/plans/...` rather than an absolute path carrying the account name.

    Written into plan files, which are committed and sometimes published, so the home directory is
    collapsed for the same reason the source path is never recorded at all.
    """
    try:
        return f"~/{path.relative_to(Path.home()).as_posix()}"
    except ValueError:
        return path.as_posix()


def exclude_attachments(store: Path) -> None:
    """Keep the attachments area out of the store's git, per clone rather than in its history.

    `.git/info/exclude` and deliberately not a committed `.gitignore`: the directory is machine-
    local by construction, so a rule about it in the store's history would describe a path no clone
    of that store will ever have. Idempotent, and silent on a store that is not a git repository —
    `doctor` is what reports that, and an attachment is still written.
    """
    location = git(["rev-parse", "--git-path", "info/exclude"], store)
    if not location:
        return
    path = Path(location)
    if not path.is_absolute():
        path = store / path
    entry = f"{ATTACHMENTS_DIR}/"
    existing = path.read_text(encoding="utf-8") if path.is_file() else ""
    if entry in existing.split():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    prefix = "" if not existing or existing.endswith("\n") else "\n"
    path.write_text(f"{existing}{prefix}{entry}\n", encoding="utf-8", newline="\n")


def attachment_row(entry: Attached) -> str:
    """One line in the plan's `## Attachments` section.

    Never the source path. Independence from where the file came from is the whole point of copying
    it, and a source path can carry a client directory name or an account name into a published
    repo in a line nobody reads twice.
    """
    if entry.committed:
        return f"- `{entry.name}` — committed, {human_size(entry.size)}, attached {today()}"
    return (
        f"- `{entry.name}` — local only, {human_size(entry.size)}, sha256 {entry.digest}, "
        f"attached {today()}, in {display_path(entry.destination.parent)}"
    )


def record_attachments(plan: Path, entries: list[Attached]) -> None:
    """Append the rows to the plan's `## Attachments` section, creating it if it has none.

    Written by the script rather than asked of the agent, on the same argument as `new`'s skeleton
    and `set-status`' two frontmatter lines: a format a rule has to be followed correctly to produce
    is one that drifts, and this one carries the digest that makes a local attachment verifiable.
    """
    lines = plan_text(plan).splitlines()
    rows = [attachment_row(entry) for entry in entries]
    heading = next((i for i, line in enumerate(lines) if line.strip().lower() == "## attachments"), None)
    if heading is None:
        while lines and not lines[-1].strip():
            lines.pop()
        lines += ["", "## Attachments", "", *rows]
    else:
        end = next((i for i in range(heading + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
        while end > heading + 1 and not lines[end - 1].strip():
            end -= 1
        lines[end:end] = rows
    plan.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


# The row `attachment_row` writes for a local attachment, read back for the name and the directory.
LOCAL_ROW_RE = re.compile(r"^- `(?P<name>[^`]+)` — local only, .*, in (?P<dir>\S.*?)\s*$", re.MULTILINE)


class MissingAttachment(NamedTuple):
    plan: Path
    name: str
    recorded: str  # the directory the row names, as written on the machine that attached it


def missing_local_attachments(cfg: Config, plans: Iterable[Path]) -> list[MissingAttachment]:
    """Local attachments a plan names that are not on this machine.

    `_attachments/` is kept out of git on purpose, so a plan synced from another machine can name a
    file that exists only there. Not a problem to fix here — the file is safe where it was attached —
    but a plan citing evidence a reader cannot open should say so rather than dangle silently.
    """
    found: list[MissingAttachment] = []
    for plan in plans:
        try:
            text = plan_text(plan, strict=False)
        except (OSError, UnicodeDecodeError):
            continue
        found.extend(
            MissingAttachment(plan, row["name"], row["dir"])
            for row in LOCAL_ROW_RE.finditer(text)
            if not _attachment_present(cfg, plan, row["name"], row["dir"])
        )
    return found


def _attachment_present(cfg: Config, plan: Path, name: str, recorded: str) -> bool:
    """At the directory the row names, or anywhere in a store's attachments area under the plan's stem.

    The second look covers a store kept at a different path on this machine, which leaves the row's
    `~/plans/...` pointing at nothing while the file is where this machine's store keeps it.
    """
    if (Path(recorded).expanduser() / name).is_file():
        return True
    for store in cfg.stores():
        area = store.path.expanduser() / ATTACHMENTS_DIR
        if area.is_dir() and any((directory / name).is_file() for directory in area.rglob(plan.stem)):
            return True
    return False


def store_plan_files(store: Store) -> list[Path]:
    """Plan files held in a store — never a file attached to one, which is counted separately."""
    if not store.path.is_dir():
        return []
    return [
        path
        for path in store.path.rglob("*.md")
        if path.name != "README.md" and ATTACHMENTS_DIR not in path.relative_to(store.path).parts
    ]


def store_attachments(store: Store) -> list[Path]:
    """Local-only attachments held in a store. These are in no git history, here or anywhere."""
    area = store.path / ATTACHMENTS_DIR
    return [path for path in area.rglob("*") if path.is_file()] if area.is_dir() else []


def attachments_of(plan: Path) -> Path:
    """Where a plan's committed attachments sit: a directory beside it, named for its own stem."""
    return plan.parent / plan.stem


def attachments_landing_taken(plan: Path, target: Path) -> bool:
    """Whether moving this plan to `target` would land its attachments on an existing directory."""
    return attachments_of(plan).is_dir() and (target / plan.stem).exists()


def move_attachments(plan: Path, target: Path) -> Path | None:
    """Carry a plan's committed attachments to wherever the plan itself just went.

    Every command that relocates a plan calls this, because the alternative is silent: the markdown
    moves, the directory stays behind, and the plan's own rows then name files that are no longer
    beside it. Returns None when the plan has none, which is the ordinary case.
    """
    source = attachments_of(plan)
    if not source.is_dir():
        return None
    destination = target / plan.stem
    if destination.exists():
        raise PlanError(f"{destination} already exists — merge the two by hand, then move the plan")
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(source), str(destination))
    return destination


def attachments_held(cfg: Config, routing: Routing, name: str) -> dict[str, list[Path]]:
    """What a plan has attached, by destination — the half of a retirement nothing else reports.

    Asked at `refs`, which is the command the retirement procedure runs before deleting anything.
    The committed half goes with the plan and stays in the history `archive` reads; the local half
    is in no history at all, so it is a decision to put to the user rather than a file to delete
    along the way.
    """
    stem = Path(name).stem
    committed = [
        directory / stem
        for where in ("repo", "store")
        if (directory := routing.dir_for(where)) is not None and (directory / stem).is_dir()
    ]
    unscoped = cfg.attachments_dir(cfg.store, None, stem)
    local = cfg.attachments_dir(routing.store, routing.folder, stem) if routing.store else unscoped
    return {
        "committed": sorted({path for root in committed for path in root.rglob("*") if path.is_file()}),
        "local": sorted(
            {path for root in {local, unscoped} if root.is_dir() for path in root.rglob("*") if path.is_file()}
        ),
    }


def _print_attachments_held(held: dict[str, list[Path]]) -> None:
    if held["committed"]:
        print(f"\n{len(held['committed'])} committed attachment(s), deleted with the plan and kept in its history:")
        for path in held["committed"]:
            print(f"  {path}")
    if not held["local"]:
        return
    print(f"\n{len(held['local'])} local attachment(s) — in no git history, so deleting one is final:")
    for path in held["local"]:
        print(f"  {path}")
    print("  Retirement does not touch these. Ask before deleting them, and say where they are if")
    print("  they are worth keeping: nothing else on the machine records that they existed.")


def with_attachments(plans: list[Path]) -> list[Path]:
    """Each plan, plus the files in its own attachment directory — the set one commit should carry.

    This is not the whole-directory form `commit` refuses. That one was refused because a directory
    argument makes it easy to sweep a file this session never touched; a plan's attachment directory
    is named for the plan and holds nothing else, so naming the plan cannot pull in somebody else's
    change. A retirement is the case that needs the git question: the directory is gone by then, so
    the deletions it owes are read from the index rather than from the filesystem.
    """
    found: list[Path] = []
    for plan in plans:
        found.append(plan)
        directory = attachments_of(plan)
        if directory.is_dir():
            found.extend(sorted(path for path in directory.rglob("*") if path.is_file()))
            continue
        repo = repo_root_for(plan)
        if repo is None:
            continue
        listed = git(["ls-files", "--", directory.relative_to(repo).as_posix()], repo)
        found.extend(repo / line for line in (listed or "").splitlines() if line)
    return found


def _attachment_place(cfg: Config, routing: Routing, plan: PlanFile) -> tuple[Store, str | None] | None:
    """Which store and folder an attachment is filed under: the repository's, or the unscoped area's.

    Read from the plan's own location rather than from the route, for the same reason `where` is:
    an unscoped plan is visible from every repo, so the repo a session happens to be in says
    nothing about where that plan's evidence belongs. None when the repository has no store folder.
    """
    if plan.where == "unscoped":
        return cfg.store, None
    if routing.store is None or routing.folder is None:
        return None
    return routing.store, routing.folder


def _attachment_target(cfg: Config, routing: Routing, plan: PlanFile, *, committed: bool) -> Path:
    """The directory one plan's attachments go in, for whichever of the two destinations applies."""
    if committed:
        return plan.path.parent / plan.path.stem
    place = _attachment_place(cfg, routing, plan)
    if place is None:
        raise PlanError(
            f"{routing.repo_root} is not under projects_root ({cfg.projects_root}), so it has no "
            "store to keep a local attachment in — commit it with --commit, or move the clone under "
            "the projects root"
        )
    return cfg.attachments_dir(*place, plan.path.stem)


def attachment_sources(names: list[str]) -> list[Path]:
    """Every file named on the command line, checked before anything is copied.

    All of them up front: a run that copies two files and then refuses the third has already
    changed the plan, and the second call would collide with its own first half.
    """
    found: list[Path] = []
    for name in names:
        source = Path(name).expanduser()
        if source.is_dir():
            raise PlanError(f"{source} is a directory; attach the files themselves")
        if not source.is_file():
            raise PlanError(f"no file at {source}")
        found.append(source.resolve())
    return found


def _attach_one(cfg: Config, routing: Routing, plan: PlanFile, source: Path, *, committed: bool) -> Attached:
    """Copy one file to its destination and describe what landed."""
    target = _attachment_target(cfg, routing, plan, committed=committed)
    destination = target / source.name
    if destination.exists():
        raise PlanError(
            f"{destination} already exists — an attachment is never overwritten and never renamed "
            "around, the same answer a plan name collision gets. Rename the incoming file, or "
            "remove the one already there if it is stale."
        )
    if committed and (repo := repo_root_for(destination)) is not None:
        warn_cross_repo(repo, cfg, f"attach {source.name}")
    target.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
    if not committed and (place := _attachment_place(cfg, routing, plan)) is not None:
        exclude_attachments(place[0].path)
    return Attached(
        name=source.name,
        destination=destination,
        committed=committed,
        size=destination.stat().st_size,
        digest="" if committed else file_digest(destination),
    )


def _print_attached(plan: Path, entries: list[Attached]) -> None:
    for entry in entries:
        # A placement, not an act: "committed" read as past tense and sent a session to `git status`
        # to find the plan modified and the attachment untracked. Confirmed 2026-09-18.
        where = "to commit with the plan" if entry.committed else "local only"
        print(f"attached: {entry.name} -> {entry.destination}  ({where}, {human_size(entry.size)})")
    print(f"recorded: {plan}")
    if any(not entry.committed for entry in entries):
        print("\nNOTE: a local attachment is the only copy of that file. Nothing backs it up and")
        print("      git cannot get it back — the plan records its sha256 so a later reader can")
        print("      tell it from a different file of the same name. Keep the original until the")
        print("      plan is retired if losing it would matter.")
    if any(entry.committed for entry in entries):
        print(f"\ncommit:   plans.py commit {plan} --body '<what this evidence shows, and what it settles>'")
        print("          which takes the plan and its attachments together.")


def cmd_attach(args: argparse.Namespace, ws: Workspace) -> int:
    """Copy evidence somewhere stable and record it in the plan."""
    cfg = ws.config
    routing = ws.require_routable()
    plan = locate(cfg, routing, args.plan)
    limit = cfg.commit_limit_kb * 1024
    entries = [
        _attach_one(
            cfg,
            routing,
            plan,
            source,
            committed=args.commit or (source.stat().st_size <= limit and not args.local),
        )
        for source in attachment_sources(args.files)
    ]

    record_attachments(plan.path, entries)
    if args.json:
        payload = [
            {
                "name": entry.name,
                "path": str(entry.destination),
                "committed": entry.committed,
                "bytes": entry.size,
                "sha256": entry.digest or None,
            }
            for entry in entries
        ]
        print(json.dumps({"plan": str(plan.path), "attached": payload}, indent=2))
        return 0

    _print_attached(plan.path, entries)
    return 0


def repo_root_for(path: Path) -> Path | None:
    """The repository holding a path, which may itself no longer exist.

    Walks up to the nearest directory that does exist before asking git, because a retirement can
    remove the directory too: `git rm` prunes a parent it has just emptied, and a store mirror
    directory holding one last plan is exactly that case. Asking git from a path that is gone fails
    with an OSError on the cwd, which reads as "not a git repository" and is not one.
    """
    anchor = next((parent for parent in path.parents if parent.is_dir()), None)
    return None if anchor is None else repo_root_of(anchor)


def deleted_plan(candidate: Path) -> Path | None:
    """A plan the working tree no longer has, but `HEAD` still does — a retirement mid-flight.

    `locate` searches what exists, so the one commit the convention calls irreversible is the one it
    cannot resolve: retirement deletes the file and then has to commit that deletion. Only a *path*
    can be resolved this way. A bare filename has nothing left to search, since the file is gone from
    every directory a listing would walk, and guessing across both stores' whole histories would be a
    different and much larger command.

    Returns None for anything that is not a tracked, now-missing file, so the caller falls through to
    `locate` and its error message rather than this one's.
    """
    if candidate.name == "" or candidate.is_dir():
        return None
    repo = repo_root_for(candidate)
    if repo is None:
        return None
    resolved = candidate.resolve()
    try:
        rel = resolved.relative_to(repo.resolve()).as_posix()
    except ValueError:
        return None
    # `cat-file -e` prints nothing and exits 0 when the object exists, so the answer is `""` on a hit
    # and None on a miss — the falsy-vs-None distinction the `git` helper's docstring warns about,
    # and the reason this is not written as a truthiness test.
    return resolved if git(["cat-file", "-e", f"HEAD:{rel}"], repo) is not None else None


def absorbed_to(cfg: Config, repo: Path, missing: Path) -> tuple[Path, str] | None:
    """Where a store path went, for a file that is gone because another session absorbed it.

    `absorb --apply` copies a filed plan into the target repo's tree and deletes it from the store,
    and the two steps belong to different sessions whenever the filing session is still running.
    Confirmed 2026-09-04: a session followed the already-owned rule, appended its evidence to a plan
    in the store, and committed — between the edit and the commit another session absorbed the file,
    so the commit carried **76 deletions and 0 insertions** under a message announcing an addition.
    Establishing that the content had survived took eight minutes of reading the target repo, and
    nothing in either tool's output had said so.

    The mirror layout is what makes this answerable rather than a guess: a store path is
    `<store>/<rel>/<name>`, and `<rel>` is the repo's own path under `projects_root`, so the file's
    parent directory names exactly where to look. Returns the destination and the commit that added
    it, or None — an absent answer is the honest one for a plain retirement, where the file is gone
    because this session deleted it on purpose.
    """
    try:
        rel = missing.parent.relative_to(repo)
    except ValueError:
        return None
    destination = cfg.projects_root / rel / "plans" / missing.name
    if not destination.is_file():
        return None
    target_repo = repo_root_for(destination)
    if target_repo is None:
        return None
    added = git(
        ["log", "--diff-filter=A", "--format=%h", "-1", "--", destination.relative_to(target_repo).as_posix()],
        target_repo,
    )
    return destination, (added or "").strip()


def commit_target(cfg: Config, name: str) -> Path | None:
    """The file a `commit` argument names: as given, then under each store — never by basename.

    **A store-relative path is what an absorption hands its caller**, since `absorb` names the store
    and the plans it took from it, and the removal it leaves belongs to the store. Confirmed
    2026-09-12 from a `power-user-linux-setup` session: that spelling was not a file relative to the
    session's repo, so it fell through to `locate`, which matched the absorbed copy's basename in
    that repo — and `commit` printed `committed: 075f98407862` there, an empty commit in the wrong
    repository, with the store's deletion still uncommitted. The caller then reached for a raw
    `git -C <store> commit`, because the sanctioned command had appeared to succeed.

    Both forms of each location are tried — the file, and a deletion `HEAD` still holds — because
    the removal an absorption leaves is the latter. An absolute path never reaches the store loop.
    """
    candidate = Path(name).expanduser()
    if candidate.is_file():
        return candidate.resolve()
    gone = deleted_plan(candidate)
    if gone is not None or candidate.is_absolute():
        return gone
    for store in cfg.stores():
        under = store.path.expanduser() / candidate
        if under.is_file():
            return under.resolve()
        gone = deleted_plan(under)
        if gone is not None:
            return gone
    return None


def _commit_argument(cfg: Config, routing: Routing, name: str) -> Path:
    """One `commit` argument resolved: a path where it points, and a bare filename by search.

    A path first, and a bare filename only as a fallback. The plan most in need of this command is
    one just filed *for another repo*, which lives in that repo's store mirror — somewhere `locate`
    deliberately cannot see, since it searches what this session reads. `new --for` prints the
    path, so taking it is both the natural flow and the one that works across the store.
    """
    found = commit_target(cfg, name)
    if found is not None:
        return found
    if len(Path(name).parts) > 1:
        # A separator makes the argument a location, and a location that resolves nowhere is an error.
        # Falling through to `locate` here is what committed an absorption's removal as an empty commit
        # in the wrong repository — see `commit_target`.
        searched = ", ".join(str(store.path.expanduser()) for store in cfg.stores())
        raise PlanError(
            f"no plan at {name!r} — not under the working directory, not under any store ({searched}), "
            "and not a deletion either one's HEAD still holds.\n"
            "  A path is resolved where it points, never by its basename; pass a bare filename to search."
        )
    return locate(cfg, routing, name).path


def head_blob(repo: Path, path: Path) -> str | None:
    """A file's content as `HEAD` has it, or None when `HEAD` does not have it at all.

    The `git` helper's falsy-versus-None distinction matters here in the ordinary case rather than
    the exotic one: an empty tracked file and an untracked one are both falsy, and the whole
    classification below turns on which of them this is.
    """
    try:
        rel = path.resolve().relative_to(repo.resolve()).as_posix()
    except ValueError:
        return None
    return git(["show", f"HEAD:{rel}"], repo)


def plan_title(text: str) -> str:
    """The plan's own first `# ` heading — the sentence a human already wrote for it.

    A leading article is lowercased, and nothing else is. A heading is written as a heading and
    capitalised; a subject in this corpus is not ("agent-skills: a skill for writing stubs…"), so a
    title dropped in verbatim reads in a different voice from every line around it in `git log`.
    Restricted to `A`/`An`/`The` on purpose — a blanket lowercase would maim a title opening with a
    proper noun or an acronym, which is the commoner case by far.
    """
    for line in text.splitlines():
        if line.startswith("# "):
            title = line[2:].strip()
            first, _, rest = title.partition(" ")
            return f"{first.lower()} {rest}" if first in ("A", "An", "The") and rest else title
    return ""


def plan_topic(path: Path) -> str:
    """The filename with its date prefix removed: `2026-09-13-visual-assets` -> `visual-assets`.

    The slug rather than a prettified form, because that is how sessions already cite a plan to each
    other and it is what a later `git log --grep` is typed with.
    """
    stem = path.stem
    return stem[11:] if re.match(r"^\d{4}-\d{2}-\d{2}-", stem) else stem


def migrated_destinations(text: str) -> list[str]:
    """What a plan's `## Migrated to` section names, for a retirement's subject line.

    Backticked paths first, since step 4 of the retirement procedure writes them that way; a bullet
    without one falls back to its leading words. Returns [] for a plan with no such section, which
    is what separates a retirement from a plain removal.
    """
    lines = text.splitlines()
    start = next((index for index, line in enumerate(lines) if MIGRATED_RE.match(line)), None)
    if start is None:
        return []
    found = [_bullet_destination(body) for body in _section_bullets(lines[start + 1 :])]
    return [name for name in found if name]


def _section_bullets(lines: list[str]) -> list[str]:
    """Each top-level bullet of a section, joined with its indented continuation lines.

    dprint wraps at 100, so a destination often sits on a bullet's second line. Reading the first
    physical line alone took a bold label or a prose fragment instead, as three repos' retirement
    subjects showed in September 2026.
    """
    bullets: list[str] = []
    open_bullet = False
    for line in lines:
        if line.startswith("#"):
            break
        if re.match(r"[-*] ", line):
            bullets.append(line[2:].strip())
            open_bullet = True
        elif open_bullet and line[:1] == " " and line.strip():
            bullets[-1] += " " + line.strip()
        elif line.strip():
            # A paragraph at the margin closes the bullet before it, so prose after a list is not
            # read as part of its last item.
            open_bullet = False
    return bullets


# A backticked span that names a file: it holds a directory separator, or ends in an extension.
_PATHLIKE_RE = re.compile(r"/|\.[A-Za-z0-9]{1,8}$")
_BOLD_LABEL_RE = re.compile(r"^(\*\*|__)(.+?)\1")


def _bullet_destination(body: str) -> str:
    """The one name a `## Migrated to` bullet contributes to the subject.

    In order: the first backticked span that looks like a path, since that is the destination the
    retirement procedure writes; else a leading bold label, which is the author's name for the item;
    else the first backticked span; else the words before an em dash or a colon. A bullet that merely
    mentions a command or term before its path no longer contributes the term.
    """
    spans = re.findall(r"`([^`]+)`", body)
    pathlike = next((span for span in spans if _PATHLIKE_RE.search(span.strip())), None)
    label = _BOLD_LABEL_RE.match(body)
    if pathlike:
        name = pathlike
    elif label:
        name = label.group(2)
    elif spans:
        name = spans[0]
    else:
        name = re.split(r" — |: ", body, maxsplit=1)[0]
    return re.sub(r"\*\*|__|`", "", name).strip(" _:")


def absorbed_from(cfg: Config, repo: Path, added: Path) -> Path | None:
    """The store path an added plan came out of, when this addition is the far half of an absorption.

    The mirror of `absorbed_to`, and answerable for the same reason: the store path is
    `<store>/<folder>/<name>`, where `<folder>` is the one routing resolves for that repository —
    from the link table, else its path under `projects_root` — so an addition in `<repo>/plans/` has
    exactly one place it could have been absorbed from. Both halves of the store's state count — the
    file still sitting there (the move not yet committed on that side) and one `HEAD` still holds
    (the removal already staged) — because `absorb --apply` and the two commits it owes are
    routinely three different moments.
    """
    store_dir = resolve(added.resolve().parent.parent, cfg).store_dir
    if store_dir is None:
        return None
    source = store_dir / added.name
    if source.is_file():
        return source
    return deleted_plan(source)


class Change(NamedTuple):
    """What git will record for one path, as far as it can be read rather than guessed.

    `kind` is the transition; `detail` carries whatever that kind needs for a subject line — a
    title, a destination repo, the new status. Everything here is read from `HEAD` and the working
    tree, never from the plan's own frontmatter alone: an absorption is an addition on one side and
    a deletion on the other, and a frontmatter-only reading cannot tell which side it is on. That
    mistake has been made in this corpus — see `absorbed_to`.
    """

    path: Path
    kind: str
    detail: str

    @property
    def topic(self) -> str:
        return plan_topic(self.path)


def classify_change(cfg: Config, repo: Path, path: Path) -> Change:
    """One path's transition, read from `HEAD` against the working tree."""
    before = head_blob(repo, path)
    after = path.read_text(encoding="utf-8") if path.is_file() else None

    if after is None:
        text = before or ""
        gone = absorbed_to(cfg, repo, path)
        if gone is not None:
            destination, _ = gone
            owner = repo_root_for(destination)
            return Change(path, "absorbed-out", owner.name if owner else destination.parent.name)
        destinations = migrated_destinations(text)
        if destinations:
            named = ", ".join(destinations[:2])
            more = f" and {len(destinations) - 2} more" if len(destinations) > 2 else ""
            return Change(path, "retired", f"{named}{more}")
        return Change(path, "removed", "")

    if before is None:
        source = absorbed_from(cfg, repo, path)
        if source is not None:
            return Change(path, "absorbed-in", "")
        return Change(path, "added", plan_title(after) or plan_topic(path))

    was = parse_frontmatter(before).get("status", "")
    now = parse_frontmatter(after).get("status", "")
    if was != now and now:
        return Change(path, "status", now)
    return Change(path, "edited", _edit_detail(before, after))


def _edit_detail(before: str, after: str) -> str:
    """What an edit did, in the terms this convention already counts: tags, then sections.

    Deliberately narrow. A tag appearing or disappearing is a real event in this vocabulary — a
    question answered, a decision recorded — and a new `##` section is a structural change anyone
    can check. Anything else an edit might be is prose, which no diff reading can summarise
    honestly, so this returns "" and `commit` asks the author for the reason instead.
    """
    was = count_tags(before)
    now = count_tags(after)
    opened = [f"{count} {name}" for name, count in sorted((now - was).items())]
    closed = [f"{count} {name}" for name, count in sorted((was - now).items())]
    parts: list[str] = []
    if opened:
        parts.append(f"opens {', '.join(opened)}")
    if closed:
        parts.append(f"closes {', '.join(closed)}")
    if parts:
        return " and ".join(parts)

    had = set(_sections(before))
    fresh = [head for head in _sections(after) if head not in had]
    if fresh:
        return f"adds {', '.join(_unstamped(head.removeprefix('## ')) for head in fresh[:2])}"
    return ""


_STAMP_VERB = r"(?:added|updated?|fixed|amended)"
_STAMP_DATE = r"\d{4}-\d{2}-\d{2}"
_STAMP_CLOSE = f"[:{chr(0x2014)}{chr(0x2013)}]"  # colon, em dash, en dash
# A verb and/or a date closed by a colon or dash, or a date (optionally after a verb) and a space.
# A bare verb needs its colon: "Fixed point iteration" is a heading, not a stamp.
HEADING_STAMP_RE = re.compile(
    rf"^(?:{_STAMP_VERB}\s+{_STAMP_DATE}|{_STAMP_VERB}|{_STAMP_DATE})\s*{_STAMP_CLOSE}\s*"
    rf"|^(?:{_STAMP_VERB}\s+)?{_STAMP_DATE}\s+",
    re.IGNORECASE,
)


def _unstamped(heading: str) -> str:
    """A section heading without the "Added 2026-09-26:" an addition to a plan is headed with.

    The subject already says `adds`, and the commit already has a date. Kept, it read `adds Added
    2026-09-26: rebuilding the venv…` — the first subject this derivation produced for a session
    outside the authoring repo, 2026-09-26, and the convention makes it recur rather than a one-off.
    """
    return HEADING_STAMP_RE.sub("", heading, count=1) or heading


def _sections(text: str) -> list[str]:
    """The `## ` headings of a plan, in order."""
    return [line.strip() for line in text.splitlines() if line.startswith("## ")]


def _joined(topics: list[str], limit: int = 3) -> str:
    """`a, b and c`, collapsing a longer list to a count rather than a wall of slugs."""
    if len(topics) <= limit:
        return topics[0] if len(topics) == 1 else f"{', '.join(topics[:-1])} and {topics[-1]}"
    return f"{', '.join(topics[:limit])} and {len(topics) - limit} more"


# How one transition reads as a subject, for a single path and for a set of the same kind. `{n}` is
# the count, `{topics}` the joined slugs, `{detail}` whatever `classify_change` attached.
SUBJECTS: dict[str, tuple[str, str]] = {
    "added": ("{detail}", "file {topics}"),
    "absorbed-in": ("absorb {topics} out of the store", "absorb {n} plans out of the store"),
    "absorbed-out": ("absorbed into {detail}, removed from the store", "absorbed into their repos, {n} removed here"),
    "retired": ("retire {topics}, migrated to {detail}", "retire {n} plans, each migrated first"),
    "removed": ("remove {topics}", "remove {n} plans"),
    "status": ("{topics} is now {detail}", "{n} plans are now {detail}"),
    "edited": ("{topics} {detail}", "{topics}: {detail}"),
    "renamed": ("rename {detail} to {topics}", "rename {n} plans"),
}


def derive_subject(label: str, changes: list[Change]) -> str | None:
    """`<repo>: <what git will record>`, or None when only prose can say what happened.

    Refusing is the point of the return type. The old default — the filename stem — was overridden
    by 369 of 403 measured calls (2026-09-22) because a date-prefixed slug describes nothing, and a
    default nobody takes is worse than no default: it is a wrong message one forgotten flag away. So
    this answers only where the answer is read rather than guessed, and `commit` asks for a reason
    in the one case that is neither — an edit whose diff is prose.
    """
    kinds = {change.kind for change in changes}
    if len(kinds) > 1:
        return None
    kind = kinds.pop()
    single, several = SUBJECTS[kind]
    details = {change.detail for change in changes}
    if len(changes) > 1 and len(details) > 1 and kind in ("status", "edited"):
        return None
    if kind == "edited" and not changes[0].detail:
        return None
    template = single if len(changes) == 1 else several
    # One topic listed once, however many store mirrors hold a plan by that name: the same addition
    # to two repos' copies of one plan read `<topic> and <topic>: adds …` (2026-09-26).
    topics = list(dict.fromkeys(change.topic for change in changes))
    body = template.format(n=len(changes), topics=_joined(topics), detail=changes[0].detail)
    return f"{label}: {body}"


def compose_message(label: str, changes: list[Change], body: str | None) -> str | None:
    """The derived subject with `--body` under it — or None when no subject can be derived.

    **`--body` is the body and only ever the body.** An earlier version let it become the subject
    too when nothing could be derived, on the reasoning that the reason is then the only thing
    anyone can say. That was wrong for a reason worth keeping: in exactly that case it and `-m`
    produced the same commit apart from the `<label>: ` prefix, so two flags converged on one
    behaviour and the meaning of one of them depended on the diff. Measured 2026-09-22: the
    underivable case is **153 of 1,643 plan commits, 9%** — one in eleven, far too common for a flag
    to change meaning on it.

    So each flag has one meaning: `--body` is a body, `-m` is the whole message verbatim. Where no
    subject can be derived the command has nothing to offer but the label, and it hands that over in
    the refusal rather than applying it — `-m` never rewrites what the author typed.

    [DECISION: the flag was called `--why` until 2026-09-22, and the rename is the fix its own
    documentation kept describing. Three prompts had to explain that "why" meant a commit body
    rather than a clause, which is a name arguing with its help text; `--body` sits beside
    `--message` so the pair reads as commit anatomy, and matches `gh pr create --body`. Not
    `--commit-body`: the subcommand is already `commit`.]
    """
    derived = derive_subject(label, changes)
    if derived is None:
        return None
    return f"{derived}\n\n{body}" if body else derived


def cmd_commit(args: argparse.Namespace, ws: Workspace) -> int:
    """Commit these plans on their own, which is the step sessions were doing by hand 142 times.

    Measured across the transcript store 2026-09-01: 142 calls in 23 sessions ran some form of
    `git -C <store> add … && git -C <store> commit …`, copied from what `new --for` printed. It is
    the densest single-shape repetition on this machine, and it is the one step where getting it
    wrong is silent — a correct diff under a message about someone else's change.

    **Several files are one commit, since 2026-09-09**, because an absorption's natural unit is
    every plan that left one mirror and the one-file signature turned that into N commits with N
    messages for one logical change. A whole-directory form was considered and refused with it: a
    directory argument makes it easy to sweep a file this session never touched, which is the class
    of mistake naming paths prevents by construction, and the store has held another session's
    staged deletions at exactly the moment one of these commits was made.
    """
    cfg = ws.config
    # The store itself is no project and has no route, and what lies in it is committed from it too.
    in_store = ws.routing.repo_root is not None and is_store(cfg, ws.routing.repo_root)
    routing = ws.routing if in_store else ws.require_routable()

    named = [_commit_argument(cfg, routing, name) for name in args.file]

    # A plan's attachments ride with it, and are counted separately below: they are part of the one
    # change being committed, not a second plan that would demand a message describing a set.
    targets = with_attachments(named)
    repo = one_repository(targets)

    # The subject is read from what git will record, never guessed from the plan's own frontmatter,
    # and `-m` still overrides it whole. A set is no longer refused outright: the old refusal was
    # right about a *guessed* message and wrong about an enumerated one — "absorb 4 plans out of the
    # store" describes an absorption exactly — so what refuses now is a set whose paths are doing
    # different things, which is the case no single sentence covers.
    label = commit_label(cfg, repo, named[0])
    changes = merge_rename(repo, [classify_change(cfg, repo, path) for path in named])
    message = args.message or compose_message(label, changes, args.body)
    if message is None:
        raise PlanError(_undeducible(label, changes))
    # `all`, not the first path. One store commit can legitimately name a plan in transit and an
    # unscoped plan whose only record this is, and reading the exemption off `named[0]` would let
    # argument order decide whether the permanent one gets a reason.
    in_transit = all(is_in_transit(cfg, repo, path) for path in named)
    if not args.message and not args.body and not in_transit:
        raise PlanError(_body_expected(message, changes))

    refuse_what_no_push_takes(ws, repo, targets, message)
    commit = commit_paths(repo, targets, message)
    subject, _, body = message.partition("\n\n")
    print(f"committed: {commit[:12]} in {repo}")
    print(f"message:   {subject}")
    if body:
        print(f"body:      {body.splitlines()[0]}")
    if not args.message:
        print(f"derived:   from {_kinds_phrase(changes)} — -m replaces it, --body goes under it")
    tail = " — and nothing else, whatever else was staged"
    for target in targets:
        rel = target.relative_to(repo).as_posix()
        print(f"file:      {rel}{' (removed)' if not target.exists() else ''}{tail}")
        tail = ""
    for target in targets:
        if target.exists():
            continue
        gone = absorbed_to(cfg, repo, target)
        if gone is None:
            continue
        destination, added = gone
        where = f" in {added}" if added else ""
        print(f"\nNOTE: {target.name} is gone because it was absorbed, not because you deleted it.")
        print(f"      It is now {destination}, added{where} — this commit records the store-side")
        print("      removal, under the message you wrote. If that message announced an addition,")
        print("      the addition is in that repo and this diff is a pure deletion.")
    _report_after_commit(cfg, repo, named)
    auto_sync_after_commit(ws, repo, args)
    return 0


def refuse_what_no_push_takes(ws: Workspace, repo: Path, targets: list[Path], message: str) -> None:
    """In a store with a remote, the push's own scan, before there is a commit to rewrite.

    The store is shared: once such a commit is in it, no session's plans reach the remote until somebody
    rewrites it. Only lines that HEAD does not have count, so an old one never stops an unrelated edit.
    """
    if not is_store(ws.config, repo) or not git(["remote"], repo):
        return
    found = [f"the message: [{hit.term}] {hit.text[:150]}" for hit in scan_text(message, ws.private_terms)]
    for path in targets:
        text = scannable_text(path) if path.is_file() else None
        if text is None:
            continue
        rel = path.relative_to(repo).as_posix()
        before = {line.strip() for line in (git_show(repo, f"HEAD:{rel}") or "").splitlines()}
        hits = [
            hit for hit in scan_text(text, ws.private_terms) if text.splitlines()[hit.line - 1].strip() not in before
        ]
        found += [f"{rel}:{hit.line}: [{hit.term}] {hit.text[:150]}" for hit in hits]
    if found:
        raise PlanError(
            "not committed: the store's push would refuse this, and with it every session's plans. "
            "Reword it (a home path is written `~/...`), then commit again:\n  " + "\n  ".join(found[:20])
        )


def one_repository(targets: list[Path]) -> Path:
    """The single repository these paths belong to, or the reason they cannot be one commit."""
    repos = {repo_root_for(target) for target in targets}
    if None in repos:
        loose = [str(target) for target in targets if repo_root_for(target) is None]
        raise PlanError(f"not inside a git repository, so there is nothing to commit to: {', '.join(loose)}")
    if len(repos) > 1:
        listed = ", ".join(sorted(str(repo) for repo in repos if repo is not None))
        raise PlanError(
            f"these paths are in {len(repos)} different repositories ({listed}) — one commit cannot "
            "span them. Run this once per repository."
        )
    repo = next(iter(repos))
    assert repo is not None  # narrowed by the `None in repos` guard above
    return repo


def commit_label(cfg: Config, repo: Path, path: Path) -> str:
    """The subject's `<label>:` prefix — one rule, which reads differently in the two places.

    It always names *which part of this repository changed*, which is the ordinary git subject
    prefix. In a repo that keeps its own plans that is the plans directory, so `plans: …`; in the
    store, where every commit would otherwise carry the store's own name, the mirror layout gives
    the repo the plan belongs to, so `<repo>: …`.

    Both halves are read from this corpus's own history rather than chosen: store commits were
    measured as `api:`, `invoke-stubs:`, `agent-skills:` and repo commits as `plans:`, and the house
    commit rule states the store form outright. Safe to print in either tier by construction — the
    sensitive tier has no remote, and the shareable one mirrors only roots already publishable.
    """
    resolved = repo.resolve()
    if is_store(cfg, repo):
        root = resolved
        try:
            rel = path.resolve().parent.relative_to(root)
        except ValueError:
            return repo.name
        return "unscoped" if rel.name == UNSCOPED_DIR else (rel.name or repo.name)
    parent = path.resolve().parent
    return parent.name if parent != resolved else repo.name


def is_store(cfg: Config, repo: Path) -> bool:
    """Whether this repository *is* a plans store, rather than a project that keeps its own plans."""
    resolved = repo.resolve()
    return any(store.path.expanduser().resolve() == resolved for store in cfg.stores())


def is_in_transit(cfg: Config, repo: Path, path: Path) -> bool:
    """Whether this commit is a staging step rather than the plan's permanent record.

    True for exactly one shape: a plan sitting in the store mirror of a repo whose own route writes
    to `repo`. `absorb` will move it into that repo's `plans/`, and the repo-side commit is where
    the reasoning belongs — the same condition `absorbable` uses to decide what is in transit.

    [PITFALL: **"in a store" is not the same question, and answering that one instead is a mistake
    this corpus made first.** A store holds two populations with opposite needs. A repo that cannot
    take a `plans/` directory at all keeps its plans here permanently: there is no later repo
    commit, so the store's history is the only record those plans will ever have, and their commits
    deserve a reason more than a repo's do rather than less. Measured 2026-09-22 and the aggregate
    is what misled: store commits carried a body 22% of the time, but splitting by route showed
    that was 21% across 449 **transit** commits, while unscoped plans — whose only record is also
    the store — sat at 70% with a median body of 1,146 characters, behaving like a repo. The
    permanently-store-held population had **no commits at all** on the machine measured, so a rule
    exempting stores would have been generalising from a population of zero.]
    """
    if not is_store(cfg, repo):
        return False
    try:
        rel = path.resolve().parent.relative_to(repo.resolve())
    except ValueError:
        return False
    if not rel.parts or rel.parts[0] == UNSCOPED_DIR:
        return False  # belongs to no repo yet, so nothing will ever absorb it
    return getattr(match_rule(cfg, rel.as_posix()).rule, "write", None) == "repo"


def _kinds_phrase(changes: list[Change]) -> str:
    counted = Counter(change.kind for change in changes)
    return ", ".join(f"{count} {kind}" if count > 1 else kind for kind, count in sorted(counted.items()))


def _undeducible(label: str, changes: list[Change]) -> str:
    """Why no subject could be read, in terms of what was actually seen, and what to type instead.

    Two things go in the error deliberately. The **facts**, because a session told only "pass -m"
    writes them back out of the diff by hand, which is the work this command exists to remove. And
    the **label**, because it is the one part of the subject that stays derivable when the rest is
    not — `plans:` in a repo that keeps its own plans, the repo's name in a store mirror, a
    distinction read from measured history that nobody reproduces reliably from memory. Handing it
    over costs a line; applying it to `-m` would mean rewriting what the author typed.
    """
    listed = "\n".join(
        f"  {change.path.name}: {change.kind}{f' ({change.detail})' if change.detail else ''}" for change in changes
    )
    shape = (
        f'  Use -m "{label}: <the one-line answer>" with the reasoning under a blank line.\n'
        f"  The {label!r} prefix is the part still derivable here; the rest only you can write."
    )
    if len({change.kind for change in changes}) > 1:
        return (
            f"these paths are doing different things, and no one sentence covers a mixed set:\n{listed}\n"
            f"  Commit them separately — one call each, each subject derived — or:\n{shape}"
        )
    if len(changes) > 1:
        return (
            f"one subject cannot cover a set that is not one change:\n{listed}\n"
            f"  Commit them separately — one call each, each subject derived — or:\n{shape}"
        )
    return f"the diff is prose, so only you can say what it is for:\n{listed}\n{shape}"


def _body_expected(subject: str, changes: list[Change]) -> str:
    """Why a commit that is a plan's permanent record wants a reason, even with a good subject.

    Measured 2026-09-22 across the 1,639 commits that ever touched a plan file in this family: 97%
    of the 1,180 made in a repo carried a body, and every operation split the same way — additions
    97%, content edits 97%, retirements 88%, status changes 7 of 7. Unscoped plans, whose only
    record is also the store, sat at 70% with a median body of 1,146 characters. The one population
    that does not is a plan in transit, which `is_in_transit` exempts and explains.

    The reason is who reads the history. A permanent record's `git log` is how a later session
    reconstructs a decision without opening forty files, which is the whole reason to want bodies.

    `-m` remains the way to commit one with no body, and it is deliberately the more expensive thing
    to type. An opt-out cheaper than compliance is the opt-out everyone takes.
    """
    return (
        "this commit is the permanent record of that plan, and 97% of those carry a reason.\n"
        f"  subject:  {subject}\n"
        f"  from:     {_kinds_phrase(changes)}\n"
        "  Add --body: what the change is for, what it beat, what it cost. The subject above is\n"
        "  kept and your text goes underneath it; blank lines inside the argument are real\n"
        "  paragraph breaks. One clause is right only where the change is one clause —\n"
        "  padding reads as reasoning and is worse than a bare subject.\n"
        "  Or use -m to write the whole message yourself. Nothing is asked for a plan in transit,\n"
        "  where absorb will move it and the repo-side commit is where the reasoning belongs."
    )


def merge_rename(repo: Path, changes: list[Change]) -> list[Change]:
    """Collapse a deletion and an addition of the same content into the one thing they are.

    A rename reaches `commit` as two paths doing two different things, which the mixed-set refusal
    would reject — correctly by its own logic, and uselessly, since a rename is the clearest
    single change there is. Content decides it: the removed path's blob in `HEAD` against the added
    path's bytes on disk. An edit made in the same breath as the rename does not match, and stays a
    mixed set, which is honest — that genuinely is two changes and no one sentence covers both.
    """
    if len(changes) != 2:
        return changes
    gone = next((change for change in changes if change.kind == "removed"), None)
    fresh = next((change for change in changes if change.kind == "added"), None)
    if gone is None or fresh is None:
        return changes
    before = head_blob(repo, gone.path)
    if before is None or not fresh.path.is_file():
        return changes
    # Both sides normalised: `head_blob` comes through the stripping `git()`, and the file on disk
    # ends in a newline, so an exact comparison never matched and a rename committed as `rename`
    # instructs was refused as a mixed set (2026-12-09).
    if before.replace("\r\n", "\n").strip() != plan_text(fresh.path, strict=False).replace("\r\n", "\n").strip():
        return changes
    return [Change(fresh.path, "renamed", gone.topic)]


def _report_after_commit(cfg: Config, repo: Path, committed: list[Path]) -> None:
    """The two questions sessions ask git immediately after this command, answered by the process
    that already knows: what is still uncommitted, and what is unpushed.

    Measured 2026-09-22 across the transcript store: 83 `git status` and 30 `git log @{u}..HEAD`
    calls naming a plan or a store sat within two Bash calls of a `plans.py commit`. Both are
    re-derivations of state this function is holding.

    Read from the directories just committed to rather than from the ones this session *reads*: a
    plan filed with `--for` lives in another repo's store mirror, which is deliberately outside the
    filing session's view, so the visible-directory list would report nothing for exactly the
    commit that most needs the answer.
    """
    left = [
        entry
        for directory in sorted({path.parent for path in committed})
        for entry in pending_in(cfg, directory, "here")
    ]
    if left:
        print(f"\nremaining: {len(left)} uncommitted here — {', '.join(entry.path.name for entry in left)}")
        print("           plans.py pending says what each one would commit as")
    unpushed = unpushed_summary(repo)
    if unpushed:
        print(f"\nunpushed:  {unpushed}")


class Pending(NamedTuple):
    """One plan file git and the working tree disagree about, and what committing it would say."""

    path: Path
    repo: Path
    where: str
    state: str
    change: Change


def uncommitted_paths(repo: Path, rel: str) -> dict[Path, str]:
    """Every path under `rel` that differs from HEAD, staged or not, or is untracked, with its state.

    `--no-renames` reports a staged rename as the deletion and the addition it is. As `R100\told\tnew`
    the line was dropped, so `pending` said "nothing pending" with a rename staged (2026-12-09).
    Paths come unquoted, so a non-ASCII name is the path itself.
    """
    states: dict[Path, str] = {}
    diff = git(["-c", "core.quotePath=false", "diff", "--name-status", "--no-renames", "HEAD", "--", rel], repo)
    for line in (diff or "").splitlines():
        code, _, name = line.partition("\t")
        if name:
            states[(repo / name.strip()).resolve()] = "deleted" if code.startswith("D") else "modified"
    others = git(["-c", "core.quotePath=false", "ls-files", "--others", "--exclude-standard", "--", rel], repo)
    for name in (others or "").splitlines():
        if name.strip():
            states.setdefault((repo / name.strip()).resolve(), "untracked")
    return states


def pending_in(cfg: Config, directory: Path, where: str) -> list[Pending]:
    """Every plan in one directory that git and the working tree disagree about.

    [PITFALL: **not `git status --porcelain`.** Its format puts the index and worktree flags in
    fixed columns one and two, so an unstaged modification's line *begins with a space* — and the
    `git` helper strips its output, which eats that space on the first line only. Fixed-column
    parsing then reads the flags one character off and the path with its first letter missing, for
    one row out of N, which is the shape of bug a test with a single dirty file cannot see. Caught
    2026-09-22 writing this. `diff --name-status` and `ls-files` are tab-separated and
    whitespace-free, so both survive the strip.]
    """
    repo = repo_root_for(directory)
    if repo is None:
        return []
    try:
        rel = directory.resolve().relative_to(repo.resolve()).as_posix()
    except ValueError:
        return []

    states = uncommitted_paths(repo, rel)
    return [
        Pending(path, repo, where, state, classify_change(cfg, repo, path))
        for path, state in states.items()
        if path.suffix == ".md" and path.name != "README.md" and path.parent == directory.resolve()
    ]


def pending_changes(cfg: Config, routing: Routing) -> list[Pending]:
    """Every plan this session can see that is not committed, across the repo and the store."""
    found: list[Pending] = []
    seen: set[Path] = set()
    for where, directory in visible_dirs(cfg, routing):
        for entry in pending_in(cfg, directory, where):
            if entry.path not in seen:
                seen.add(entry.path)
                found.append(entry)
    return sorted(found, key=lambda entry: (entry.where, entry.path.name))


def cmd_pending(args: argparse.Namespace, ws: Workspace) -> int:
    """What is written but not committed, and what `commit` would say about each one.

    The pre-commit half of the verification sessions hand-roll: 83 `git status --short` calls
    against a store or a plans directory sat within two Bash calls of a `plans.py commit`, measured
    2026-09-22. Read-only, and it answers the question in this convention's own terms rather than
    git's — which file, in which repo, and the subject line it would land under.

    Its own command rather than a flag on `list`, deliberately. `list` answers "what is open", a
    lifecycle question about content; this answers "what is uncommitted", a git question about
    files. The same plan appears in both with different meanings, and one row cannot carry both.
    """
    cfg = ws.config
    routing = ws.require_routable()
    entries = pending_changes(cfg, routing)
    repos = sorted({entry.repo for entry in entries})

    if args.json:
        payload = [
            {
                "path": str(entry.path),
                "repo": str(entry.repo),
                "where": entry.where,
                "state": entry.state,
                "kind": entry.change.kind,
                "subject": derive_subject(commit_label(cfg, entry.repo, entry.path), [entry.change]),
            }
            for entry in entries
        ]
        unpushed = {str(repo): unpushed_summary(repo) for repo in repos}
        print(json.dumps({"pending": payload, "unpushed": unpushed}, indent=2))
        return 0

    if not entries:
        print("nothing pending: every plan this repo can see matches its git history")
    for entry in entries:
        subject = derive_subject(commit_label(cfg, entry.repo, entry.path), [entry.change])
        print(f"{entry.state:<9} {entry.where:<8} {entry.path.name}")
        print(f"                   would commit as: {subject or '(needs --body — the diff is prose)'}")
    if entries:
        print(f"\n{len(entries)} pending in {len(repos)} repositor{'y' if len(repos) == 1 else 'ies'}")
        for repo in repos:
            print(f"  {repo}")
    for repo in repos:
        if (unpushed := unpushed_summary(repo)) is not None:
            print(f"\nWARNING: {unpushed}")
    return 0


# --------------------------------------------------------------------------------------------
# migration: several documents and a session's worth of reasoning, consolidated without loss


# The carried block is delimited rather than merely headed, because `check` has to be able to
# *exclude* it. A check that compared the sources against a file still holding them verbatim would
# pass by construction — the failure it exists to catch would be invisible at exactly the moment it
# was happening.
CARRIED_BEGIN = "<!-- plan-conveyor:carried BEGIN — rewrite the content above, then delete this block -->"
CARRIED_END = "<!-- plan-conveyor:carried END -->"

# The escape hatch, as a section rather than a flag: anything named here counts as accounted for.
# Same shape as `## Migrated to` in the retirement procedure, so it reads as the convention rather
# than as a way around it, and it leaves the decision in the file where the next reader finds it.
DROPPED_HEADING = "## Deliberately dropped"

# What a migration is gated on. A tag line is this convention's own unit of costly knowledge, and a
# dated line is its form for evidence — "Confirmed live 2026-08-23: …". Prose is deliberately not
# gated: rewording is the job, and a verbatim-coverage metric would forbid it.
DATED_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")

# How much of a gated item's vocabulary one paragraph of the new plan must carry for that item to
# count as migrated. Loose on purpose — the item is expected to be reworded — and the measured ratio
# is printed for every miss, so a near miss is visible rather than a bare fail.
MATCH_RATIO = 0.6

# Words that carry no subject matter, so a sentence built mostly from them cannot match on them.
NOISE_WORDS = frozenset({
    "about", "after", "also", "because", "been", "before", "from", "have", "here", "into", "only",
    "ours", "over", "same", "such", "than", "that", "their", "them", "then", "there", "these",
    "they", "this", "those", "under", "was", "were", "what", "when", "which", "while", "with",
    "your",
})  # fmt: skip


def strip_carried(text: str) -> str:
    """The plan without its carried block — what `check` compares the sources against."""
    start = text.find(CARRIED_BEGIN)
    if start == -1:
        return text
    end = text.find(CARRIED_END, start)
    return text[:start] + (text[end + len(CARRIED_END) :] if end != -1 else "")


# The conversation, as a file. What a session argued out — the decision and the option it beat, the
# trap it hit, the user's own correction — exists in no source document, and `migrate` could not see
# it: the SKILL.md said "yours to write into the plan" and nothing made that happen. Reported by
# this user 2026-09-29 on three harnesses: consolidations kept the files and lost the conversation.
# So the conversation becomes a source like any other, gated like any other, and kept with the plan.
#
# It lives in the state directory, one file per session, because it is written *during* the work
# (`note`), before any plan exists to put it beside, and on a harness with no transcript it is the
# only record of what was said. `migrate finish` copies it next to the plan and removes this copy.
LEDGER_DIR = "ledgers"
LEDGER_LABEL = "ledger:"
LEDGER_ATTACHMENT = "conversation-ledger.md"
LEDGER_KEY_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")

# (heading, the kind `note` takes, the tag its lines carry). The fields are the ones the best of the
# compaction prompts surveyed 2026-09-29 require by name — goose's chosen/rejected/why, crush's
# failed commands and assumptions — and the five tags, so a noted line is already in the form the
# gate and the plan convention both read. Every heading stays even when empty, opencode's rule: an
# empty section reads as "nothing", a missing one as "forgot".
LEDGER_SECTIONS: tuple[tuple[str, str, str | None], ...] = (
    ("Decisions — what was chosen, what it beat, and why", "decision", "DECISION"),
    ("Pitfalls hit", "pitfall", "PITFALL"),
    ("Risks and unproven claims", "risk", "UNVERIFIED"),
    ("Open questions", "question", "NEEDS CLARIFICATION"),
    ("Scoped out, still wanted", "deferred", "DEFERRED"),
    ("Assumptions", "assumption", None),
    ("Commands that failed, and why", "failed", None),
    ("Measurements, each with the command that produced it", "measurement", None),
    ("What the user asked for and corrected", "user", None),
)
NOTE_KINDS = {kind: (heading, tag) for heading, kind, tag in LEDGER_SECTIONS}

# Regenerated from the transcript by every `migrate ledger`, never typed and never gated. They are
# evidence rather than claims: the user's words survive whole in the attached ledger, and a gate
# asking the plan to repeat every "yes, push" would teach nobody anything.
LEDGER_USER_MESSAGES = "User messages, verbatim from the transcript"
LEDGER_FILES = "Files this session changed, from the transcript"
LEDGER_PREFILLED = (LEDGER_USER_MESSAGES, LEDGER_FILES)


def state_home() -> Path:
    """`$XDG_STATE_HOME/plan-conveyor`, else `~/.local/state/plan-conveyor` — on every OS.

    State rather than data or cache: a record of what this machine's sessions did, which nothing
    can regenerate once the conversation is gone. The pre-2026-11-08 Windows default,
    `%LOCALAPPDATA%`, is used while it is the only copy — see `_legacy_windows_base`.
    """
    base = os.environ.get("XDG_STATE_HOME", "").strip()
    if base:
        return Path(base).expanduser() / CONFIG_DIR
    default = Path.home() / ".local" / "state"
    return _legacy_windows_base("LOCALAPPDATA", ("AppData", "Local"), default, Path(CONFIG_DIR)) / CONFIG_DIR


def ledger_key(explicit: str | None) -> str:
    """Which session's ledger: the name given, else Claude Code's session id, else a refusal.

    No default beyond that. A per-repo default would merge two parallel sessions' conversations into
    one file, and a ledger that mixes two sessions is worse than none, because each line reads as
    this session's. On a harness that exports no session id the agent names one and reuses it.
    """
    key = (explicit or os.environ.get("CLAUDE_CODE_SESSION_ID", "")).strip()
    if not key:
        raise PlanError(
            "no session id to key this conversation's ledger by — name it: --ledger <name>, the same "
            "name on every `note` and on `migrate ledger` and `migrate start` in this session"
        )
    if not LEDGER_KEY_RE.fullmatch(key):
        raise PlanError(f"{key!r} is not a usable ledger name: letters, digits, '.', '_' and '-' only")
    return key


def ledger_path(key: str) -> Path:
    return state_home() / LEDGER_DIR / f"{key}.md"


def ledger_sections(text: str) -> list[tuple[str, list[str]]]:
    """The file as (heading, body lines), the preamble under an empty heading. `##` only."""
    sections: list[tuple[str, list[str]]] = [("", [])]
    for line in text.splitlines():
        if line.startswith("## "):
            sections.append((line[3:].strip(), []))
        else:
            sections[-1][1].append(line)
    return sections


def render_ledger(sections: list[tuple[str, list[str]]]) -> str:
    out: list[str] = []
    for heading, lines in sections:
        filled = [index for index, line in enumerate(lines) if line.strip()]
        if heading:
            out += ["", f"## {heading}", ""]
        if filled:
            out += lines[filled[0] : filled[-1] + 1]
    return "\n".join(out).strip() + "\n"


def ensure_ledger(key: str) -> Path:
    """The ledger file, created with every heading, or given the headings an older one lacks."""
    path = ledger_path(key)
    # 0700 on the root: it holds what a session said, and `parents=True` does not pass the mode on.
    state_home().mkdir(mode=0o700, parents=True, exist_ok=True)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    existing = path.read_text(encoding="utf-8") if path.is_file() else ""
    sections = ledger_sections(existing)
    if not existing:
        sections[0] = (
            "",
            [
                f"# Conversation ledger: {key}",
                "",
                "<!-- What this session argued out, one line per item. `migrate start` carries it into",
                "     the plan and `migrate check` gates every line under the headings you write; the",
                "     two sections generated from the transcript are evidence and are not gated. -->",
            ],
        )
    have = {heading for heading, _ in sections}
    for heading in [h for h, _, _ in LEDGER_SECTIONS] + list(LEDGER_PREFILLED):
        if heading not in have:
            sections.append((heading, []))
    path.write_text(render_ledger(sections), encoding="utf-8", newline="\n")
    return path


def note_line(kind: str, text: str) -> str:
    """One ledger line: tagged where the kind has a tag, so the plan convention can read it as is."""
    _, tag = NOTE_KINDS[kind]
    flat = " ".join(text.split())
    # "none" is an answer about the section, not an item in it, so it is never tagged or gated.
    if flat.lower().rstrip(".") == "none":
        return "- none"
    return f"- [{tag}: {flat}]" if tag else f"- {flat}"


def append_to_section(path: Path, heading: str, lines: list[str]) -> None:
    sections = ledger_sections(path.read_text(encoding="utf-8"))
    for index, (name, body) in enumerate(sections):
        if name == heading:
            kept = [line for line in body if line.strip()]
            sections[index] = (name, [*kept, *lines])
            break
    else:
        sections.append((heading, lines))
    path.write_text(render_ledger(sections), encoding="utf-8", newline="\n")


def replace_section(path: Path, heading: str, lines: list[str]) -> None:
    sections = ledger_sections(path.read_text(encoding="utf-8"))
    for index, (name, _) in enumerate(sections):
        if name == heading:
            sections[index] = (name, lines)
            break
    else:
        sections.append((heading, lines))
    path.write_text(render_ledger(sections), encoding="utf-8", newline="\n")


def ledger_gated_text(text: str) -> str:
    """Only what the agent wrote: the sections a plan must carry. The generated two are excluded."""
    return "\n".join(
        line for heading, body in ledger_sections(text) if heading and heading not in LEDGER_PREFILLED for line in body
    )


def empty_ledger_sections(text: str) -> list[str]:
    return [
        heading
        for heading, body in ledger_sections(text)
        if heading and heading not in LEDGER_PREFILLED and not any(line.strip() for line in body)
    ]


# Not the user speaking, though each arrives where the user's text does: the harness's own wrappers,
# a background task reporting, an interruption marker, and a subagent's final report — which the
# harness frames as "model output, NOT a message from the user". `session-harvest` counted the last
# as the user until 2026-09-29; skills cannot share code, so the rule is repeated here, not imported.
TRANSCRIPT_NOISE_RE = re.compile(
    r"<command-(?:name|message|args)>|<local-command-(?:caveat|stdout)>|<task-notification>"
    r"|^\[Request interrupted by user|^<agent-message from=|^\[Subagent hand-back\]"
    r"|^<cross-session-message|^\[Cross-session idle notice|^<hc>"
)
# The first message of a session that another one started is marked as typed, though its words are the starter's.
TRANSCRIPT_TASK_RE = re.compile(
    r"^Take over this job\. It is yours from here|\n---\nYou are at the root of your repo\. Work here"
)
SYSTEM_REMINDER_BLOCK_RE = re.compile(r"<system-reminder>.*?</system-reminder>", re.DOTALL)
EDITING_TOOLS = {"Edit": "file_path", "MultiEdit": "file_path", "Write": "file_path", "NotebookEdit": "notebook_path"}


class Said(NamedTuple):
    kind: str  # user | mid-turn | answer | task
    timestamp: str
    text: str


def _block_text(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            str(block.get("text", "")) for block in content if isinstance(block, dict) and block.get("type") == "text"
        )
    return ""


def transcript_entries(path: Path) -> list[dict[str, object]]:
    entries: list[dict[str, object]] = []
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(entry, dict):
                entries.append(entry)
    return entries


def transcript_user_messages(entries: list[dict[str, object]]) -> list[Said]:
    """Everything the user said in a Claude Code transcript, in order, and nothing else.

    Three populations, because the user speaks in three places: a turn (`type: user` text), a
    message typed while a turn was running (a `queued_command` attachment, or the `queue-operation`
    of one that was never delivered), and an `AskUserQuestion` answer (the tool result for that
    tool's call id — never a string match on its preamble, which a grep's own output can quote).
    Claude Code writes who sent a message as `origin.kind`, and only `human` is the user: another
    session's words must not be carried on as theirs. A session's first task is kept as `task`.
    """
    asked: set[str] = set()
    said: list[Said] = []
    elsewhere = Counter(_delivered(entries))
    for entry in entries:
        kind, stamp = entry.get("type"), str(entry.get("timestamp", ""))
        blocks = _content_blocks(entry)
        if kind == "assistant":
            asked.update(
                str(b.get("id", ""))
                for b in blocks
                if b.get("type") == "tool_use" and b.get("name") == "AskUserQuestion"
            )
        elif kind == "user":
            said.extend(
                Said("answer", stamp, _block_text(b.get("content")).strip())
                for b in blocks
                if b.get("type") == "tool_result" and b.get("tool_use_id") in asked
            )
            plain = not entry.get("isMeta") and not entry.get("isCompactSummary") and _from_the_user(entry)
            if plain and (text := _spoken(_block_text(_content(entry)))):
                said.append(Said(_kind_of(text, "user"), stamp, text))
        elif queued := _queued_command(entry):
            if _from_the_user(queued) and (text := _spoken(_block_text(queued.get("prompt")))):
                said.append(Said(_kind_of(text, "mid-turn"), stamp, text))
        elif kind == "queue-operation" and entry.get("operation") == "enqueue":
            raw = _unreminded(str(entry.get("content", "")))
            if elsewhere[raw]:
                elsewhere[raw] -= 1
            elif text := _spoken(raw):
                said.append(Said(_kind_of(text, "mid-turn"), stamp, text))
    return sorted(said, key=lambda one: one.timestamp)


def _delivered(entries: list[dict[str, object]]) -> Iterator[str]:
    """The words of each message that arrived, as a turn or as an attachment, whoever sent it."""
    for entry in entries:
        if queued := _queued_command(entry):
            yield _unreminded(_block_text(queued.get("prompt")))
        elif entry.get("type") == "user":
            yield _unreminded(_block_text(_content(entry)))


def _queued_command(entry: dict[str, object]) -> dict[str, object] | None:
    attached = entry.get("attachment")
    if entry.get("type") != "attachment" or not isinstance(attached, dict) or attached.get("type") != "queued_command":
        return None
    return attached


def _from_the_user(said: dict[str, object]) -> bool:
    """By its `origin`, where one is written. Without one the text has to tell."""
    origin = said.get("origin")
    return not isinstance(origin, dict) or origin.get("kind") in (None, "human")


def _kind_of(text: str, otherwise: str) -> str:
    return "task" if TRANSCRIPT_TASK_RE.search(text) else otherwise


def _content(entry: dict[str, object]) -> object:
    message = entry.get("message")
    return message.get("content") if isinstance(message, dict) else None


def _content_blocks(entry: dict[str, object]) -> list[dict[str, object]]:
    content = _content(entry)
    return [block for block in content if isinstance(block, dict)] if isinstance(content, list) else []


def _spoken(text: str) -> str:
    """The text with the harness's reminders removed, or empty when what is left is not the user."""
    cleaned = _unreminded(text)
    return "" if TRANSCRIPT_NOISE_RE.search(cleaned) else cleaned


def _unreminded(text: str) -> str:
    return SYSTEM_REMINDER_BLOCK_RE.sub("", text).strip()


def transcript_written_files(entries: list[dict[str, object]]) -> list[str]:
    found: list[str] = []
    for entry in entries:
        if entry.get("type") != "assistant":
            continue
        for block in _content_blocks(entry):
            key = EDITING_TOOLS.get(str(block.get("name", ""))) if block.get("type") == "tool_use" else None
            payload = block.get("input")
            if key and isinstance(payload, dict) and payload.get(key):
                found.append(str(payload[key]))
    return list(dict.fromkeys(found))


def fenced(text: str) -> list[str]:
    """Verbatim in a fence longer than any backtick run inside it, so a formatter leaves it alone."""
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    return [f"{fence}text", *text.splitlines(), fence]


def shown_path(raw: str, repo: Path | None) -> str:
    path = Path(raw)
    if repo is not None:
        try:
            return path.resolve().relative_to(repo.resolve()).as_posix()
        except (OSError, ValueError):
            pass
    return display_path(path)


def prefill_ledger(ledger: Path, transcript: Path, repo: Path | None) -> tuple[int, int]:
    """Rewrite the two generated sections from the transcript. Returns (messages, files)."""
    entries = transcript_entries(transcript)
    said = transcript_user_messages(entries)
    lines: list[str] = []
    for item in said:
        lines += [f"**{item.kind} · {item.timestamp}**", "", *fenced(item.text), ""]
    replace_section(ledger, LEDGER_USER_MESSAGES, lines or ["(none found in the transcript)"])
    files = [shown_path(raw, repo) for raw in transcript_written_files(entries)]
    replace_section(ledger, LEDGER_FILES, [f"- `{name}`" for name in files] or ["(none)"])
    return len(said), len(files)


def cmd_note(args: argparse.Namespace, ws: Workspace) -> int:
    """Append one item to this session's ledger, at the moment it happens.

    During the work rather than only at the end, because by the end a long session's early turns may
    already have been compacted, and a ledger written then is reconstructed from a context that has
    lost detail. BMAD's append-only memlog is the prior art; decided with the user 2026-09-29.
    """
    del ws
    key = ledger_key(args.ledger)
    path = ensure_ledger(key)
    heading, _ = NOTE_KINDS[args.kind]
    line = note_line(args.kind, " ".join(args.text))
    append_to_section(path, heading, [line])
    if args.json:
        print(json.dumps({"ledger": str(path), "section": heading, "line": line}, indent=2))
        return 0
    print(f"noted:     {line}")
    print(f"ledger:    {path}  (under '{heading}')")
    return 0


def migrate_ledger(args: argparse.Namespace, ws: Workspace) -> int:
    """Make the ledger complete enough to migrate from: every heading, and the transcript's half."""
    key = ledger_key(args.target or args.ledger)
    path = ensure_ledger(key)
    transcript = (
        None if args.no_transcript else (Path(args.transcript).expanduser() if args.transcript else claude_transcript())
    )
    counts: tuple[int, int] | None = None
    if transcript is not None:
        if not transcript.is_file():
            raise PlanError(f"no transcript at {transcript}")
        counts = prefill_ledger(path, transcript, repo_root_of(ws.path))
    empty = empty_ledger_sections(path.read_text(encoding="utf-8"))

    if args.json:
        payload = {
            "ledger": str(path),
            "key": key,
            "transcript": str(transcript) if transcript else None,
            "user_messages": counts[0] if counts else None,
            "files": counts[1] if counts else None,
            "empty_sections": empty,
        }
        print(json.dumps(payload, indent=2))
        return 0

    print(f"ledger:    {path}")
    if counts is None:
        print("transcript: none readable here — write what the user asked for and corrected by hand,")
        print("           under its heading, quoting them rather than paraphrasing")
    else:
        print(f"transcript: {transcript}")
        print(f"           {counts[0]} user message(s) and {counts[1]} changed file(s) written in verbatim")
    if empty:
        print(f"\n{len(empty)} section(s) still empty — fill each from the conversation, or write 'none':")
        for heading in empty:
            print(f"  ## {heading}")
    print("\nEvery line you write under those headings is gated: the plan must carry it, or name it")
    print("under '## Deliberately dropped'. Decisions carry the option they beat and why.")
    print(f"\nnext:      plans.py migrate start <topic> --ledger {key} --from <file>...")
    return 0


def resolve_ledger(plan: Path, key: str) -> str | None:
    """The ledger's text: the session copy while it exists, else the one attached to the plan."""
    for candidate in (ledger_path(key), plan.parent / plan.stem / LEDGER_ATTACHMENT):
        if candidate.is_file():
            return candidate.read_text(encoding="utf-8")
    return None


def migration_items(text: str) -> list[str]:
    """The lines a migration may not silently lose: every tag, and every line carrying a date.

    Frontmatter is skipped whole — `updated:` and `source_moment:` are dates about the file rather
    than evidence in it, and gating on them would make every migration fail on bookkeeping.
    """
    lines = text.splitlines()
    start = 0
    if lines and lines[0].strip() == "---":
        closing = next((index for index, line in enumerate(lines[1:], start=1) if line.strip() == "---"), 0)
        start = closing + 1
    found: list[str] = []
    for line in lines[start:]:
        stripped = line.strip()
        if not stripped or stripped.startswith(("<!--", "```")):
            continue
        if TAG_RE.match(line) or DATED_RE.search(stripped):
            found.append(stripped)
    return list(dict.fromkeys(found))


def ledger_items(text: str) -> list[str]:
    """Every line the agent wrote in the ledger, not only the tagged and dated ones.

    A document's untagged prose may be narration; a ledger has none, since each line was written to
    record one thing the session settled. The list marker is dropped so a line the plan carries as a
    paragraph still matches exactly, and a section answered "none" gates nothing.
    """
    found: list[str] = []
    for line in ledger_gated_text(text).splitlines():
        stripped = re.sub(r"^\s*[-*]\s+", "", line).strip()
        if not stripped or stripped.startswith("<!--") or stripped.lower().rstrip(".") == "none":
            continue
        found.append(stripped)
    return list(dict.fromkeys(found))


def significant(text: str) -> set[str]:
    """The words a line is actually about: long enough to carry meaning, and not pure connective."""
    return {word for word in re.findall(r"[a-z0-9][a-z0-9_.-]{3,}", text.lower()) if word not in NOISE_WORDS}


def coverage(item: str, paragraphs: list[str]) -> float:
    """How much of one item's vocabulary the best-matching paragraph carries, 0.0 to 1.0.

    Per paragraph rather than against the whole file: a decision's words scattered across four
    unrelated sections is not that decision surviving, and a whole-file test would call it one.
    """
    wanted = significant(item)
    if not wanted:
        return 1.0
    return max((len(wanted & significant(para)) / len(wanted) for para in paragraphs), default=0.0)


class Unaccounted(NamedTuple):
    source: str
    item: str
    ratio: float


def check_migration(plan: Path, sources: dict[str, str]) -> list[Unaccounted]:
    """Every gated item of every source that the plan does not carry and does not say it dropped."""
    target = strip_carried(plan_text(plan))
    paragraphs = [block for block in re.split(r"\n\s*\n", target) if block.strip()]
    missing: list[Unaccounted] = []
    for name, text in sources.items():
        items = ledger_items(text) if name.startswith(LEDGER_LABEL) else migration_items(text)
        for item in items:
            if item in target:
                continue
            ratio = coverage(item, paragraphs)
            if ratio < MATCH_RATIO:
                missing.append(Unaccounted(name, item, ratio))
    return missing


def migration_sources(plan: Path, repo: Path | None, ws: Workspace) -> dict[str, str]:
    """Each recorded source's content, read live from disk or back out of `HEAD`.

    No manifest file, deliberately. Reading the sources every time means the comparison can never
    go stale against an edit made after `start`, and it avoids adding a second lifecycle store with
    no retirement of its own — the objection this convention already makes to parking anything
    outside `plans/`. A source already deleted is read from `HEAD`; one that is neither on disk nor
    in a history is reported, never quietly treated as empty.
    """
    frontmatter = parse_frontmatter(plan_text(plan))
    recorded = parse_depends_on(frontmatter.get("migrated_from", ""))
    roots = [root for root in (repo, ws.routing.repo_root, Path.cwd()) if root is not None]
    found: dict[str, str] = {}
    if key := frontmatter.get("ledger", "").strip():
        text = resolve_ledger(plan, key)
        if text is None:
            raise PlanError(
                f"the conversation ledger {key!r} is neither in this machine's state directory nor "
                f"attached beside {plan.name}, so what the session decided cannot be checked. Restore "
                "it, or remove the `ledger:` line if this plan genuinely has no conversation behind it."
            )
        found[f"{LEDGER_LABEL}{key}"] = text
    for name in recorded:
        candidates = [Path(name), *(root / name for root in roots)]
        path = next((candidate for candidate in candidates if candidate.is_file()), None)
        if path is not None:
            found[name] = path.read_text(encoding="utf-8")
            continue
        blob = next(
            (text for root in roots if (text := head_blob(root, root / name)) is not None),
            None,
        )
        if blob is None:
            raise PlanError(
                f"{name} is neither on disk nor in any history this session can read, so the "
                "migration cannot be checked against it. Restore it, or drop it from migrated_from."
            )
        found[name] = blob
    return found


def _migrate_sources(names: list[str], repo: Path | None) -> list[Path]:
    """The named sources, checked up front and refused if any lies outside this repository.

    The boundary is the same one every other command here draws, for the same reason: `finish`
    offers to delete these, and a delete in a tree another session is holding is silent by
    construction. A document worth consolidating from another repo is that repo's plan to file.
    """
    found: list[Path] = []
    for name in names:
        # Against the repository before cwd. Every other command here takes `--path` and never reads
        # the process's directory for anything that matters, and a source named `DESIGN.md` means
        # the one in the repo being migrated — not whichever file of that name the caller happens to
        # be standing next to.
        given = Path(name).expanduser()
        candidates = [given, *([repo / given] if repo is not None and not given.is_absolute() else [])]
        path = next((candidate for candidate in candidates if candidate.is_file()), None)
        if path is None:
            raise PlanError(f"no file at {given} to migrate from")
        resolved = path.resolve()
        if repo is not None and repo_root_for(resolved) != repo:
            raise PlanError(
                f"{resolved} is not in this repository ({repo}) — migrate reads and then offers to "
                "delete its sources, which is not a thing to do in a tree this session does not own"
            )
        found.append(resolved)
    return found


def _migrate_start(args: argparse.Namespace, ws: Workspace) -> int:
    """Write the canonical plan, with every source's content carried into it verbatim.

    Verbatim and in the file, rather than summarised into it or left for the agent to remember. The
    failure this exists to prevent is a lossy summary, and an agent editing content that is already
    in front of it is doing a different job from one recalling content it read earlier: the first
    can delete a paragraph on purpose, and the second can lose one without ever knowing it existed.
    """
    if not TOPIC_RE.match(args.target):
        raise PlanError(f"topic {args.target!r} must be kebab-case: lowercase letters, digits and single hyphens")
    cfg = ws.config
    routing = ws.require_routable()
    if routing.rule and routing.rule.write == "repo" and is_foreign(routing.repo_root, cfg):
        # The same refusal `new` makes, for a stronger reason: this writes a plan *and* offers to
        # delete the documents it read, in a tree a parallel session may be holding.
        raise PlanError(
            f"this would consolidate into {routing.repo_root}, which is not the repo this session "
            "is in — a migration reads, rewrites and then deletes, none of which belongs in another "
            "session's tree. Run it from inside that repo."
        )
    sources = _migrate_sources(args.sources, routing.repo_root)
    ledger = _start_ledger(args)

    if args.to is None:
        target, where = routing.write_dir, (routing.rule.write if routing.rule else "")
    else:
        chosen = routing.dir_for(args.to)
        if chosen is None:
            raise PlanError(f"cannot write to {args.to!r} for this repo: {routing.reason or 'no such directory'}")
        target, where = chosen, args.to

    path = target / f"{today()}-{args.target}.md"
    if path.exists():
        raise PlanError(f"{path} already exists — consolidate into it rather than opening a second file")

    named = [_source_label(source, routing.repo_root) for source in sources]
    lines = [
        "---",
        f"status: {yaml_scalar(args.status)}",
        f"updated: {today()}",
        f"migrated_from: [{', '.join(named)}]",
        *([f"ledger: {ledger[0]}"] if ledger else []),
        "---",
        "",
        f"# {args.target.replace('-', ' ').capitalize()}",
        "",
        "## Context",
        "",
        "## Open questions",
        "",
        "## Recommended direction",
        "",
    ]
    if sources or ledger:
        lines += _carried_block(sources, named, ledger)

    target.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print(f"created:   {path}")
    print(f"where:     {where}")
    if ledger:
        print(f"carried:   the conversation ledger {ledger[0]}")
    else:
        print("carried:   NO conversation ledger (--no-ledger) — only the files below")
    for label in named:
        print(f"carried:   {label}")
    print(f"\n{len(named) + bool(ledger)} source(s) carried in verbatim, below the {CARRIED_END} marker's block.")
    # Worded against summarising, because the previous wording ("rewrite the sections … nothing is lost
    # by summarising badly") read as permission to compress, and prose is not gated. Reported
    # 2026-09-29: consolidations on three harnesses kept the tagged lines and lost the depth.
    print("Move each paragraph into the section it belongs in, at the same depth, then delete the")
    print("block. Edit only where two sources overlap or the code shows a claim is no longer true —")
    print("prose is not gated, so a paragraph compressed to a sentence passes the check and is lost.")
    print(f"\nnext:      plans.py migrate check {path.name}")
    return 0


def _carried_block(sources: list[Path], named: list[str], ledger: tuple[str, str] | None) -> list[str]:
    """The dropped-items section, then every input verbatim between the carried markers."""
    lines = [
        DROPPED_HEADING,
        "",
        "<!-- Anything from a source that does not belong in this plan, one bullet each, with the",
        "     reason. `migrate check` counts an item named here as accounted for — that is what",
        "     makes dropping something a decision on the record rather than an omission. -->",
        "",
        CARRIED_BEGIN,
        "",
    ]
    if ledger:
        # First, because it is the one input with no other copy, and demoted two levels so its own
        # `#` and `##` headings sit below this block's `###` and cannot pass for the plan's sections.
        body = re.sub(r"(?m)^(#{1,4}) ", r"\1## ", ledger[1].rstrip())
        lines += [f"### Carried from the conversation ledger `{ledger[0]}`", "", body, ""]
    for source, label in zip(sources, named, strict=True):
        lines += [f"### Carried from `{label}`", "", source.read_text(encoding="utf-8").rstrip(), ""]
    return [*lines, CARRIED_END, ""]


def _start_ledger(args: argparse.Namespace) -> tuple[str, str] | None:
    """The ledger to carry, as (key, text) — required unless the caller says there is none.

    A refusal rather than a warning, because a warning is what the conversation had before: one
    sentence in the SKILL.md saying it was the agent's to write, and consolidations on three
    harnesses that carried the files and nothing that was said. `--no-ledger` exists for the real
    case — a legacy document migrated with no discussion behind it — and it is written into the
    command line where the choice is visible, not taken by default.
    """
    if args.no_ledger:
        return None
    key = ledger_key(args.ledger)
    path = ledger_path(key)
    if not path.is_file():
        raise PlanError(
            f"no conversation ledger for {key!r}. What this session decided is in no file, so write it "
            f"down first: plans.py migrate ledger{'' if args.ledger is None else f' {key}'}, fill the "
            "empty sections, then re-run. If this consolidation genuinely has no conversation behind "
            "it — a legacy document, nothing discussed — pass --no-ledger."
        )
    text = path.read_text(encoding="utf-8")
    if empty := empty_ledger_sections(text):
        print(
            f"NOTE: {len(empty)} ledger section(s) are empty ({', '.join(empty)}). If the session "
            "really had none, write 'none' under each, so an empty one cannot mean 'forgot'.",
            file=sys.stderr,
        )
    return key, text


def _source_label(source: Path, repo: Path | None) -> str:
    """How a source is recorded in `migrated_from`: repo-relative wherever it can be.

    A relative path is stable across clones and, unlike an absolute one, cannot carry a client
    directory name into a plan that may be committed to a repo you publish.
    """
    if repo is not None:
        try:
            return source.relative_to(repo.resolve()).as_posix()
        except ValueError:
            pass
    return str(source)


def _migrate_check(args: argparse.Namespace, ws: Workspace) -> int:
    cfg = ws.config
    routing = ws.require_routable()
    plan = locate(cfg, routing, args.target)
    sources = migration_sources(plan.path, repo_root_for(plan.path), ws)
    missing = check_migration(plan.path, sources)
    carried = CARRIED_BEGIN in plan_text(plan.path)

    if args.json:
        payload = {
            "plan": str(plan.path),
            "sources": sorted(sources),
            "carried_block_present": carried,
            "unaccounted": [
                {"source": entry.source, "item": entry.item, "best_match": round(entry.ratio, 2)} for entry in missing
            ],
        }
        print(json.dumps(payload, indent=2))
        return 1 if missing else 0

    total = sum(
        len(ledger_items(text) if name.startswith(LEDGER_LABEL) else migration_items(text))
        for name, text in sources.items()
    )
    print(f"plan:      {plan.path}")
    print(f"sources:   {len(sources)} — {', '.join(sorted(sources))}")
    print(f"gated:     {total} item(s) — every tagged or dated line, and every line written in a ledger")
    if carried:
        print("\ncarried:   the verbatim block is still in the file, so the rewrite is not finished.")
        print("           `migrate finish` refuses while it is there.")
    if not missing:
        print(f"\nverdict:   every gated item is carried or named under {DROPPED_HEADING!r}")
        return 0
    print(f"\n{len(missing)} unaccounted — carried nowhere, and not named as dropped:\n")
    for entry in missing:
        print(f"  {entry.source}  (best paragraph match {entry.ratio:.0%})")
        print(f"    {entry.item[:150]}")
    print(f"\nEither work each one into the plan, or list it under {DROPPED_HEADING!r} with the reason.")
    return 1


class SourceVerdict(NamedTuple):
    path: Path
    label: str
    tracked: bool
    offer: bool
    reason: str


def classify_sources(plan: Path, sources: list[str], repo: Path | None) -> list[SourceVerdict]:
    """Which sources may be offered for deletion, and why the rest may not.

    Untracked, and it is offered: the file exists nowhere else, the gate above has just established
    that its content does, and leaving it behind is how two copies of one thing start diverging.

    Tracked, and the plan landed in this repo: offered. The deletion is recoverable from the same
    history that now holds the plan, so the trail from the file to its replacement stays readable.

    Tracked, and the plan landed in the store: **not** offered, and this is the row worth the
    paragraph. The repo's history would hold a deletion pointing at nothing while the store holds a
    plan the repo cannot see — one lifecycle split across two histories, which is precisely the
    failure the "absorb before retiring" rule exists to prevent.
    """
    in_repo = repo is not None and repo_root_for(plan) == repo
    roots = [repo] if repo is not None else []
    found: list[SourceVerdict] = []
    for label in sources:
        # Resolved, always. A label is recorded repo-relative, so `Path(label)` alone is a path
        # relative to *cwd* — which reads as a file, deletes correctly, and then cannot be made
        # relative to the repo for the commit. Caught 2026-09-22 with two sources already deleted
        # and the commit refusing, which is the worst possible half-state for this command to reach.
        candidates = [Path(label).expanduser(), *(root / label for root in roots)]
        path = next((candidate.resolve() for candidate in candidates if candidate.is_file()), None)
        if path is None:
            continue
        owner = repo_root_for(path)
        tracked = owner is not None and head_blob(owner, path) is not None
        if not tracked:
            reason, offer = "untracked — this is the only copy", True
        elif in_repo:
            reason, offer = "tracked, and the plan is in this repo's history", True
        else:
            reason, offer = (
                "tracked, but the plan landed in the store — deleting it here would split one "
                "lifecycle across two histories",
                False,
            )
        found.append(SourceVerdict(path, label, tracked, offer, reason))
    return found


def _migrate_finish(args: argparse.Namespace, ws: Workspace) -> int:
    cfg = ws.config
    routing = ws.require_routable()
    plan = locate(cfg, routing, args.target)
    repo = routing.repo_root
    text = plan_text(plan.path)
    if CARRIED_BEGIN in text:
        raise PlanError(
            f"{plan.path.name} still holds its carried block, so the rewrite is unfinished. Work the "
            f"content into the sections above, delete the block, then re-run — or run `migrate check "
            f"{plan.path.name}` to see what is still only in the block."
        )
    sources = migration_sources(plan.path, repo_root_for(plan.path), ws)
    missing = check_migration(plan.path, sources)
    if missing:
        raise PlanError(
            f"{len(missing)} gated item(s) are carried nowhere and named as dropped nowhere — "
            f"run `migrate check {plan.path.name}` for the list. Deleting the sources now would lose them."
        )

    attached = _attach_ledger(cfg, routing, plan)
    verdicts = classify_sources(plan.path, sorted(name for name in sources if not name.startswith(LEDGER_LABEL)), repo)
    offered = [verdict for verdict in verdicts if verdict.offer]
    if args.json:
        payload = [
            {"source": v.label, "tracked": v.tracked, "offer_deletion": v.offer, "reason": v.reason} for v in verdicts
        ]
        ledger = str(attached.destination) if attached else None
        print(json.dumps({"plan": str(plan.path), "sources": payload, "ledger_attached": ledger}, indent=2))
        return 0

    print(f"plan:      {plan.path}")
    print(f"verdict:   every gated item of {len(sources)} source(s) is accounted for\n")
    if attached is not None:
        print(f"  kept            the conversation ledger — attached as {attached.destination.name}, to commit")
        print("                  with the plan; it is the only record of what the session argued out\n")
    for verdict in verdicts:
        mark = "may be deleted" if verdict.offer else "keep"
        print(f"  {mark:<15} {verdict.label}  — {verdict.reason}")
    if not offered:
        print("\nNothing is offered for deletion. The plan is the canonical copy; the sources stay.")
        if attached is not None:
            print(f"next:      plans.py commit {plan.path} — takes the plan and its ledger together")
        return 0
    if args.delete_sources:
        return _delete_sources(cfg, plan.path, offered, repo)
    print(f"\n{len(offered)} file(s) may be deleted. That is the user's call, not this command's —")
    print("put it to them, and if they agree:")
    print(f"\n  plans.py migrate finish {plan.path.name} --delete-sources")
    print("\nwhich deletes them, records where their content went, and commits the change.")
    return 0


def _attach_ledger(cfg: Config, routing: Routing, plan: PlanFile) -> Attached | None:
    """Copy the session's ledger beside the plan as a committed attachment, then drop the state copy.

    Kept rather than offered for deletion, decided with the user 2026-09-29: the plan is by design
    a rearrangement of the ledger, never a replacement for it, and once the transcript expires the
    ledger is the only place the user's own words and the rejected options survive. Idempotent —
    `finish` is run once to see the offer and again to act on it, and the second run finds it
    already attached.
    """
    key = parse_frontmatter(plan_text(plan.path)).get("ledger", "").strip()
    if not key:
        return None
    source = ledger_path(key)
    if (plan.path.parent / plan.path.stem / LEDGER_ATTACHMENT).is_file() or not source.is_file():
        return None
    # `_attach_one` names the copy after its source, and the source is named for a session id.
    staging = Path(tempfile.mkdtemp()) / LEDGER_ATTACHMENT
    shutil.copy2(source, staging)
    try:
        entry = _attach_one(cfg, routing, plan, staging, committed=True)
    finally:
        shutil.rmtree(staging.parent, ignore_errors=True)
    record_attachments(plan.path, [entry])
    source.unlink()
    return entry


def _delete_sources(cfg: Config, plan: Path, offered: list[SourceVerdict], repo: Path | None) -> int:
    """Delete the approved sources, leaving the trail the retirement procedure asks for.

    A source that is itself a plan gets its `## Migrated to` section written and **committed before**
    the deletion, which is step 4 of that procedure and the step that is skipped by hand: add and
    delete in one commit means the section naming the destination is never in any history at all.
    """
    # Every path checked against the repository *before* the first unlink. A deletion that succeeds
    # and a commit that then refuses is the worst state this command could reach — the content gone
    # from the tree and nothing in the history saying so.
    if repo is not None:
        for verdict in offered:
            if verdict.tracked and repo_root_for(verdict.path) != repo:
                raise PlanError(f"{verdict.path} is tracked in another repository — refusing to delete it here")

    # A plan by its filename, not by where it sits: `PLAN.md` at a repo root is a legacy document
    # and gets no `## Migrated to` section, while `plans/2026-…-topic.md` is a plan whose retirement
    # this is, and the procedure for that one is written down.
    plan_sources = [verdict for verdict in offered if verdict.tracked and PLAN_NAME_RE.fullmatch(verdict.path.name)]
    if plan_sources and repo is not None:
        for verdict in plan_sources:
            body = verdict.path.read_text(encoding="utf-8").rstrip()
            verdict.path.write_text(
                f"{body}\n\n## Migrated to\n\n- `{plan.name}` — consolidated there on {today()}\n",
                encoding="utf-8",
                newline="\n",
            )
        marked = [verdict.path for verdict in plan_sources]
        label = commit_label(cfg, repo, marked[0])
        sha = commit_paths(repo, marked, f"{label}: name where {plan_topic(plan)} took its content from")
        print(f"recorded:  {sha[:12]} — {len(marked)} source plan(s) now name their destination")

    for verdict in offered:
        verdict.path.unlink()
        print(f"deleted:   {verdict.label}")

    tracked = [verdict.path for verdict in offered if verdict.tracked]
    if not tracked or repo is None:
        print("\nNothing deleted was tracked, so there is no deletion to commit.")
        print(f"next:      plans.py commit {plan.name}")
        return 0
    label = commit_label(cfg, repo, plan)
    counted = "one source" if len(tracked) == 1 else f"{len(tracked)} sources"
    ledger = plan.parent / plan.stem / LEDGER_ATTACHMENT
    paths = [plan, *([ledger] if ledger.is_file() and repo_root_for(ledger) == repo else []), *tracked]
    sha = commit_paths(repo, paths, f"{label}: consolidate {counted} into {plan_topic(plan)}")
    print(f"\ncommitted: {sha[:12]} in {repo} — the plan and the deletions, as one change")
    _report_after_commit(cfg, repo, paths)
    return 0


def cmd_push(args: argparse.Namespace, ws: Workspace) -> int:
    """Push a plans store, after scanning exactly what the push would publish.

    The store's own README once prescribed a scan by hand before each push, and a rule stated in a
    README is read once at install time and never again at the moment it applies. Measured 2026-09-22
    over the transcripts: **101 pushes to a plans store, 32 of them (32%) with no `scan` anywhere in the
    eight preceding calls.** A third of pushes is what a documented-but-unenforced gate looks like.

    A command rather than a git hook, deliberately: an agent should know what to run, not be
    corrected behind its back by something it cannot see.

    What is scanned is the outgoing range, not the working tree. A push ships commits, so a plan
    that named a client and was reworded afterwards leaves a clean tree behind a dirty history —
    which is the exact case `--mode tree` cannot see and the README calls out.
    """
    if (refusal := local_only(ws.config)) is not None:
        print(refusal)
        return 0
    require_onboarded(ws.config, "push")
    targets, terms = _remote_stores(ws)
    if not targets:
        print("nothing to push: no store on this machine has a remote.")
        print("  That is the documented state for the sensitive tier, which is local by design.")
        return 0
    return 1 if sum(_push_one(store, terms, args) for store in targets) else 0


def local_only(cfg: Config) -> str | None:
    """The message for a machine set to `sync = "off"`, or None when it may reach a remote."""
    if cfg.sync != SYNC_OFF:
        return None
    return (
        f'nothing sent: this machine is set to sync = "off" in {cfg.path}, so no command reaches a remote.\n'
        '  To work on several machines: plans.py join <url> --dry-run, then config set sync "manual" or "auto".'
    )


def _remote_stores(ws: Workspace) -> tuple[list[Store], list[str]]:
    """The stores that have a remote, and the private terms a push of any of them is scanned for."""
    cfg = ws.config
    ws.require_routable()
    stores = [store for store in cfg.stores() if store.path.expanduser().is_dir()]
    if not stores:
        raise PlanError("no plans store exists on this machine yet — run: plans.py install")
    targets = [store for store in stores if git(["remote"], store.path.expanduser())]
    terms = ws.private_terms
    # Empty is vacuous only on a machine nobody classified. Once onboarding is finished it is the
    # user's answer — every root open, no extra names — and refusing would make a personal machine
    # unable to publish at all, which is what it did on 2026-11-25 until this line.
    if targets and not terms and not cfg.onboarded:
        raise PlanError(
            "no private terms could be derived, so the scan would pass vacuously. Set "
            f"public_roots (and [private] extra) in {cfg.path} before pushing a store."
        )
    return targets, terms


def _push_one(store: Store, terms: list[str], args: argparse.Namespace, *, header: bool = True) -> bool:
    """Scan and push one store. True when it did not publish and should have."""
    root = store.path.expanduser()
    if header:
        print(f"store:     {root}  [{store.tier}]")
    ahead = outgoing_range(root)
    if ahead is None:
        print("           nothing to push — the remote already has this branch's tip\n")
        return False
    span, count, tip = ahead
    print(f"outgoing:  {count} commit(s) — scanning {span}, pinned at {tip[:12]}")
    listed = (git(["log", "--format=%h %s", *span.split()], root) or "").splitlines()
    for line in listed[:PUSH_LISTED_COMMITS]:
        print(f"  {line}")
    if len(listed) > PUSH_LISTED_COMMITS:
        print(f"  ... {len(listed) - PUSH_LISTED_COMMITS} more")

    # `--cc`: plain `-p` prints no diff at all for a merge commit, so text a conflict resolution
    # introduced would be published unscanned. The combined diff shows exactly the hunks that differ
    # from every parent, which is what the merge itself added.
    try:
        outgoing = git_for_scan(["log", *span.split(), "-p", "--cc", "--text"], root)
    except PlanError as exc:
        print(f"REFUSED:   {exc}\n")
        return True
    hits = list(scan_text(outgoing, terms))
    if hits:
        for hit in hits[: args.samples]:
            print(f"  {span}:{hit.line}: [{hit.term}] {hit.text[:150]}")
        if len(hits) > args.samples:
            print(f"  ... {len(hits) - args.samples} more (raise --samples to see them)")
        print(f"\nREFUSED: {len(hits)} private name(s) in what this push would publish.")
        print("         A push cannot be taken back by a later edit — the content stays in the")
        print("         history, and a repo's history is as readable as its tip. Redact and")
        print("         rewrite those commits, or add a generic term to [private] ignore.\n")
        return True
    print(f"scanned:   clean, against {len(terms)} private term(s)")
    if args.dry_run:
        print("dry run:   not pushing\n")
        return False
    return _publish(root, tip)


def _publish(root: Path, tip: str) -> bool:
    """Push exactly `tip` and report it. True when it did not publish and should have."""
    try:
        command, track = push_command(root, tip)
    except PlanError as exc:
        print(f"REFUSED:   {exc}\n")
        return True
    failure = _run_push(command, root)
    if failure is not None:
        print(f"FAILED:    git {' '.join(command)} did not succeed")
        for line in failure.splitlines():
            print(f"  {line}")
        print()
        return True
    if track is not None and git(track, root) is None:
        print(f"pushed:    ok, but setting the upstream failed — run: git -C {root} {' '.join(track)}\n")
        return False
    later = git(["rev-list", "--count", f"{tip}..HEAD"], root)
    print("pushed:    ok")
    if later and later != "0":
        print(f"           {later} commit(s) landed after the scan and stay local for the next push")
    print()
    return False


# Enough to recognise another session's commits in an ordinary push, without a first push of a
# whole store's history printing hundreds of lines.
PUSH_LISTED_COMMITS = 20


def _run_push(command: list[str], repo: Path) -> str | None:
    """None when the push succeeded, else what git said about why it did not.

    Not `git()`, which folds every failure into None: a push failing is the one case here where
    git's stderr is the whole answer. Confirmed 2026-09-28: a store push printed `FAILED` and
    nothing else while a parallel session was committing into the same store, and the cause could
    only be guessed at, because the line that would have said was dropped.
    """
    try:
        done = subprocess.run(
            ["git", *command],
            cwd=repo,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=PUSH_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return f"timed out after {PUSH_TIMEOUT}s"
    except OSError as exc:
        return str(exc)
    if done.returncode == 0:
        return None
    return done.stderr.strip() or done.stdout.strip() or f"exit {done.returncode}, and git printed nothing"


PUSH_TIMEOUT = 120


def push_command(repo: Path, tip: str) -> tuple[list[str], list[str] | None]:
    """The push that publishes exactly `tip`, and the upstream command a first push also needs.

    **The refspec names the scanned commit, never the branch.** A bare `git push` publishes whatever
    `HEAD` is at the moment it runs, and every session on the machine commits into one store, so a
    commit landing between the scan and the push went out unscanned. Found 2026-09-28 reading this
    function after a push failed in exactly that window: had it succeeded, a parallel session's
    commit would have been published without passing the gate. Pinned, that commit stays local and
    the next push scans it.

    A branch with no upstream is resolved only when there is exactly one remote — with several,
    which one publishes a store is a decision, and a store going to the wrong remote is the failure
    this whole scan exists to prevent. `--set-upstream` records nothing when the source is a SHA,
    so the tracking is set as a second command after the push instead.
    """
    branch = git(["rev-parse", "--abbrev-ref", "HEAD"], repo)
    if not branch or branch == "HEAD":
        raise PlanError("this store is on a detached HEAD — check out a branch before pushing")
    if git(["rev-parse", "--abbrev-ref", "@{upstream}"], repo) is not None:
        remote = git(["config", f"branch.{branch}.remote"], repo) or "origin"
        merge = git(["config", f"branch.{branch}.merge"], repo) or f"refs/heads/{branch}"
        return ["push", remote, f"{tip}:{merge}"], None
    remotes = [line for line in (git(["remote"], repo) or "").splitlines() if line.strip()]
    if len(remotes) != 1:
        named = ", ".join(remotes) or "none"
        raise PlanError(
            f"{branch} has no upstream and this store has {len(remotes)} remotes ({named}), so which "
            f"one publishes it is your decision: git -C {repo} push --set-upstream <remote> {branch}"
        )
    push = ["push", remotes[0], f"{tip}:refs/heads/{branch}"]
    return push, ["branch", f"--set-upstream-to={remotes[0]}/{branch}", branch]


def push_remote(repo: Path) -> str | None:
    """Where git would push a branch that has no upstream, or None when only the user can say."""
    branch = git(["rev-parse", "--abbrev-ref", "HEAD"], repo)
    remotes = (git(["remote"], repo) or "").split()
    named = (f"branch.{branch}.pushRemote", "remote.pushDefault")
    chosen = next(filter(None, (git(["config", key], repo) for key in named)), None)
    if chosen or len(remotes) == 1:
        return chosen or remotes[0]
    return "origin" if "origin" in remotes else None


def outgoing_range(repo: Path) -> tuple[str, int, str] | None:
    """What a push would publish — a rev range, a count and the pinned tip — or None for nothing.

    The range ends at a SHA read once, not at `HEAD`, so the scan, the listing and the push all
    describe the same commits however many other sessions commit meanwhile; see `push_command`.

    A branch with no upstream, or a detached HEAD, publishes what no branch of the remote it goes to
    holds. Only of that remote: a commit that a private mirror has is still new to a public one. Until
    2026-12-26 its whole history counted, which took 134 s on a new branch of an old repo and failed on
    hits published long before. Where that remote has no branch here, or cannot be told, everything is
    outgoing: `--all` rather than the current branch, because scanning only one ref would report clean
    about a branch nobody looked at.
    """
    tip = git(["rev-parse", "HEAD"], repo)
    if not tip:
        return None
    if git(["rev-parse", "--abbrev-ref", "@{upstream}"], repo) is None:
        remote = push_remote(repo)
        known = remote and git(["for-each-ref", "--count=1", f"refs/remotes/{remote}/"], repo)
        span = f"{tip} --not --remotes={remote}" if known else "--all"
    else:
        span = f"@{{upstream}}..{tip}"
    count = git(["rev-list", "--count", *span.split()], repo)
    return (span, int(count), tip) if count and count != "0" else None


# --------------------------------------------------------------------------------------------
# syncing a store across machines
#
# Plain git against whatever remote the store has — no host API, so any git remote works: GitHub,
# another host, a bare repository on a NAS. How it behaves is in this skill's SKILL.md under
# "Several machines"; why, and what was measured, in references/design-rationale.md under "Why
# stores sync with plain git, inside the commands".

FETCH_TIMEOUT = 30
STALE_FETCH_HOURS = 24
# The suffix a plan gets when two machines filed the same date and topic with different contents.
LOCAL_COPY_SUFFIX = "local"


class GitRun(NamedTuple):
    """A git command's outcome with everything it printed, for the commands whose error is the answer."""

    ok: bool
    output: str


def run_git(args: list[str], repo: Path, timeout: int = PUSH_TIMEOUT) -> GitRun:
    try:
        done = subprocess.run(
            ["git", *args],
            cwd=repo,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return GitRun(ok=False, output=f"timed out after {timeout}s")
    except OSError as exc:
        return GitRun(ok=False, output=str(exc))
    return GitRun(ok=done.returncode == 0, output=(done.stdout + done.stderr).strip())


def git_show(repo: Path, spec: str) -> str | None:
    """A blob's exact text — `git()` strips its output, and a plan's trailing newline is content."""
    try:
        done = subprocess.run(["git", "show", spec], cwd=repo, capture_output=True, check=False, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.decode("utf-8", errors="replace") if done.returncode == 0 else None


class Upstream(NamedTuple):
    remote: str
    branch: str

    @property
    def ref(self) -> str:
        return f"refs/remotes/{self.remote}/{self.branch}"


def store_upstream(root: Path) -> Upstream | None:
    """The remote branch this store syncs with: its tracking branch, else its one remote's same name."""
    local = git(["symbolic-ref", "--short", "-q", "HEAD"], root)
    if not local:
        return None
    remote = git(["config", f"branch.{local}.remote"], root)
    merge = git(["config", f"branch.{local}.merge"], root)
    if remote and merge:
        return Upstream(remote, merge.removeprefix("refs/heads/"))
    remotes = sorted(remote_urls(root))
    return Upstream(remotes[0], local) if len(remotes) == 1 else None


@dataclass(frozen=True)
class Pulled:
    """What bringing a remote's commits into a store did.

    `state` is one of: no-remote, remote-empty, up-to-date, fast-forward, merged, skipped (another
    session has staged work, so nothing was merged), conflict (merge aborted, nothing changed) or
    failed.
    """

    state: str
    detail: str = ""
    resolved: tuple[str, ...] = ()
    unresolved: tuple[str, ...] = ()
    commit: str = ""  # the merge commit made, when one was

    @property
    def blocks_push(self) -> bool:
        return self.state in ("skipped", "conflict", "failed")


def pull_store(root: Path) -> Pulled:
    """Fetch the store's remote and merge it in, resolving the conflicts that are known to be safe."""
    upstream = store_upstream(root)
    if upstream is None:
        # A detached HEAD has no branch to sync, which is not having no remote: it was reported as
        # "no remote — nothing to bring in" (2026-12-09). Failed, so nothing is pushed from it either.
        if remote_urls(root) and git(["symbolic-ref", "-q", "HEAD"], root) is None:
            return Pulled("failed", f"{root} has a detached HEAD — check out its branch, then sync again")
        return Pulled("no-remote")
    fetched = run_git(["fetch", "--quiet", upstream.remote], root, FETCH_TIMEOUT)
    if not fetched.ok:
        return Pulled("failed", f"could not fetch {upstream.remote}: {fetched.output}")
    return merge_upstream(root, upstream.ref, unrelated=False)


def merge_in_progress(root: Path) -> bool:
    return git(["rev-parse", "--verify", "--quiet", "MERGE_HEAD"], root) is not None


def merge_upstream(root: Path, ref: str, *, unrelated: bool) -> Pulled:
    """Merge `ref` into the store's branch, never leaving the shared working tree mid-merge.

    Merge rather than rebase: every session on the machine commits into this one store, and a rebase
    rewrites commits another session may be about to push. `--no-commit`, so the known conflicts and
    the link table are settled before the merge commit exists; anything else aborts the merge,
    because a store left mid-merge blocks every other session working in it.
    """
    if git(["rev-parse", "--verify", "--quiet", ref], root) is None:
        return Pulled("remote-empty", "the remote has no commits on this branch yet; the first push creates it")
    head = git(["rev-parse", "--verify", "--quiet", "HEAD"], root)
    if head and git(["merge-base", "--is-ancestor", ref, "HEAD"], root) is not None:
        return Pulled("up-to-date")
    # `git merge` refuses outright when the index differs from HEAD, so another session's staged
    # work is a reason to wait, not a failure — that session's own commit will clear it.
    if head and git(["diff", "--cached", "--quiet"], root) is None:
        return Pulled("skipped", "another session has staged work in this store; nothing was merged — sync again later")
    extra = ["--allow-unrelated-histories"] if unrelated else []
    merged = run_git(["merge", "--no-edit", "--no-commit", *extra, ref], root)
    if not merge_in_progress(root):
        return Pulled("fast-forward") if merged.ok else Pulled("failed", merged.output)
    return _finish_merge(root, merged.output)


def _finish_merge(root: Path, output: str) -> Pulled:
    resolved: list[str] = []
    unresolved: list[str] = []
    for path, stages in sorted(unmerged_paths(root).items()):
        how = resolve_conflict(root, path, stages)
        if how:
            resolved.append(f"{path}: {how}")
        else:
            unresolved.append(path)
    if not unresolved:
        resolved += reconcile_links(root)
    if unresolved:
        run_git(["merge", "--abort"], root)
        return Pulled("conflict", output, tuple(resolved), tuple(unresolved))
    done = run_git(["commit", "--no-edit", "--quiet"], root)
    if not done.ok:
        run_git(["merge", "--abort"], root)
        return Pulled("failed", f"could not commit the merge: {done.output}")
    return Pulled("merged", "", tuple(resolved), commit=git(["rev-parse", "HEAD"], root) or "")


def unmerged_paths(root: Path) -> dict[str, set[int]]:
    """Each conflicted path and which of its three stages exist: 1 base, 2 this machine, 3 the remote."""
    found: dict[str, set[int]] = {}
    for line in (git(["ls-files", "--unmerged"], root) or "").splitlines():
        meta, _, path = line.partition("\t")
        found.setdefault(path, set()).add(int(meta.split()[2]))
    return found


def resolve_conflict(root: Path, path: str, stages: set[int]) -> str:
    """Settle one conflicted path, saying how — or "" when it is not one of the known-safe cases.

    The cases are the ones read from the store's tracked files before sync was written (see
    references/design-rationale.md, "Why stores sync with plain git, inside the commands"): the
    link table, the two generated files, an edit against a deletion, two filings of one name, and
    two edits of one plan whose `updated:` line differs. Each keeps every side's content; none picks
    a winner between two pieces of writing.
    """
    if path == LINKS_FILE:
        return "merged by repository identity"  # written by `reconcile_links` once the rest is settled
    if path in (STORE_README_FILE, GITATTRIBUTES_FILE):
        return _take_side(root, path, 3 if 3 in stages else 2, "generated by install; kept the remote's copy")
    if stages == {1, 2}:
        return _take_side(root, path, 2, "edited here and deleted on the remote; kept the edit")
    if stages == {1, 3}:
        return _take_side(root, path, 3, "deleted here and edited on the remote; kept the edit")
    if not path.endswith(".md"):
        return ""
    if stages == {2, 3}:
        return _keep_both(root, path)
    if stages == {1, 2, 3}:
        return _merge_dates(root, path)
    return ""


def _take_side(root: Path, path: str, stage: int, how: str) -> str:
    text = git_show(root, f":{stage}:{path}")
    if text is None:
        return ""
    target = root / path
    target.write_text(text, encoding="utf-8", newline="\n")
    return how if git(["add", "--", path], root) is not None else ""


def _keep_both(root: Path, path: str) -> str:
    """Two machines filed one date and topic: the remote's keeps the name, this machine's is renamed."""
    ours, theirs = git_show(root, f":2:{path}"), git_show(root, f":3:{path}")
    if ours is None or theirs is None:
        return ""
    target = root / path
    sibling = _free_sibling(target)
    target.write_text(theirs, encoding="utf-8", newline="\n")
    sibling.write_text(ours, encoding="utf-8", newline="\n")
    rel = sibling.relative_to(root).as_posix()
    if git(["add", "--", path, rel], root) is None:
        return ""
    return f"filed on both machines with different contents; the remote's kept the name, this one is {sibling.name}"


def _free_sibling(path: Path) -> Path:
    candidate = path.with_name(f"{path.stem}-{LOCAL_COPY_SUFFIX}{path.suffix}")
    number = 2
    while candidate.exists():
        candidate = path.with_name(f"{path.stem}-{LOCAL_COPY_SUFFIX}-{number}{path.suffix}")
        number += 1
    return candidate


UPDATED_LINE_RE = re.compile(r"(?m)^updated:.*$")


def _merge_dates(root: Path, path: str) -> str:
    """Two edits of one plan: set `updated:` to the later date on all three sides, then merge the rest.

    Every edit rewrites that line, so without this two machines editing different sections of one
    plan always conflict on it. Whatever still conflicts after it is real, and stays unresolved.
    """
    texts = [git_show(root, f":{stage}:{path}") for stage in (1, 2, 3)]
    base, ours, theirs = texts
    if base is None or ours is None or theirs is None:
        return ""
    dates = [parse_frontmatter(text).get("updated", "") for text in (ours, theirs)]
    latest = max(dates)
    if not latest:
        return ""
    dated = [UPDATED_LINE_RE.sub(f"updated: {latest}", text, count=1) for text in (ours, base, theirs)]
    merged = merge_file(root, dated)
    if merged is None:
        return ""
    (root / path).write_text(merged, encoding="utf-8", newline="\n")
    if git(["add", "--", path], root) is None:
        return ""
    return f"edited on both machines; merged, with updated: set to the later date, {latest}"


def merge_file(root: Path, texts: list[str]) -> str | None:
    """`git merge-file` over (ours, base, theirs): the merged text, or None if anything conflicts.

    Its own call rather than `run_git`, because the merged text is stdout alone — stderr carries
    warnings, and `run_git` joins the two and strips the trailing newline a plan ends with.
    """
    with tempfile.TemporaryDirectory() as tmp:
        files = [Path(tmp) / name for name in ("ours", "base", "theirs")]
        for file, text in zip(files, texts, strict=True):
            file.write_text(text, encoding="utf-8", newline="\n")
        try:
            done = subprocess.run(
                ["git", "merge-file", "-p", *(str(file) for file in files)],
                cwd=root,
                capture_output=True,
                check=False,
                timeout=15,
            )
        except (OSError, subprocess.SubprocessError):
            return None
    return done.stdout.decode("utf-8") if done.returncode == 0 else None


def reconcile_links(root: Path) -> list[str]:
    """Rewrite the link table as the union of both sides, compared by repository identity.

    Run on every merge, conflicted or not. Git's line merge cannot see that two spellings differing
    only in letter case are one repository, so a clean merge can still leave one identity naming two
    folders. Here the remote's folder wins, and this machine's plans in the other folder move into it.
    """
    ours, theirs = git_show(root, f"HEAD:{LINKS_FILE}"), git_show(root, f"MERGE_HEAD:{LINKS_FILE}")
    if ours is None or theirs is None:
        return []
    try:
        ours_entries = {str(k): str(v) for k, v in tomllib.loads(ours).items()}
        entries = {str(k): str(v) for k, v in tomllib.loads(theirs).items()}
    except tomllib.TOMLDecodeError:
        return []
    moves: list[tuple[str, str]] = []
    for spelled, folder in ours_entries.items():
        key = identity_key(spelled)
        match = next((other for other in entries.items() if identity_key(other[0]) == key), None)
        if match is None:
            entries[spelled] = folder
        elif match[1] != folder:
            moves.append((folder, match[1]))
    table = Links(Store(SHAREABLE, root, "merge"), entries)
    write_links(table)
    git(["add", "--", LINKS_FILE], root)
    notes = [f"{LINKS_FILE}: one repository linked to two folders; kept {target}" for _, target in moves]
    for source, target in moves:
        notes += _move_folder(root, source, target, entries)
    return notes


def _move_folder(root: Path, source: str, target: str, entries: dict[str, str]) -> list[str]:
    """Move this machine's plans from `source` into the folder the remote links the repository to."""
    if source in entries.values():
        return [f"{source}: still linked to another repository, so nothing was moved — plans.py links fix"]
    notes: list[str] = []
    for rel in (git(["ls-files", "--", source], root) or "").splitlines():
        destination = root / target / Path(rel).relative_to(source)
        if destination.exists():
            destination = _free_sibling(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        moved = run_git(["mv", "--", rel, destination.relative_to(root).as_posix()], root)
        notes.append(f"{rel}: moved to {destination.relative_to(root).as_posix()}" if moved.ok else f"{rel}: NOT moved")
    return notes


def print_pulled(pulled: Pulled, *, quiet: bool = False) -> None:
    """One line per outcome; `quiet` drops the outcomes that changed nothing, for session start."""
    words = {
        "no-remote": "no remote — nothing to bring in",
        "remote-empty": pulled.detail,
        "up-to-date": "already has everything the remote has",
        "fast-forward": "fast-forwarded to the remote",
        "merged": "merged the remote's commits",
        "skipped": pulled.detail,
        "conflict": "CONFLICT: the merge was aborted and nothing changed",
        "failed": f"FAILED: {pulled.detail}",
    }
    if quiet and pulled.state in ("no-remote", "up-to-date", "remote-empty"):
        return
    print(f"pulled:    {words.get(pulled.state, pulled.state)}")
    if pulled.commit:
        # The receipt line `session-harvest`'s `filed` attributes a store commit by.
        print(f"committed: {pulled.commit[:12]}  merge of the remote's commits")
    for line in pulled.resolved:
        print(f"  resolved   {line}")
    for path in pulled.unresolved:
        print(f"  unresolved {path} — edit it on one machine, sync, then sync the other")


def sync_store(store: Store, terms: list[str], args: argparse.Namespace) -> bool:
    """Bring the remote in, then push through the usual scan. True when it should have and did not."""
    root = store.path.expanduser()
    print(f"store:     {root}  [{store.tier}]")
    pulled = pull_store(root)
    print_pulled(pulled)
    if pulled.blocks_push:
        print("           not pushed\n")
        return pulled.state != "skipped"
    return _push_one(store, terms, args, header=False)


def cmd_sync(args: argparse.Namespace, ws: Workspace) -> int:
    """Fetch, merge and push every store that has a remote, scanning what the push publishes."""
    if (refusal := local_only(ws.config)) is not None:
        print(refusal)
        return 0
    require_onboarded(ws.config, "sync")
    targets, terms = _remote_stores(ws)
    if not targets:
        print("nothing to sync: no store on this machine has a remote — plans.py join <url> --dry-run")
        return 0
    return 1 if sum(sync_store(store, terms, args) for store in targets) else 0


def auto_sync_after_commit(ws: Workspace, repo: Path, args: argparse.Namespace) -> None:
    """With `sync = "auto"`, a store commit is synced straight after. A failure never undoes the commit."""
    cfg = ws.config
    if cfg.sync != SYNC_AUTO or getattr(args, "no_sync", False) or not is_store(cfg, repo):
        return
    store = next(store for store in cfg.stores() if store.path.expanduser().resolve() == repo.resolve())
    if not git(["remote"], repo):
        return
    print()
    if not cfg.onboarded:
        # The commit is local and stands; only the publish waits, and it says why rather than failing.
        print("note:      not synced — this machine's onboarding is unfinished (plans.py install --explain)")
        return
    sync_args = argparse.Namespace(dry_run=False, samples=20)
    if sync_store(store, ws.private_terms, sync_args):
        print("WARNING:   the commit stands; the sync did not finish — plans.py sync says why")


def refresh_stores(ws: Workspace) -> None:
    """At session start: with `auto`, bring every store's remote in; with `manual`, say when it is stale.

    Printed to stderr, so `absorb --json` stays one JSON document on stdout.
    """
    cfg = ws.config
    if cfg.sync == SYNC_OFF:
        return
    for store in cfg.stores():
        root = store.path.expanduser()
        if not is_git_repo(root) or not git(["remote"], root):
            continue
        if cfg.sync == SYNC_AUTO:
            _refresh_one(root)
        elif (age := hours_since_fetch(root)) is None or age >= STALE_FETCH_HOURS:
            when = "never" if age is None else f"{age} hour(s) ago"
            print(f"note: {root} was last fetched {when} (sync = manual) — plans.py sync", file=sys.stderr)


def _refresh_one(root: Path) -> None:
    pulled = pull_store(root)
    if pulled.state in ("no-remote", "up-to-date", "remote-empty"):
        return
    with contextlib.redirect_stdout(sys.stderr):
        print(f"store:     {root}")
        print_pulled(pulled)
        if pulled.state in ("failed", "skipped", "conflict"):
            print("           read the local copy — plans filed on another machine may not show yet")


def hours_since_fetch(root: Path) -> int | None:
    """Whole hours since this store last fetched, from `FETCH_HEAD`'s timestamp; None if it never has."""
    git_dir = git(["rev-parse", "--absolute-git-dir"], root)
    if not git_dir:
        return None
    fetch_head = Path(git_dir) / "FETCH_HEAD"
    if not fetch_head.exists():
        return None
    return int((time.time() - fetch_head.stat().st_mtime) // 3600)


def sync_state(root: Path) -> str:
    """Behind and ahead of the remote as of the last fetch, and when that was — for `doctor`."""
    upstream = store_upstream(root)
    # `rev-list` fails on an upstream ref that was never fetched, which is the case a separate
    # `rev-parse --verify` used to test for at the price of one more subprocess.
    counts = git(["rev-list", "--left-right", "--count", f"{upstream.ref}...HEAD"], root) if upstream else None
    if not counts:
        return ""
    behind, _, ahead = counts.partition("\t")
    age = hours_since_fetch(root)
    fetched = "never fetched" if age is None else f"fetched {age}h ago"
    return f"{behind} behind, {ahead} ahead, {fetched}"


# Joining a remote, once per machine. Decided 2026-11-25: the skill may add the store's remote, but
# only on a URL the user has confirmed, and joining never loses a local plan — a store that already
# holds plans is merged with the remote's history rather than replaced by it.

JOIN_CLONE, JOIN_ADOPT, JOIN_ALREADY = "clone", "adopt", "already joined"


def join_state(root: Path, url: str) -> str:
    """Which of the joining cases this store is in. Raises when joining would mean guessing."""
    if not root.exists() or not any(root.iterdir()):
        return JOIN_CLONE
    if not is_git_repo(root):
        raise PlanError(f"{root} exists and is not a git repository — nothing here can say what it holds")
    urls = remote_urls(root)
    if url in urls.values():
        return JOIN_ALREADY if _shares_history(root) else JOIN_ADOPT
    if urls:
        listed = ", ".join(f"{name} = {value}" for name, value in sorted(urls.items()))
        raise PlanError(
            f"{root} already has a remote ({listed}), not {url}. Which one is right is your call; "
            "nothing was changed. Remove the one that is wrong with git remote remove, then join again."
        )
    return JOIN_ADOPT


def _shares_history(root: Path) -> bool:
    """Whether the store's branch and its remote's have a common commit — or nothing to compare yet."""
    upstream = store_upstream(root)
    if upstream is None or git(["rev-parse", "--verify", "--quiet", upstream.ref], root) is None:
        return True
    if git(["rev-parse", "--verify", "--quiet", "HEAD"], root) is None:
        return False
    return git(["merge-base", "HEAD", upstream.ref], root) is not None


def remote_default_branch(root: Path, url: str) -> str | None:
    """The branch the remote's HEAD names, or None for an empty remote. Raises when it is unreachable."""
    listed = run_git(["ls-remote", "--symref", url, "HEAD"], root if root.is_dir() else Path.cwd(), FETCH_TIMEOUT)
    if not listed.ok:
        raise PlanError(f"cannot read {url}: {listed.output}")
    for line in listed.output.splitlines():
        if line.startswith("ref: refs/heads/"):
            return line.removeprefix("ref: refs/heads/").split("\t")[0]
    return None


class JoinPreview(NamedTuple):
    """What adopting a remote would do, read before anything in the store changes."""

    only_here: list[str]
    only_remote: list[str]
    both_differ: list[str]
    untracked_clashes: list[str]
    outgoing: int
    # Paths that differ only in letter case across both sides together. Two files on Linux, one on a
    # case-insensitive filesystem — Windows and macOS by default — where the checkout keeps one and
    # reports the other as modified, so a plan silently goes missing on that machine.
    case_clashes: list[list[str]]


def case_clashes(paths: Iterable[str]) -> list[list[str]]:
    groups: dict[str, set[str]] = {}
    for path in paths:
        groups.setdefault(path.casefold(), set()).add(path)
    return sorted(sorted(group) for group in groups.values() if len(group) > 1)


def _tree(root: Path, rev: str) -> dict[str, str]:
    listed = git(["ls-tree", "-r", rev], root) or ""
    found: dict[str, str] = {}
    for line in listed.splitlines():
        meta, _, path = line.partition("\t")
        found[path] = meta.split()[2]
    return found


def preview_join(root: Path, url: str, branch: str | None) -> JoinPreview:
    """Fetch the remote into `FETCH_HEAD` only — no branch, remote or file changes — and compare."""
    remote: dict[str, str] = {}
    if branch:
        fetched = run_git(["fetch", "--quiet", url, branch], root, FETCH_TIMEOUT)
        if not fetched.ok:
            raise PlanError(f"cannot fetch {url}: {fetched.output}")
        remote = _tree(root, "FETCH_HEAD")
    has_head = git(["rev-parse", "--verify", "--quiet", "HEAD"], root) is not None
    here = _tree(root, "HEAD") if has_head else {}
    untracked = (git(["ls-files", "--others", "--exclude-standard"], root) or "").splitlines()
    count = git(["rev-list", "--count", "HEAD"], root) if has_head else "0"
    return JoinPreview(
        only_here=sorted(path for path in here if path not in remote),
        only_remote=sorted(path for path in remote if path not in here),
        both_differ=sorted(path for path in here if path in remote and here[path] != remote[path]),
        untracked_clashes=sorted(path for path in untracked if path in remote),
        outgoing=int(count or "0"),
        case_clashes=case_clashes({*here, *remote}),
    )


def _blocking_untracked(preview: JoinPreview) -> list[str]:
    """Untracked files the merge would overwrite that are not regenerable — a plan never committed."""
    return [path for path in preview.untracked_clashes if path not in (STORE_README_FILE, GITATTRIBUTES_FILE)]


def _print_join_preview(root: Path, url: str, branch: str | None, preview: JoinPreview) -> None:
    print(f"store:     {root}")
    print(f"remote:    {url}  (branch {branch or '— none yet, the remote is empty'})")
    local = git(["symbolic-ref", "--short", "HEAD"], root)
    if branch and local and local != branch:
        print(f"branch:    this store's {local} is renamed to {branch}, the remote's, before merging")
    plans_here = [path for path in preview.only_here if path.endswith(".md")]
    print(f"only here: {len(plans_here)} plan file(s), kept and added to the remote's")
    print(f"only there: {len([path for path in preview.only_remote if path.endswith('.md')])} plan file(s), brought in")
    for path in preview.both_differ:
        print(f"  differs  {path}: {_predicted(path)}")
    for path in preview.untracked_clashes:
        regenerable = path in (STORE_README_FILE, GITATTRIBUTES_FILE)
        print(f"  untracked {path}: {'removed, the remote copy replaces it' if regenerable else 'BLOCKS the join'}")
    for group in preview.case_clashes:
        print(f"  case     {' / '.join(group)}: one file on Windows or macOS — rename one first")
    print(f"publishes: {preview.outgoing} local commit(s) on the next sync, after the private-name scan")


DEVICE_JOIN_NOTES = {
    CONTRACTOR: "this is the shareable store; the sensitive one never joins anything",
    WORK: "this machine's one store, which may only join a destination in sanctioned_remotes",
    PERSONAL_DEVICE: "this machine's one store, holding only your own work, so any remote you confirm",
}


def _predicted(path: str) -> str:
    if path == LINKS_FILE:
        return "merged by repository identity"
    if path in (STORE_README_FILE, GITATTRIBUTES_FILE):
        return "generated; the remote's copy is kept"
    if path.endswith(".md"):
        return "both kept — merged if both edited one plan, else this machine's is renamed -local"
    return "may conflict; the join stops there and changes nothing"


def cmd_join(args: argparse.Namespace, ws: Workspace) -> int:
    """Tie this machine's store to a remote the user has confirmed, without losing a local plan."""
    cfg = ws.config
    require_onboarded(cfg, "join")
    store = cfg.store
    root = store.path.expanduser()
    # First, before anything else is read: which store may go where depends on the kind of machine,
    # and the next machine to join may not be a personal one.
    print(f"device:    {cfg.device} — {DEVICE_JOIN_NOTES[cfg.device]}")
    if store.tier == SINGLE and not remote_is_sanctioned(args.url, cfg.sanctioned_remotes):
        raise PlanError(
            f"{args.url} is not covered by sanctioned_remotes, and this work device's store may only "
            "go to a destination recorded there: config set sanctioned_remotes '[\"<host>/<owner>\"]'"
        )
    state = join_state(root, args.url)
    if state == JOIN_ALREADY:
        print(f"{root} is already joined to {args.url} — plans.py sync brings it up to date")
        return 0
    if state == JOIN_CLONE:
        return _join_by_clone(root, args)
    branch = remote_default_branch(root, args.url)
    preview = preview_join(root, args.url, branch)
    _print_join_preview(root, args.url, branch, preview)
    if blocking := _blocking_untracked(preview):
        raise PlanError(
            f"{', '.join(blocking)} exist here uncommitted and on the remote too; joining would overwrite "
            "them. Commit them with plans.py commit first, then join again. Nothing was changed."
        )
    if args.dry_run:
        print("\ndry run:   nothing changed except fetched objects. Run again without --dry-run to join.")
        return 0
    return _adopt(root, args, branch, preview)


def _join_by_clone(root: Path, args: argparse.Namespace) -> int:
    print(f"store:     {root} — absent or empty, so the remote is cloned into it")
    print(f"remote:    {args.url}")
    if args.dry_run:
        print("dry run:   nothing changed")
        return 0
    cloned = run_git(["clone", "--quiet", "--origin", args.remote_name, args.url, str(root)], Path.cwd(), PUSH_TIMEOUT)
    if not cloned.ok:
        raise PlanError(f"could not clone {args.url}: {cloned.output}")
    print("cloned:    ok — next: plans.py install, which adds anything this machine still lacks")
    return 0


def _adopt(root: Path, args: argparse.Namespace, branch: str | None, preview: JoinPreview) -> int:
    name = args.remote_name
    if args.url not in remote_urls(root).values():
        added = run_git(["remote", "add", name, args.url], root)
        if not added.ok:
            raise PlanError(f"could not add the remote: {added.output}")
    print(f"\nremote:    added as {name}")
    if branch is None:
        print("next:      plans.py sync — the remote is empty, so the first sync publishes this store")
        return 0
    fetched = run_git(["fetch", "--quiet", name], root, FETCH_TIMEOUT)
    if not fetched.ok:
        raise PlanError(f"could not fetch {name}: {fetched.output}")
    _rename_branch(root, branch)
    for path in preview.untracked_clashes:
        (root / path).unlink()
    pulled = merge_upstream(root, f"refs/remotes/{name}/{branch}", unrelated=True)
    print_pulled(pulled)
    if pulled.blocks_push:
        print("next:      resolve the unresolved paths above, then plans.py join again")
        return 1
    run_git(["branch", f"--set-upstream-to={name}/{branch}"], root)
    print(f"next:      plans.py sync — scans and publishes {preview.outgoing} local commit(s)")
    return 0


def _rename_branch(root: Path, branch: str) -> None:
    """Take the remote's branch name, so the first push does not create a second branch there."""
    local = git(["symbolic-ref", "--short", "HEAD"], root)
    if not local or local == branch:
        return
    if git(["rev-parse", "--verify", "--quiet", "HEAD"], root) is None:
        git(["symbolic-ref", "HEAD", f"refs/heads/{branch}"], root)
    else:
        git(["branch", "-m", local, branch], root)
    print(f"branch:    renamed {local} to {branch}")


def cmd_migrate(args: argparse.Namespace, ws: Workspace) -> int:
    """Consolidate a session's plans and loose documents into one plan, and prove nothing was lost.

    The lossy summary is the failure mode, and it is silent: the output reads as finished whether or
    not half the reasoning survived. Reported by this user 2026-09-22 after hitting it twice in one
    day on another machine. So the shape is gather → check → finish rather than one call: the middle
    step is the only one that can catch what the first two cannot see.
    """
    if args.action == "ledger":
        return migrate_ledger(args, ws)
    if not args.target:
        raise PlanError(f"migrate {args.action} needs its target: the topic for start, the plan for check and finish")
    if args.action == "start":
        return _migrate_start(args, ws)
    if args.action == "check":
        return _migrate_check(args, ws)
    return _migrate_finish(args, ws)


def cmd_refs(args: argparse.Namespace, ws: Workspace) -> int:
    routing = ws.require_routable()
    # Resolved like every other plan argument, so a unique part of the name works; a plan already
    # retired resolves to nothing, and its literal name is still what citations spell.
    try:
        name = locate(ws.config, routing, args.file).path.name
    except PlanError:
        name = Path(args.file).name
    if args.to:
        return _redirect_refs(args, ws, routing, name)
    if args.apply:
        raise PlanError("--apply needs --to <page>: the page that takes over from the plan")
    found = _refs_here(routing, name)
    found.extend(_refs_elsewhere(ws, routing, name))

    unpushed = unpushed_summary(routing.repo_root) if routing.repo_root else None
    held = attachments_held(ws.config, routing, name)
    if args.json:
        payload: dict[str, object] = {"file": name, "references": found, "unpushed": unpushed}
        payload["attachments"] = {where: [str(path) for path in paths] for where, paths in held.items()}
        print(json.dumps(payload, indent=2))
        return 0
    for hit in found:
        print(f"{hit['where']:<6} {hit['path']}:{hit['line']}:{hit['text']}")
    print(f"\n{len(found)} reference(s) to {name}")
    _print_attachments_held(held)
    if unpushed:
        print(f"\nWARNING: {unpushed}")
        print("         Retirement deletes this plan. If the work it explains is not published,")
        print("         the change is not in the product and the reason for it is gone.")
    return 0


class Redirect(NamedTuple):
    """One line citing a retiring plan: what it becomes, or why a person has to look at it."""

    path: Path
    line: int
    before: str
    after: str | None
    why: str


# A field of a plan's frontmatter that names a plan: `doctor` and `list --ready` read these, and a
# page is no plan.
PLAN_FIELD = re.compile(r"\s*(?:status|depends_on|source_plan|migrated_from):")


def redirected(line: str, name: str, page: str, link: str | None) -> tuple[str | None, str]:
    """`line` with every citation of the plan `name` pointing at `page`, or None and why it is left.

    `link` is `page` as a Markdown link in this file has to write it, None where no link can reach it.
    Left alone is every line where the swap would make a wrong sentence rather than a dangling path:
    the kinds met while 18 plans were retired by hand on 2026-12-23.
    """
    if PLAN_FIELD.match(line):
        return None, "a plan's own field"
    if re.search(r"\bretired\b", line, re.IGNORECASE):
        return None, "says the plan is retired, which stays true"
    cited = rf"[`*\[(]*(?:[\w./-]*/)?{re.escape(name)}"
    if re.match(rf"\s*(?:(?:[-*+]|\d+\.)\s+{cited}|{cited}[`*)]*(?:,?$| \())", line):
        return None, "a list entry about the plan itself: delete it?"
    if re.search(rf"\bplan(?: is| was|:)? {cited}", line, re.IGNORECASE):
        return None, "calls it a plan: reword it"
    if page.partition("#")[0] in line:
        return None, "names the page already"
    if "\u00a7" in line:
        return None, "cites a section by number"
    in_link = re.compile(rf"\]\((?:[\w./-]*/)?{re.escape(name)}(#[^)\s]*)?\)")
    if (found := in_link.search(line)) and (link is None or found.group(1)):
        return None, "a link to a section of the plan" if found.group(1) else "a link that cannot reach the page"
    line = in_link.sub(lambda _: f"]({link})", line)
    return re.sub(rf"(?<![\w-])(?:(?:\.{{1,2}}/)*plans/)?{re.escape(name)}", lambda _: page, line), ""


def plan_redirects(paths: list[Path], name: str, page: str, repo: Path) -> list[Redirect]:
    """What `refs --to` would do to each line of `paths` that names the plan, with or without `.md`."""
    target, _, anchor = page.partition("#")
    found = []
    for path in paths:
        try:
            text = path.read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError):
            found.append(Redirect(path, 0, "", None, "not UTF-8 text"))
            continue
        inside = _inside(repo, path)
        link = None
        if inside:
            link = Path(os.path.relpath(repo / target, path.parent)).as_posix() + (f"#{anchor}" if anchor else "")
        for number, line in enumerate(text.split("\n"), start=1):
            if name in line:
                after, why = redirected(line, name, page, link)
            elif re.search(rf"{re.escape(name.removesuffix('.md'))}(?![\w-])", line):
                after, why = None, "names it without .md, or one of its attachments"
            else:
                continue
            if inside and path.resolve() == (repo / target).resolve():
                after, why = None, "the page itself"
            found.append(Redirect(path, number, line.rstrip("\r"), after and after.rstrip("\r"), why))
    return found


def apply_redirects(redirects: list[Redirect]) -> list[Path]:
    """Write the redirected lines, each file's line ends and every other line kept byte for byte."""
    changed: dict[Path, dict[int, Redirect]] = {}
    for hit in redirects:
        if hit.after is not None:
            changed.setdefault(hit.path, {})[hit.line] = hit
    for path, hits in changed.items():
        lines = path.read_bytes().decode("utf-8").split("\n")
        for number, hit in hits.items():
            lines[number - 1] = lines[number - 1].replace(hit.before, hit.after or "")
        path.write_bytes("\n".join(lines).encode("utf-8"))
    return list(changed)


def _redirect_refs(args: argparse.Namespace, ws: Workspace, routing: Routing, name: str) -> int:
    """`refs <plan> --to <page>`: a dry run unless --apply, and only where this session may write."""
    repo = routing.repo_root
    page = Path(args.to).as_posix().removeprefix("./")
    if repo is None or not (repo / page.partition("#")[0]).is_file():
        raise PlanError(f"--to {args.to}: no such file in {repo or 'this repo'}; write the page first, then redirect")
    # Asked by the stem, so that a citation without `.md` is listed too; the plan's own file never is.
    paths = [path for path in rename_citations(ws.config, routing, name.removesuffix(".md")) if path.name != name]
    redirects = plan_redirects(paths, name, page, repo)
    elsewhere = _refs_elsewhere(ws, routing, name)
    changed = apply_redirects(redirects) if args.apply else []
    if args.json:
        rows = [hit._asdict() | {"path": str(hit.path)} for hit in redirects]
        payload = {"file": name, "to": page, "redirects": rows, "applied": [str(p) for p in changed]}
        print(json.dumps(payload | {"elsewhere": elsewhere}, indent=2))
        return 0
    moved = [hit for hit in redirects if hit.after is not None]
    left = [hit for hit in redirects if hit.after is None]
    for hit in moved:
        print(f"{display_path(hit.path)}:{hit.line}\n  - {hit.before.strip()}\n  + {(hit.after or '').strip()}")
    if left:
        print("\nleft for you:")
        for hit in left:
            print(f"  {display_path(hit.path)}:{hit.line}  ({hit.why})\n    {_clip(hit.before.strip(), GIST_WIDTH)}")
    for hit in elsewhere:
        print(f"  {hit['path']}:{hit['line']}  (another repo's plan: that repo's to change)")
    done = "redirected" if args.apply else "to redirect"
    print(f"\n{len(moved)} citation(s) {done} to {page}, {len(left) + len(elsewhere)} left for you")
    if moved and not args.apply:
        print("dry run: nothing written. Read the + lines, then --apply.")
    elif moved:
        print("Read the diff and run the repo's gate: a longer path can pass a line-length rule.")
    return 0


def _refs_here(routing: Routing, name: str) -> list[dict[str, object]]:
    """Citations of `name` in this repo's tree and in its own store folder."""
    found: list[dict[str, object]] = []
    if routing.repo_root:
        # `git grep` rather than a walk: it skips .venv and build output for free. `--untracked`
        # adds files git does not track *yet* while still honouring .gitignore — without it the
        # search misses everything written in the current session, which is exactly where a
        # retirement's citations live: the successor plan and its evidence are both new that hour.
        # Measured 2026-09-02 — `refs` reported 0 while two uncommitted files named the plan.
        # Matching the bare filename, since short-form references are the easy miss.
        output = git(["grep", "-n", "-F", "--untracked", "--", name], routing.repo_root)
        for line in (output or "").splitlines():
            path, _, rest = line.partition(":")
            number, _, text = rest.partition(":")
            found.append({"where": "repo", "path": path, "line": int(number) if number.isdigit() else 0, "text": text})
    store_dir = routing.store_dir
    if store_dir and store_dir.is_dir():
        for path in sorted(store_dir.rglob("*.md")):
            for number, line in enumerate(plan_text(path, strict=False).splitlines(), start=1):
                if name in line:
                    found.append({"where": "store", "path": str(path), "line": number, "text": line.strip()})
    return found


def _inside(directory: Path, path: Path) -> bool:
    try:
        path.resolve().relative_to(directory.resolve())
    except (ValueError, OSError):
        return False
    return True


def plan_compartment(cfg: Config, path: Path) -> str | None:
    """The client root a plan file belongs to, or None for a plan outside every client's compartment."""
    clients = cfg.client_roots()
    if not clients:
        return None
    resolved = path.expanduser().resolve()
    for root in clients:
        for base in (cfg.client_store(root).path.expanduser(), cfg.projects_root / root):
            with contextlib.suppress(ValueError, OSError):
                resolved.relative_to(base.resolve())
                return root
    return None


def _refs_elsewhere(ws: Workspace, routing: Routing, name: str) -> list[dict[str, object]]:
    """Citations of `name` in every other plan on the machine this repo may read.

    `refs` searched this repo and its own store folder, and reported 0 references for a plan cited
    three times from another repo's folder (reproduced 2026-12-09). Retirement deletes the plan on
    that answer, so the search covers the family `list --scope family` reads. It stays inside one
    compartment: a session under a client's root sees only that client's plans, and any other
    session sees no client's.
    """
    cfg = ws.config
    searched = [where for where in (routing.repo_root, routing.store_dir) if where is not None]
    own = destination_root(cfg, routing.repo_root) if routing.repo_root else None
    mine = own if own in cfg.client_roots() else None
    hits: list[dict[str, object]] = []
    for scoped in ws.family_plans:
        path = scoped.plan.path
        if path.name == name or any(_inside(where, path) for where in searched):
            continue
        if plan_compartment(cfg, path) != mine:
            continue
        for number, line in enumerate(plan_text(path, strict=False).splitlines(), start=1):
            if name in line:
                hits.append({"where": scoped.repo, "path": str(path), "line": number, "text": line.strip()})
    return hits


def unpushed_summary(repo: Path) -> str | None:
    """Commits this repo has that its upstream does not — or None when there is nothing to say.

    `set-status` gates `landed` on open tags and on nothing about whether the work is **published**,
    while `landed` is the status that precedes deletion. So a plan can be landed and retired with
    the change still sitting in an unpushed commit: the change is not in the product and the
    explanation of why it was made has been deleted.

    Reported at retirement rather than gated at `landed`, deliberately. A gate would be unpassable
    for a repo with no remote — the sensitive plans store is deliberately one, permanently — so it
    would teach people to force past it, which is worse than not having it. Deletion is the
    irreversible step and therefore where the check earns its place.

    A branch with no upstream is **not** a warning: that is the normal state of a store that must
    never leave the machine, and crying wolf there is how the real case stops being read.
    """
    if not is_git_repo(repo):
        return None
    if git(["rev-parse", "--abbrev-ref", "@{upstream}"], repo) is None:
        return None
    count = git(["rev-list", "--count", "@{upstream}..HEAD"], repo)
    if not count or count == "0":
        return None
    plural = "" if count == "1" else "s"
    return f"{repo} has {count} unpushed commit{plural}"


def cmd_archive(args: argparse.Namespace, ws: Workspace) -> int:
    """Retired plans, read back out of git history.

    Retirement deletes the file everywhere, which is only a cheap rule because the file is still in
    the repository — this is the command that makes that true in practice rather than in principle.
    Nothing is written, and a plan is never restored to the working tree: what comes back is its
    content on stdout, which is what a session actually needs.
    """
    cfg = ws.config
    routing = None if args.all else ws.require_routable()
    sources = archive_sources(ws, routing)

    if args.show:
        return show_retired(ws, routing, sources, args.show)
    if args.file:
        return show_lifecycle(cfg, sources, args.file)

    entries = retired_plans(cfg, sources, args.search)
    shown = mark_live(ws, routing, [fill_details(entry) for entry in entries[: args.limit]])
    if args.json:
        print(json.dumps([_retired_payload(entry) for entry in shown], indent=2))
        return 0

    _print_sources(cfg, sources, everywhere=routing is None)
    if not shown:
        scope = f" containing {args.search!r}" if args.search else ""
        print(f"\n(no retired plan{scope} in the histories above)")
        return 0

    _print_retired_rows(shown)
    counted = f"{len(shown)} of {len(entries)}" if len(shown) < len(entries) else str(len(entries))
    print(f"\n{counted} retired plan(s)")
    print("archive --show <file> prints one back; --file <file> its whole lifecycle")
    _warn_if_private(cfg, shown)
    return 0


def _print_sources(cfg: Config, sources: list[Source], *, everywhere: bool) -> None:
    """The histories being searched. `--all` is summarised rather than listed: one line per repo is
    dozens of lines of work-repo paths before the first result."""
    stores = [source for source in sources if source.where == "store"]
    if everywhere:
        print(f"scope:   every repo under {cfg.projects_root} ({len(sources) - len(stores)})")
    else:
        for source in sources:
            if source.where == "repo":
                print(f"repo:    {source.root}/{source.prefix}")
    for store in stores:
        state = "" if is_git_repo(store.root) else "  (not a git repository — nothing here is recoverable)"
        print(f"store:   {store.root}/{store.prefix}  [{store.label}]{state}")


def _warn_if_private(cfg: Config, entries: list[Retired]) -> None:
    """Same caution `backlog` and `repos` carry: these rows name repos that are not yours to name."""
    public = set(cfg.public_root_names())
    if any(entry.repo.split("/")[0] not in public and entry.repo != UNSCOPED_DIR for entry in entries):
        print("Rows outside a public root name repos that are not yours to disclose — this listing is")
        print("for finding your own reasoning again, never for pasting into a repo you publish.")


def _print_retired_rows(entries: list[Retired]) -> None:
    name_width = max(len(entry.name) for entry in entries)
    status_width = max(len(entry.status or "?") for entry in entries)
    for entry in entries:
        print(
            f"\n{entry.date}  {entry.name.ljust(name_width)}  {(entry.status or '?').ljust(status_width)}"
            f"  {entry.repo} ({entry.where})"
        )
        for target in entry.migrated[:3]:
            elided = target if len(target) <= TARGET_WIDTH else target[: TARGET_WIDTH - 1] + "…"
            print(f"    migrated to: {elided}")
        if entry.live:
            print(f"    still live:  {entry.live} — moved, not retired")
        else:
            print(f"    {entry.restore}")


def _retired_payload(entry: Retired) -> dict[str, object]:
    return {
        "repo": entry.repo,
        "where": entry.where,
        "root": str(entry.root),
        "path": entry.path,
        "name": entry.name,
        "deleted": entry.date,
        "sha": entry.sha,
        "subject": entry.subject,
        "status": entry.status,
        "migrated_to": list(entry.migrated),
        "live": entry.live,
        "restore": entry.restore,
    }


def _match_retired(cfg: Config, sources: list[Source], name: str) -> list[Retired]:
    wanted = Path(name).name
    return [entry for entry in retired_plans(cfg, sources, None) if entry.name == wanted]


def show_retired(ws: Workspace, routing: Routing | None, sources: list[Source], name: str) -> int:
    """Print a retired plan's final content — the state of the file the moment before it went."""
    wanted = Path(name).name
    matches = _match_retired(ws.config, sources, wanted)
    # A plan moved from a repo to the store left a deletion commit behind exactly like a retired one.
    # Printing that old copy would hand back a stale version of a file that is live somewhere else.
    matches = [entry for entry in mark_live(ws, routing, matches) if not entry.live]
    if not matches:
        current = live_plans(ws, routing).get(wanted)
        if current is not None:
            raise PlanError(f"{wanted} is not retired — it is still on the working set at {current}")
        searched = ", ".join(f"{source.root}/{source.prefix}" for source in sources)
        raise PlanError(f"no retired plan named {wanted!r} in {searched}")
    if len(matches) > 1:
        listed = ", ".join(f"{entry.repo} ({entry.date})" for entry in matches)
        raise PlanError(f"{wanted!r} was retired in more than one place — run with --path there: {listed}")

    entry = fill_details(matches[0])
    text = git(["show", f"{entry.sha}^:{entry.path}"], entry.root)
    if text is None:
        raise PlanError(f"git could not read {entry.path} from {entry.sha}^ in {entry.root}")
    print(f"plan:    {entry.path}")
    print(f"repo:    {entry.repo} ({entry.where})")
    print(f"deleted: {entry.sha[:12]} {entry.date} {entry.subject}")
    print(f"restore: {entry.restore}")
    print(f"\n{text}")
    return 0


def show_lifecycle(cfg: Config, sources: list[Source], name: str) -> int:
    """Every commit that touched one plan, in each history that has it — drafting to retirement."""
    wanted = Path(name).name
    retired = _match_retired(cfg, sources, wanted)
    total = 0
    for source in sources:
        commits = plan_history(source, wanted)
        if not commits:
            continue
        print(f"\n{source.root}/{plan_pathspec(source, wanted)}")
        for commit in commits:
            print(f"  {commit.sha[:12]}  {commit.date}  {commit.subject}")
        total += len(commits)
        for entry in retired:
            if entry.root == source.root:
                print(f"  retired here — {entry.restore}")
    print(f"\n{total} commit(s) touching {wanted}")
    return 0


def list_terms(cfg: Config, terms: list[str]) -> int:
    """The terms on stdout, one per line and nothing else, so the output is safe as a pattern file.

    The count goes to stderr. On stdout its blank separator line was a pattern matching every line:
    a session used this as `rg -F -f` to check a file outside any repo, 2026-11-08, and the whole file
    came back as hits.
    """
    for term in terms:
        print(term)
    print(f"{len(terms)} private term(s) derived from {cfg.projects_root} and this machine's names", file=sys.stderr)
    return 0


def report_unread(unread: list[UnreadPath], mode: str, samples: int) -> None:
    """Name what the scan could not open, next to the count so the count is never read alone.

    Not an error exit: everything the scan did read is still scanned, and a path below is a second
    scan to run or nothing to do — never a leak to redact.
    """
    if not unread:
        return
    print(f"\n{len(unread)} path(s) enumerated but not read — the count above excludes them:")
    for entry in unread[:samples]:
        print(f"  {entry.name} ({entry.why})")
    if any(entry.nested for entry in unread):
        # Only when one actually is. The advice is wrong for a staged deletion or an unreadable
        # file, and a footer that names the wrong cause is how a reader learns to skip the footer.
        print("A nested checkout is one entry here, never its files. Scan it as its own repo:")
        print(f"  plans.py scan --mode {mode} --path <that directory>")


def destination_root(cfg: Config, root: Path) -> str | None:
    """The projects-root directory a repo sits under — the compartment a write into it lands in."""
    main = linked_worktree_of(root) or root
    try:
        rel = main.resolve().relative_to(cfg.projects_root.resolve()).as_posix()
    except (ValueError, OSError):
        return None
    return rel.split("/")[0] if "/" in rel else None


def cmd_scan(args: argparse.Namespace, ws: Workspace) -> int:
    """Refuse to let a client's identity — or any secret — reach a repo that gets published."""
    cfg = ws.config
    terms = ws.private_terms
    if args.list_terms:
        return list_terms(cfg, sorted({*terms, *own_repo_words(cfg, None)}))
    require_onboarded(cfg, "scan")
    root = _scan_root(args)
    if args.json:
        # The notes `_scan_terms` prints go to stderr, so stdout stays one JSON document.
        with contextlib.redirect_stdout(sys.stderr):
            terms = _scan_terms(ws, root, terms)
        return _scan_json(args, root, terms, own_repo_words(cfg, root))
    terms = _scan_terms(ws, root, terms)
    words = [word for word in own_repo_words(cfg, root) if word not in terms]

    tally: Counter[str] = Counter()
    hits = 0
    plan = scan_targets(root, args.mode, args.range, args.commits) if root is not None else plain_targets(args.path)
    if args.mode == "outgoing" and not plan.targets:
        # Said rather than implied: "0 hits" alone reads the same as a scan of commits that were clean.
        print("outgoing: nothing — this branch is level with its upstream, so a push publishes nothing")
    for target in plan.targets:
        for hit in scan_text(target.text, terms, words):
            if hits < args.samples:
                print(f"{target.label}:{hit.line}: [{hit.term}] {hit.text[:160]}")
            tally[hit.term.lower()] += 1
            hits += 1
    if hits > args.samples:
        print(f"... {hits - args.samples} more (raise --samples to see them)")
    print(
        f"\n{hits} hit(s) over {args.mode}, against {len(terms)} private term(s) from {cfg.projects_root}, "
        f"{len(words)} private repository name(s) and every secret pattern"
    )
    for term, count in tally.most_common(10):
        print(f"  {count:>5}  {term}")
    report_unread(plan.unread, args.mode, args.samples)
    _scan_advice(tally)
    return 1 if hits else 0


def _scan_root(args: argparse.Namespace) -> Path | None:
    """The repository a scan reads, refusing the argument combinations that cannot mean anything."""
    root = repo_root_of(args.path)
    if root is None and args.mode != "tree":
        raise PlanError(f"{args.path} is not inside a git repository, so it has no {args.mode} to scan")
    if (args.range or args.commits) and args.mode != "history":
        raise PlanError(
            "--range narrows --mode history, and so does --commits; for what a push would publish, use --mode outgoing"
        )
    if args.range and args.commits:
        raise PlanError("--range and --commits each say which commits: give one")
    return root


def _scan_json(args: argparse.Namespace, root: Path | None, terms: list[str], words: list[str]) -> int:
    """`scan --json`: the same verdict and exit code, as data. Hits carry the matched term, exactly as
    the text output does, so the JSON is no safer to paste anywhere than the text is."""
    plan = scan_targets(root, args.mode, args.range, args.commits) if root is not None else plain_targets(args.path)
    found = [(target, hit) for target in plan.targets for hit in scan_text(target.text, terms, words)]
    payload = {
        "mode": args.mode,
        "hits": len(found),
        "terms": len({*terms, *words}),
        "targets": len(plan.targets),
        "by_term": dict(Counter(hit.term.lower() for _, hit in found).most_common()),
        "samples": [
            {"where": target.label, "line": hit.line, "term": hit.term, "text": hit.text[:160]}
            for target, hit in found[: args.samples]
        ],
        "unread": [{"path": gone.name, "why": gone.why, "nested": gone.nested} for gone in plan.unread],
    }
    print(json.dumps(payload, indent=2))
    return 1 if found else 0


def _scan_terms(ws: Workspace, root: Path | None, terms: list[str]) -> list[str]:
    """The terms this scan matches: a contractor root's compartment narrows them, and none is said."""
    cfg = ws.config
    destination = destination_root(cfg, root) if root is not None else None
    if destination is not None and cfg.activity_of(destination) == CONTRACTOR:
        terms = private_terms(cfg, ws.repos, destination)
        print(f"compartment: {destination} — its own names and terms may appear here, no other root's may")
    if not terms:
        # Onboarded (checked by the caller), so this is the user's answer rather than a gap: every
        # root on the machine is open and no extra name was given. Secrets are still scanned for.
        print("terms:   none — onboarding classified every root here as open and listed no private names;")
        print("         scanning for secrets only")
    return terms


def _scan_advice(tally: Counter[str]) -> None:
    """What to do about the hits: a secret is rotated, a name is redacted. Nothing when clean."""
    secrets = sum(count for term, count in tally.items() if term.startswith("secret: "))
    if secrets:
        print("\nA secret is in what would be published. Remove it, and rotate it if it was ever pushed:")
        print("a credential that reached a remote is compromised whatever happens to the commit.")
    if sum(tally.values()) > secrets:
        print("\nEach name is work that is not yours to disclose here. Redact before committing. A term")
        print("that is a generic English word rather than an identity belongs in the config's")
        print("[private] ignore list — never widen public_roots to silence it.")
        print("A hit already in pushed history is a purge decision for the user, not an edit.")


def cmd_repos(args: argparse.Namespace, ws: Workspace) -> int:
    """What each repo is for, so a plan's destination is an informed question, not a grep."""
    repos = ws.known_repos
    if args.search:
        needles = [word.lower() for word in args.search.split()]
        scored = [(sum(word in f"{r.rel} {r.about}".lower() for word in needles), r) for r in repos]
        repos = [repo for score, repo in sorted(scored, key=lambda pair: -pair[0]) if score]
    if args.public_only:
        repos = [repo for repo in repos if repo.public]
    repos = repos[: args.limit]

    if args.json:
        print(
            json.dumps(
                [
                    {
                        "rel": r.rel,
                        "route": r.route,
                        "about": r.about,
                        "public": r.public,
                        "org": r.remote.org if r.remote else None,
                    }
                    for r in repos
                ],
                indent=2,
            )
        )
        return 0
    if not repos:
        print("(no repos matched)")
        return 0
    width = max(len(repo.rel) for repo in repos)
    for repo in repos:
        flag = "public" if repo.public else "work"
        print(f"{repo.rel.ljust(width)}  {repo.route:<9} {flag:<6} {repo.about}")
    print(f"\n{len(repos)} repo(s). Offer the top few as AskUserQuestion options; never guess silently.")
    if any(not repo.public for repo in repos):
        print("Rows marked `work` name repos that are not yours to disclose — this listing is for")
        print("choosing a destination, never for pasting into a repo you publish.")
    return 0


def cmd_orgs(args: argparse.Namespace, ws: Workspace) -> int:
    """Which organisation each directory on this machine actually belongs to, and who decided.

    The question `repos` cannot answer: that one is "what is this repo for", asked while routing a
    plan by topic; this one is "whose repo is it", asked before writing anything into it at all.
    Exits 3 when a foreign organisation's repos are routed `repo` with nobody having said so — the
    same code `where` returns, so it works as a check rather than only as a listing.
    """
    cfg = ws.config
    orgs = ws.known_orgs
    problems = org_problems(cfg, orgs)

    if args.json:
        payload = {
            "own_accounts": list(cfg.own_accounts),
            "checked": bool(cfg.own_accounts),
            "orgs": [{**org._asdict(), "decided": org.decided} for org in orgs],
            "problems": problems,
        }
        print(json.dumps(payload, indent=2))
        return NEEDS_DECISION if problems and cfg.own_accounts else 0

    print(f"own_accounts:  {', '.join(cfg.own_accounts) or '(unset — no ownership is checked)'}")
    width = max((len(org.org) for org in orgs), default=0)
    for org in orgs:
        if org.org == NO_REMOTE:
            mark = "local"
        elif not cfg.own_accounts:
            mark = "?"
        else:
            mark = "yours" if org.own else "FOREIGN"
        print(f"  {org.org.ljust(width)}  {mark:<8} {org.rule:<24} {org.source:<26} {len(org.repos)} repo(s)")
        if args.repos:
            for rel in org.repos:
                print(f"      {rel}")
    if problems:
        print(f"\nneeds a decision ({len(problems)})")
        for problem in problems:
            print(f"  - {problem}")
    if any(org.org != NO_REMOTE and not org.own for org in orgs):
        print("\nOrganisation names above are not yours to disclose — this listing is for deciding")
        print("where plans go, never for pasting into a repo you publish.")
    return NEEDS_DECISION if problems and cfg.own_accounts else 0


def cmd_describe(args: argparse.Namespace, ws: Workspace) -> int:
    """Record what a repo is for, when its README does not say it well enough to route by."""
    cfg = ws.config
    if not cfg.exists:
        raise PlanError(f"no config at {cfg.path} — run: plans.py install")
    text = cfg.path.read_text(encoding="utf-8")
    entry = f'"{args.repo}" = {json.dumps(args.about)}'
    lines = text.splitlines()
    if "[about]" in lines:
        index = lines.index("[about]")
        lines = [line for line in lines if not line.startswith(f'"{args.repo}" =')]
        index = lines.index("[about]")
        lines.insert(index + 1, entry)
    else:
        lines += ["", "# What each repo is for — used to route a plan without grepping the repos.", "[about]", entry]
    cfg.path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"described: {args.repo}")
    print(f"config:    {cfg.path}")
    return 0


def cmd_graduate(args: argparse.Namespace, ws: Workspace) -> int:
    """Move an unscoped plan into the repo that now exists for it."""
    cfg = ws.config
    plan = next((p for p in plans_in(cfg.unscoped, "unscoped") if p.path.name == Path(args.file).name), None)
    if plan is None:
        candidate = Path(args.file)
        if not candidate.is_file():
            raise PlanError(f"no plan named {args.file!r} in {cfg.unscoped}")
        plan = read_plan(candidate.resolve(), "unscoped")

    routing = require_ok(resolve(Path(args.to), cfg))
    if routing.rule and routing.rule.write == "repo" and routing.repo_root:
        warn_cross_repo(routing.repo_root, cfg, f"graduate {plan.path.name}")
    target = routing.write_dir
    destination = target / plan.path.name
    if destination.exists():
        raise PlanError(f"{destination} already exists")

    text = plan_text(plan.path)
    into_store = bool(routing.rule and routing.rule.write == "store")
    if into_store:
        # Always the destination's identity, an existing `repo:` line included. It used to be stamped
        # only where none existed, so a plan carrying the wrong repository kept it through the very
        # command used to put it right (2026-11-08); decided by the user 2026-11-29.
        text = with_repo_field(text, routing.identity or routing.rel or "")
    target.mkdir(parents=True, exist_ok=True)
    destination.write_text(text, encoding="utf-8", newline="\n")
    carried = move_attachments(plan.path, target)
    plan.path.unlink()
    print(f"graduated: {plan.path.name}")
    print(f"to:        {destination}")
    if into_store and (linked := record_link(routing)):
        print(linked)
    if carried:
        print(f"with:      {carried}  (its attachments, moved with it)")
    print(f"route:     {routing.rule.write if routing.rule else '?'} ({routing.source})")
    return 0


@dataclass(frozen=True)
class Decision:
    """One thing the user has to settle, printed as data for an agent to put to them."""

    key: str
    what: str
    current: str
    suggest: str
    cost: str
    # The date the user answered it, from `[answered]`; None while it is open.
    answered: str | None = None
    # The value the machine itself answers with, when it does unambiguously — what
    # `config confirm --suggested` records. Empty where the suggestion is advice rather than a value.
    derived: str = ""


def open_decisions(ws: Workspace) -> list[Decision]:
    """The decisions nobody has answered yet — what onboarding still needs from the user."""
    return [decision for decision in install_decisions(ws) if decision.answered is None]


def install_decisions(ws: Workspace) -> list[Decision]:
    """Every decision, each carrying whether and when the user answered it."""
    cfg = ws.config
    return [replace(decision, answered=cfg.answered.get(decision.key)) for decision in _decisions(ws)]


def _decisions(ws: Workspace) -> list[Decision]:
    """Everything `install` cannot decide on the user's behalf, with what it would guess and why.

    Printed rather than prompted. The script has to keep working when a human runs it by hand, and
    an interactive prompt inside an agent's Bash call hangs the session with nothing to type into —
    so the agent is the interactive surface and this is the data it asks from.
    """
    cfg = ws.config
    unset = "(unset — the default is in use)"
    decisions = [
        # First, because it decides whether the store splits and which root activities can be chosen.
        # It replaces the old `device` question, whose answer it derives.
        Decision(
            key="activities",
            what=(
                "what kinds of work this machine holds — choose every one that applies. `public`: your "
                "own public work. `private`: your own private work, whose names may appear in other "
                "plans but whose contents may not. `contractor`: client work, each client's root "
                "insulated from every other. `corporate`: one organisation owns everything here — it "
                "must be the only activity"
            ),
            current=", ".join(cfg.activities) or f"(unanswered — treated as `device = {cfg.device}`)",
            suggest="public and private on a personal machine, plus contractor if it holds client work; "
            "corporate alone on an employer-issued machine",
            cost=(
                "corporate on a machine that holds several parties' work puts client plans in one store "
                "you believe is safe to push; leaving contractor out leaves a client's root unprotected"
            ),
        ),
        Decision(
            key="projects_root",
            what="the directory every repo path is measured from, and the shape the store mirrors",
            current=f"{cfg.projects_root}" + ("" if cfg.exists and cfg.path.is_file() else f" {unset}"),
            suggest=str(cfg.projects_root),
            cost="a wrong root matches no repo to any rule, so every plan asks where it goes",
        ),
        Decision(
            key="store",
            what=(
                "the shareable half of the store: the unscoped area and the roots you own. May have a remote"
                if cfg.split_by_sensitivity
                else "the store, holding every root on this machine. Its remote has to be one you record below"
                if cfg.guards_remotes
                else "the store, holding every root on this machine — all of it your own work. May have a remote"
            ),
            current=f"{cfg.store.path} (from {cfg.store.source})",
            suggest=str(cfg.store.path),
            cost="moving it later leaves the old copy behind; it is the only copy of those plans",
        ),
    ]
    if cfg.split_by_sensitivity:
        decisions.append(
            Decision(
                key="sensitive_store",
                what="the other half: every root not marked shareable. Local-only, no remote, full history",
                current=f"{cfg.sensitive_store.path} (from {cfg.sensitive_store.source})",
                suggest=str(_sensitive_sibling(cfg.store.path)),
                cost="pointing it at the shareable store collapses the split and puts client plans on a remote",
            )
        )

    decisions.append(
        Decision(
            key="own_accounts",
            what=(
                "the accounts you own, matched against each repo's REMOTE. A repo pointing at one of "
                "them is yours to commit a plans/ directory into; every other owner is an "
                "organisation that has to be decided about. A bare name matches that account on any "
                "host, which is what covers github.com and an enterprise instance in one entry"
            ),
            current=", ".join(cfg.own_accounts) or "(unset — no repo's ownership is checked at all)",
            suggest=_suggest_own_accounts(ws),
            cost=(
                "leaving it unset is not neutral: nothing then stops a blanket [roots] rule "
                "committing plans/ into a clone from somebody else's organisation. Too wide is worse "
                "— it marks an employer's org as yours and the check passes silently"
            ),
        )
    )
    decisions.append(
        Decision(
            key="default",
            what="the route for a repo no [repos], [orgs] or [roots] rule matches",
            current=cfg.default.describe() if cfg.default else _no_default_description(cfg),
            suggest="store on a machine with client work; leave unset to be asked each time",
            cost="a default of `repo` silently adds plans/ to repos you do not own",
        )
    )
    decisions += _root_classification_decisions(ws)

    # One question per unrouted root only when nothing else answers it. With a `default` set, every
    # one of them has the same answer already, and asking anyway turned a six-question walkthrough
    # into a twelve-question one on this author's machine — questions the user pays for and whose
    # answer was never in doubt.
    # Collections only, never a repo cloned straight into the projects root: on a flat
    # `~/projects/<repo>` layout that would be one question per clone on the machine, and `default`
    # above already answers all of them.
    # A classified root needs no route of its own: ownership decides it, repo by repo.
    unrouted = [name for name in collection_roots(ws.repos) if name not in cfg.roots and name not in cfg.ownership]
    if unrouted and cfg.default is None and cfg.device != WORK:
        decisions += [
            Decision(
                key=f"roots.{name}",
                what=f"where plans go for every repo under {name}/",
                current="(no rule, and no default — these repos cannot be planned in until this is set)",
                suggest="repo if these are yours to commit to, store if they are an employer's",
                cost='guessing "repo" writes a plans/ directory into someone else\'s repository',
            )
            for name in unrouted
        ]

    # One question per organisation whose repos a rule would write into without anybody having
    # decided that organisation keeps plans in its repositories. Raised only once `own_accounts`
    # says which owners are yours — before that every owner reads as foreign and this is every org
    # on the machine, which is a walkthrough nobody finishes.
    decisions += [
        Decision(
            key=f"orgs.{org.org}",
            what=f"whether {org.org} keeps plans in its repositories ({len(org.repos)} clone(s) here)",
            current=f"(no rule — {org.source} routes them `repo`)",
            suggest="store: an organisation almost always has its own tracker",
            cost="`repo` commits a plans/ directory into their repository, under a convention nobody there agreed to",
        )
        for org in ws.known_orgs
        if cfg.own_accounts and org.org != NO_REMOTE and not org.own and org.writes_into_repos and not org.decided
    ]
    # Classified roots decide `public_roots` and `shareable_roots`, so neither list is asked: on a
    # flat layout each repo is classified as its own root instead — see `classifiable_roots`.
    decisions.append(_sync_decision(cfg))
    decisions.append(
        Decision(
            key="private.extra",
            what="names that must never reach a published repo and are not directories here",
            current=", ".join(cfg.private_extra) or "(empty)",
            suggest="any employer with no clone on this machine, work email domains, ticket prefixes",
            cost="an employer with no directory to derive from is invisible to `scan` until listed",
        )
    )
    return decisions + _sanctioned_decision(ws)


def _sanctioned_decision(ws: Workspace) -> list[Decision]:
    """Asked where it can actually be answered: a machine whose guarded store has no remote and is
    not a work device has nothing to sanction yet, and a walkthrough that asks anyway is one question
    longer for no decision."""
    cfg = ws.config
    decisions: list[Decision] = []
    if not cfg.guards_remotes:
        return decisions
    guarded_remotes = sorted(remote_urls(cfg.guarded_store.path).values())
    if cfg.device == WORK or guarded_remotes:
        pointing = f"; it points at {', '.join(guarded_remotes)}" if guarded_remotes else ""
        decisions.append(
            Decision(
                key="sanctioned_remotes",
                what=(
                    "where the store may push: <host>/<owner>, or <host>/ for a whole instance, or a "
                    "path for a drive or NAS. A remote outside the list is reported by doctor, and "
                    "with nothing recorded every remote is"
                ),
                current=(", ".join(cfg.sanctioned_remotes) or "(unset — every remote on the store is reported)")
                + pointing,
                suggest=_suggest_sanctioned(ws),
                cost=(
                    "too wide is how a store holding an employer's work reaches a personal remote. A "
                    "bare account name is refused here even though own_accounts wants exactly that "
                    "shape, because it cannot tell your account on the corporate host from the same "
                    "name on a public one"
                ),
            )
        )
    return decisions


def _root_classification_decisions(ws: Workspace) -> list[Decision]:
    """Two questions per root: whose repos are these, and what kind of work are they.

    Asked of every collection root, every machine, with a suggestion read from the remotes — never
    an answer written for the user. On a corporate machine the activity can only be `corporate`, so
    only ownership is asked there. On a flat layout each repo is its own root — see
    `classifiable_roots`.
    """
    cfg = ws.config
    decisions: list[Decision] = []
    flat = not collection_roots(ws.repos)
    for name in classifiable_roots(ws.repos):
        # A flat layout's "root" is one repository, so the question names it as one.
        subject = f"the repo {name}" if flat else f"the repos under {name}/"
        remotes = [remote for rel, remote in ws.remotes.items() if rel.split("/")[0] == name and remote]
        mine = sum(cfg.owns(remote) for remote in remotes)
        if not cfg.own_accounts:
            hint = "own if these are under your own account, shared otherwise"
        elif remotes and mine * 2 >= len(remotes):
            hint = f"own — {mine} of {len(remotes)} remote(s) here are your accounts"
        else:
            hint = f"shared — {mine} of {len(remotes)} remote(s) here are your accounts"
        # Derived only when every remote agrees. A mixed root is a real question, and `own` on
        # somebody else's organisation is the costly mistake, so a majority is advice, not an answer.
        derived = ""
        if cfg.own_accounts and remotes:
            derived = OWN if mine == len(remotes) else SHARED if mine == 0 else ""
        decisions.append(
            Decision(
                key=f"ownership.{name}",
                what=(
                    f"who owns {subject}. `own`: an account you own, whose repos may keep "
                    "plans in-repo, chosen per repo. `shared`: an organisation you contribute to, whose "
                    "plans go to the store and never into its repos"
                ),
                current=cfg.ownership.get(name, "(unanswered)"),
                suggest=hint,
                cost="`own` on someone else's organisation lets plans/ be committed into their repositories",
                derived=derived,
            )
        )
        # Implied, and so not asked: every root on a corporate machine, and an `own` root wherever
        # no client work is possible — see Config.activity_of.
        if cfg.corporate or (cfg.ownership.get(name) == OWN and CONTRACTOR not in cfg.activities):
            continue
        held = ", ".join(cfg.activities) or "the machine's activities, once answered"
        decisions.append(
            Decision(
                key=f"activity.{name}",
                what=(
                    f"what kind of work is in {subject}, one of {held}. An organisation you contribute to "
                    "is `public` (open source) or `private`; a client's root — including an account you "
                    "made for one client — is `contractor`, which insulates it from every other root. "
                    "Not asked for your own account otherwise: its repos are public or private one by one"
                ),
                current=cfg.activity.get(name, "(unanswered — treated as sensitive until it is)"),
                suggest=(
                    "contractor if this is a client's work"
                    if CONTRACTOR in cfg.activities
                    else "public for open work, private for your own private repos"
                ),
                cost="`public` or `private` on a client's root lets its names into your other plans and "
                "puts its plans in the store that may have a remote",
            )
        )
        # Asked once a root is (or may yet be) a client's. Shown alongside the activity question
        # rather than after it, so one pass of the walkthrough covers a new client root.
        # Shown while `activities` is still unanswered too, so one pass of the walkthrough covers
        # it: asked only after `contractor` was recorded, it reopened onboarding the moment the
        # first pass finished, which a test walking the walkthrough once caught 2026-11-26.
        maybe_client = name not in cfg.activity and cfg.ownership.get(name) != OWN
        client_work_possible = not cfg.activities or CONTRACTOR in cfg.activities
        if client_work_possible and (cfg.activity.get(name) == CONTRACTOR or maybe_client):
            decisions.append(
                Decision(
                    key=f"private_terms.{name}",
                    what=(
                        f"if {subject} belong to a client: names that identify that client but are not "
                        "directory names — its ticket prefix, email domain, product codenames. Allowed "
                        "between that client's own repos, refused in every other repo and store. Not "
                        "a client's: answer an empty list"
                    ),
                    current=", ".join(cfg.client_terms.get(name, ())) or "(empty)",
                    suggest="the client's ticket prefix and email domain at least",
                    cost="a client name with no directory to derive it from reaches your other repos unseen",
                )
            )
    return decisions


def _sync_decision(cfg: Config) -> Decision:
    """Local-only, or several machines through a git remote — asked, never assumed.

    Decided 2026-11-25: the default is no remote, so a new user needs none, and the walkthrough asks.
    The store's join state is read from the repository, because the answer differs for a store that
    already holds plans: joining merges them into the remote's rather than replacing them.
    """
    root = cfg.store.path.expanduser()
    urls = sorted(remote_urls(root).values()) if is_git_repo(root) else []
    holding = len(store_plan_files(cfg.store)) if root.is_dir() else 0
    joined = f"the store's remote is {', '.join(urls)}" if urls else f"no remote; {holding} plan(s) in the store"
    return Decision(
        key="sync",
        what=(
            "whether this machine keeps its plans locally (`off`) or shares them with your other "
            "machines through a git remote (`manual`: sync when asked; `auto`: every store commit "
            "syncs, and absorb fetches first). To share, the user creates an empty private repository "
            "anywhere git can reach, confirms its URL, and you run plans.py join <url> --dry-run, "
            "show them the result, then join for real"
        ),
        current=f"{cfg.sync}; {joined}",
        suggest="off on a single machine; auto once there is a second one",
        cost=(
            "off on several machines leaves each with plans the others never see. A store that "
            "already holds plans is merged into the remote's, never replaced — the dry run lists "
            "every plan on each side and every conflict before anything changes"
        ),
    )


def _suggest_own_accounts(ws: Workspace) -> str:
    """A suggestion built from what the machine already shows, never a value written for the user.

    The commonest remote owner under a public root is usually the user's own account, and naming it
    turns an open question into one to confirm. It stays a *suggestion* on purpose: on a corporate
    machine the commonest owner is the employer, and a tool that recorded that answer would mark an
    employer's organisation as the user's own and make every check downstream pass silently.
    """
    cfg = ws.config
    public = set(cfg.public_root_names())
    owners = Counter(
        remote.owner for rel, remote in ws.remotes.items() if remote and remote.owner and rel.split("/")[0] in public
    )
    if not owners:
        owners = Counter(remote.owner for remote in ws.remotes.values() if remote and remote.owner)
    common = [name for name, _ in owners.most_common(3)]
    return f"one of {', '.join(common)} — confirm which is yours" if common else "your account on each host you use"


def _suggest_sanctioned(ws: Workspace) -> str:
    """A destination to confirm, built only from answers the user has already given.

    The host this machine's repos actually use, plus the first `own_accounts` entry — which the user
    confirmed rather than the tool deriving it. Deliberately **not** the store's current remote: a
    suggestion echoing what is already configured would launder a personal remote into a sanctioned
    one, which is the single thing this key exists to catch.
    """
    cfg = ws.config
    hosts = Counter(remote.host for remote in ws.remotes.values() if remote and remote.host)
    account = cfg.own_accounts[0] if cfg.own_accounts else "<your-account>"
    if hosts:
        return f"{hosts.most_common(1)[0][0]}/{account} — this machine's commonest host, and an account you confirmed"
    return "<host>/<owner> — the organisation's own host and your account on it"


def _no_default_description(cfg: Config) -> str:
    if cfg.device == WORK:
        return f"(none — `{WORK_DEFAULT_SOURCE}`: the store, with own_accounts routed `repo`)"
    return "(none — an unmatched repo exits 3 and asks)"


def cmd_install(args: argparse.Namespace, ws: Workspace) -> int:
    if args.explain:
        return explain_install(ws, as_json=args.json, everything=args.all)
    return run_install(args, ws)


def explain_install(ws: Workspace, *, as_json: bool = False, everything: bool = False) -> int:
    """What `install` will do, and what only the user can settle. Writes nothing.

    On an onboarded machine only the open decisions are shown unless `everything`: printing all of
    them, answered ones included, was 65 lines ending "run install once every decision is
    answered" with every decision answered (2026-12-09). `--json` gives an agent each open decision
    and the exact command recording it, so the questions are built from data rather than prose.
    """
    cfg = ws.config
    if as_json:
        decisions = install_decisions(ws)
        payload = [
            {
                "key": d.key,
                "answered": d.answered,
                "what": d.what,
                "current": d.current,
                "suggest": d.suggest,
                "derived": d.derived or None,
                "cost": d.cost,
                "record": f"plans.py config set {d.key} <value>",
                "keep": f"plans.py config confirm {d.key}",
            }
            for d in decisions
            if everything or d.answered is None
        ]
        print(
            json.dumps(
                {"onboarded": cfg.onboarded, "open": sum(d.answered is None for d in decisions), "decisions": payload},
                indent=2,
            )
        )
        return 0
    print("install would:")
    planned: list[tuple[str, Path, str]] = [("write" if not cfg.path.is_file() else "keep", cfg.path, "")]
    for store in cfg.stores():
        # Read from the repository rather than inferred from the tier: the tier says what *may*
        # have a remote, and printing that as though it were the state told a store with a remote
        # that it had none.
        # The URLs rather than the names: this is the moment the user decides what is sanctioned,
        # and `origin` says nothing about where it points.
        remotes = sorted(remote_urls(store.path).values()) if is_git_repo(store.path) else []
        has = f"remote: {', '.join(remotes)}" if remotes else "no remote yet"
        allowed = "a remote is allowed" if store.tier == SHAREABLE else "only a sanctioned remote"
        tier = f"  [{store.tier}]" if cfg.split_by_sensitivity else ""
        planned.append(("create" if not store.path.is_dir() else "keep", store.path, f"{tier} ({has}; {allowed})"))
    planned.append(("create" if not cfg.unscoped.is_dir() else "keep", cfg.unscoped, ""))
    for verb, target, note in planned:
        print(f"  {verb:<7}{target}{note}")
    print("  nothing else — it never edits a value you have already set")

    decisions = install_decisions(ws)
    pending = [decision for decision in decisions if decision.answered is None]
    print(
        f"\n{len(decisions)} decision(s), {len(pending)} open — put each open one to the user, then record "
        "the answer with `config set <key> <value>`, or `config confirm <key>` when they keep the current value:"
    )
    shown = decisions if everything or not cfg.onboarded else pending
    for decision in shown:
        _print_decision(decision)
    if len(shown) < len(decisions):
        print(f"\n{len(decisions) - len(shown)} answered decision(s) not shown — --all to see them")
    derivable = [d for d in pending if d.derived]
    if derivable:
        print(
            f"\n{len(derivable)} open decision(s) are answered by this machine's own remotes. With the user's "
            "agreement, record them all at once: plans.py config confirm --suggested 'ownership.*'"
        )
    state = f"onboarded {cfg.onboarded}" if cfg.onboarded else "not onboarded"
    if pending:
        print(f"\nnothing was written. This machine is {state}; run `install` once every decision is answered.")
    else:
        print(f"\nnothing was written. This machine is {state}, and every decision is answered.")
    if any(key.startswith("roots.") for key in (d.key for d in decisions)):
        print("Root names above that are not under a public root are not yours to disclose.")
    return 0


def _record_onboarding(ws: Workspace) -> None:
    """Stamp `onboarded` the first time every decision is answered, and say what is still open.

    Written by `install` rather than by `config set`, because `install` is the walkthrough's last
    step and the one place that sees every decision at once. Asked for by the user 2026-11-25: the
    config has to say whether a machine finished onboarding, and a machine set up by a session that
    accepted every default must not look like one whose owner was asked.
    """
    cfg = ws.config
    pending = open_decisions(ws)
    if pending:
        print(f"onboarding:  {len(pending)} decision(s) open: {', '.join(d.key for d in pending)}")
        print("             plans.py install --explain, put each to the user, then run install again")
        return
    if cfg.onboarded:
        print(f"onboarded:   {cfg.onboarded}")
        return
    set_config_value(cfg.path, "onboarded", today())
    print(f"onboarded:   {today()} — every decision is answered")


def require_onboarded(cfg: Config, command: str) -> None:
    """Refuse anything that can publish until this machine's onboarding is finished.

    The cost of publishing from a machine nobody classified is a client's plan in a store with a
    remote, or a client's name in a public repo; the cost of refusing is one walkthrough. A root
    that appears after onboarding does not re-block this: it is unclassified, so every check treats
    it as sensitive until it is answered, and `doctor` names it.
    """
    if cfg.onboarded:
        return
    raise PlanError(
        f"{command} is refused until this machine's onboarding is finished, so nothing is published from "
        "a machine whose owner was never asked what is personal, private or a client's. Run "
        "plans.py install --explain, put each open decision to the user, record the answers, then "
        "plans.py install"
    )


def run_install(args: argparse.Namespace, ws: Workspace) -> int:
    """Everything this skill needs on a machine, idempotently: config, store, unscoped area."""
    cfg = ws.config
    if not cfg.path.exists():
        cfg.path.parent.mkdir(parents=True, exist_ok=True)
        cfg.path.write_text(CONFIG_SKELETON, encoding="utf-8", newline="\n")
        print(f"created:     {cfg.path}")
    else:
        print(f"exists:      {cfg.path}")

    for store in cfg.stores():
        _install_store(cfg, store)
    cfg.unscoped.mkdir(parents=True, exist_ok=True)

    for problem in remote_problems(cfg):
        print(f"WARNING:     {problem}")
    if not os.environ.get("PLANS_HOME"):
        print(f"todo:        PLANS_HOME is unset; the default {cfg.store.path} is in use. Export it from")
        print("             your shell profile so everything else on the machine agrees.")
    _record_onboarding(ws)
    if not args.quiet:
        print("\nnext:        plans.py where   (in a repo)   /   plans.py new <topic> --unscoped")
    return 0


def _install_store(cfg: Config, store: Store) -> None:
    """One store: a git repository holding the two files `install` generates, committed when it can.

    The generated files are committed so that a store joining a remote carries them like any other
    file, and a second machine's copy arrives with the line-ending rule already in force. Committed
    only when the store has a git identity: without one there is nothing to commit with, and the
    `todo` line says so.
    """
    prefix = tier_prefix(cfg, store)
    tier = f"  [{store.tier}]" if cfg.split_by_sensitivity else ""
    store.path.mkdir(parents=True, exist_ok=True, mode=STORE_MODE)
    if not (store.path / ".git").is_dir():
        if git(["init", "-q"], store.path) is None:
            raise PlanError(f"git init failed in {store.path}")
        print(f"initialized: {store.path} (git){tier}")
    else:
        print(f"exists:      {store.path}{tier}")
    generated = {STORE_README_FILE: STORE_README[store.tier], GITATTRIBUTES_FILE: STORE_GITATTRIBUTES}
    for name, text in generated.items():
        path = store.path / name
        if not path.exists():
            path.write_text(text, encoding="utf-8", newline="\n")
            print(f"created:     {path}")
    if not git(["config", "user.email"], store.path):
        print(f"todo:        the {prefix}store has no git identity and cannot commit —")
        print(f"             git -C {store.path} config user.name/user.email")
        return
    untracked = [store.path / name for name in generated if not git(["ls-files", "--", name], store.path)]
    if untracked:
        message = "store: the files install writes, README and line endings"
        sha = commit_paths(store.path, untracked, message)
        # `committed: <sha>` with one space, on its own line: the receipt `session-harvest`'s `filed`
        # attributes a store commit by, the same line `commit` and `save_links` print. Aligned with
        # the other install lines it read as nobody's commit, 2026-11-25.
        print(f"committed: {sha[:12]}  {message}")


def remote_problems(cfg: Config) -> list[str]:
    """Remotes on the guarded store that nobody has said are sanctioned.

    The question used to be *whether* the store had a remote, which fired forever on a work device:
    the only sensible destination there is the organisation's own host, so the first thing a user
    learned was that the warning is noise — and a check trained away is worse than no check, because
    the day a genuinely personal remote appears its message is the one they have been ignoring.

    So it asks *which*. A destination recorded in `sanctioned_remotes` is silent; anything else is
    reported, with the line that records the answer, so it is a decision made once rather than a row
    to skip. With nothing recorded the old behaviour stands — every remote is reported — because a
    machine nobody has configured must keep the protection it has.

    The shareable tier is deliberately outside this: it is meant to have a remote, and what may go
    on it is a content question `scan` answers.
    """
    found: list[str] = []
    for guarded in cfg.guarded_stores():
        if not is_git_repo(guarded.path):
            continue
        if cfg.split_by_sensitivity and guarded.path.expanduser() == cfg.store.path.expanduser():
            continue
        found += _unsanctioned_remote(cfg, guarded)
    return found


def _unsanctioned_remote(cfg: Config, guarded: Store) -> list[str]:
    unsanctioned = sorted(
        url for url in remote_urls(guarded.path).values() if not remote_is_sanctioned(url, cfg.sanctioned_remotes)
    )
    if not unsanctioned:
        return []
    client = cfg.compartment_of(guarded)
    if client is not None:
        holding = f"{client}'s internal work"
    elif cfg.split_by_sensitivity:
        holding = "several clients' internal architecture"
    else:
        holding = "an employer's internal work"
    where = f"{client}'s store {guarded.path}" if client else f"the {tier_prefix(cfg, guarded)}store {guarded.path}"
    if cfg.sanctioned_remotes:
        return [
            f"{where} has remote(s) {unsanctioned} that no sanctioned_remotes entry covers "
            f"({', '.join(cfg.sanctioned_remotes)}) — a store holding {holding} belongs at a "
            "destination somebody sanctioned, and nothing here says this is one"
        ]
    return [
        f"{where} has remote(s) {unsanctioned} and nothing records a sanctioned destination — one "
        f"personal remote holding {holding} is the outcome this check exists to avoid. Answer it "
        "once: config set sanctioned_remotes '[\"<host>/<owner>\"]'"
    ]


def tier_prefix(cfg: Config, store: Store) -> str:
    """What to put before the word "store" in a message: `sensitive `, `shareable `, or nothing.

    Every user-visible string goes through this, which is what keeps `single` out of the terminal.
    A machine with one store has no tier to choose, and printing a word for the choice it does not
    have is how the old "sensitive" label came to read as a claim about the material. A qualifier
    rather than a label, so the sentence reads "the store" rather than "the store store".
    """
    return f"{store.tier} " if cfg.split_by_sensitivity else ""


def _under_any(folder: str, parents: set[str]) -> bool:
    """Whether `folder` is one of `parents` or lies beneath one, compared by whole path segments."""
    return any(folder == parent or folder.startswith(f"{parent}/") for parent in parents)


def misfiled_plans(cfg: Config) -> list[str]:
    """Mirrored roots sitting in the wrong tier — the failure a boundary change leaves behind.

    Nothing moves a directory when `shareable_roots` is edited, so a root that changes side keeps
    its plans in the tier it was filed under. In the shareable store that is a leak waiting for the
    next push, and in the sensitive store it is a plan the reads still find (routing looks in the
    tier, not both) — so it is reported rather than moved, because moving it is a `git mv` in two
    histories and a decision about what to publish.
    """
    found: list[str] = []
    for store in cfg.stores():
        if not store.path.is_dir():
            continue
        linked = set(read_links(store).entries.values())
        for path in sorted(store.path.iterdir()):
            if not path.is_dir() or path.name.startswith(".") or path.name in {UNSCOPED_DIR, ATTACHMENTS_DIR}:
                continue
            actual = cfg.tier_of(path.name)
            # A folder the store's link table names is where it is on purpose — a repository linked
            # into the private store from a clone under a shareable root is the safe direction, and
            # reporting it as misfiled would send the reader to undo the very decision that protects
            # it. Only plans outside every linked folder still count.
            holding = {plan.parent.relative_to(store.path).as_posix() for plan in path.rglob("*.md")}
            # So is one a `[tiers]` entry sends to this store: declared, not misfiled.
            declared = {folder for folder in holding if cfg.declared_tier(folder) == store.tier}
            # A folder *inside* one of those counts too: a plan's companion subfolder sits below
            # the linked path. Matching it exactly called a store joined from a machine with
            # different root names misfiled, 2026-11-25 — the other machine's root is unknown here,
            # so it reads as sensitive, and only the subfolder kept the exemption from applying.
            covered = linked | declared
            if holding and all(_under_any(folder, covered) for folder in holding):
                continue
            if actual != store.tier:
                found.append(
                    f"{path} is in the {store.tier} store but {path.name} is a {actual} root — "
                    f"move it to {cfg.store_of(actual).path / path.name}, in both histories"
                )
    return found


def stranded_sensitive_plans(cfg: Config) -> list[str]:
    """Plans left in a sensitive store that this machine no longer reads.

    A machine re-onboarded as `personal` keeps one store, so the sensitive one drops out of every
    read — and a plan still in it would vanish from `list` without a word. Reported, never moved:
    moving is a `git mv` across two histories and the user's call. Found 2026-11-25 on the machine
    whose question created the `personal` shape: one private repo's plan sat in ~/plans-sensitive.
    """
    if cfg.split_by_sensitivity or cfg.device != PERSONAL_DEVICE:
        return []
    sensitive = cfg.sensitive_store
    if sensitive.path.expanduser() == cfg.store.path.expanduser() or not sensitive.path.expanduser().is_dir():
        return []
    stranded = store_plan_files(sensitive)
    if not stranded:
        # Usually `install` run before `activities` was answered, when the machine still read as a
        # contractor device and both stores were made. Left unmentioned it looks like a store in use
        # (2026-12-09); said here, deleting it is one informed step for the user.
        return [
            f"{sensitive.path} exists but holds no plan, and this personal machine keeps one store and never "
            "reads it — likely made by install before `activities` was answered; safe to delete if you agree"
        ]
    return [
        f"{sensitive.path} still holds {len(stranded)} plan(s), but this personal machine keeps one store "
        f"and no longer reads it — move them into {cfg.store.path} (and the repos.toml links with them)"
    ]


GITHUB_NOREPLY_SUFFIX = "@users.noreply.github.com"


def private_email_on_github(store: Store, prefix: str) -> list[str]:
    """A store that commits under a non-noreply address while one of its remotes is on github.com.

    GitHub's "block command line pushes that expose my email" protection refuses such a push with
    GH007 — at push time, after every session has piled commits on top. On 2026-11-25 the shareable
    store reached 39 unpushed commits, 26 under a private address set by hand in the store's own
    `.git/config`, and fixing it took a rebase that had to wait for a parallel session to stop
    committing. Narrow on purpose: only github.com has a known noreply form, so another host is not
    second-guessed. Names where the value comes from, since a global `includeIf` and a store-local
    setting are fixed in different places.
    """
    hosts = {remote.host for url in remote_urls(store.path).values() if (remote := parse_remote(url))}
    if "github.com" not in hosts:
        return []
    email = git(["config", "user.email"], store.path) or ""
    if email.endswith(GITHUB_NOREPLY_SUFFIX):
        return []
    origin = (git(["config", "--show-origin", "--get", "user.email"], store.path) or "").split("\t")[0]
    return [
        f"the {prefix}store commits as {email}, which is not a GitHub noreply address, and pushes to "
        f"github.com — a push GitHub refuses with GH007 when email privacy is on. Set it ({origin or 'git config'}) "
        f"to <id>+<login>{GITHUB_NOREPLY_SUFFIX}"
    ]


def archived_store_paths(cfg: Config) -> set[Path]:
    """The client stores the user keeps as archives (`archive_stores`), resolved."""
    return {cfg.client_store(root).path.resolve() for root in cfg.archive_stores}


def archived_stores_report(cfg: Config) -> list[str]:
    """One line per archived client store with no git identity: a recorded choice, never a problem."""
    return [
        f"{root}: {cfg.client_store(root).path} — an archive with no git identity, by your choice (archive_stores)"
        for root in cfg.archive_stores
        if cfg.client_store(root).path.is_dir() and not git(["config", "user.email"], cfg.client_store(root).path)
    ]


def _print_archived(cfg: Config) -> None:
    archived = archived_stores_report(cfg)
    if archived:
        print(f"\narchived by choice ({len(archived)})")
        for line in archived:
            print(f"  {line}")


def store_problems(cfg: Config) -> list[str]:
    """What is wrong with either store, checked every time rather than only at setup.

    `install` reported these once and never again, so a store that lost its git identity afterwards
    stayed broken silently until `archive` returned nothing and looked like an empty history.
    """
    found: list[str] = []
    if not cfg.path.is_file():
        found.append(f"no config at {cfg.path} — run: plans.py install")
    for store in cfg.stores():
        prefix = tier_prefix(cfg, store)
        if not store.path.is_dir():
            found.append(f"the {prefix}store {store.path} does not exist — run: plans.py install")
            continue
        if not is_git_repo(store.path):
            found.append(
                f"the {prefix}store is not a git repository, so `archive` can retrieve nothing there — plans.py install"
            )
        elif not git(["config", "user.email"], store.path):
            if store.path.resolve() in archived_store_paths(cfg):
                continue  # an archive by the user's choice; `doctor` prints it on its own line
            found.append(
                f"the {prefix}store has no git identity and cannot commit — "
                f"git -C {store.path} config user.name/user.email"
            )
        else:
            found += private_email_on_github(store, prefix)
    found += remote_problems(cfg)
    found += misfiled_plans(cfg)
    found += stranded_sensitive_plans(cfg)
    # Only the shareable half is nagged about: the sensitive one derives from it by default, so
    # pinning `$PLANS_HOME` already pins both, and a second variable to keep in sync would be one
    # more thing that can disagree between shells for no benefit.
    if not os.environ.get("PLANS_HOME"):
        found.append(f"PLANS_HOME is unset; {cfg.store.path} is in use by default. Export it so the machine agrees")
    if not session_is_anchored(cfg):
        found.append(
            "no session anchor: the cross-repo guard is falling back to cwd, which cannot detect a "
            "drifted directory. Export PLAN_CONVEYOR_SESSION_REPO=<repo> at session start to fix it"
        )
    return found


def layout_problems(ws: Workspace, *, strict: bool = False) -> list[str]:
    """The tree's own shape, and which collections nobody has categorised yet."""
    cfg = ws.config
    try:
        # `ws.projects`, not a fresh walk, and still inside the try: a failed walk is not cached, so
        # the one fatal layout error is raised on each access and this catch still catches it.
        found = ws.projects.problems
    except PlanError as exc:
        # doctor is the command whose job is saying what is wrong, so the one fatal layout error is
        # reported here rather than raised out of it.
        return [str(exc)]
    shown = found if strict else [problem for problem in found if problem.kind != "no repos"]
    out = [f"{problem.where}: {problem.kind} — {problem.detail}" for problem in shown]

    # A root reaching only a fallback has never been decided about. Once every existing root carries
    # an explicit rule, this list is exactly the collections that appeared since — no seen-markers,
    # no registry, just the config read as a record of what has been answered.
    known = ws.repos
    out += [
        f"{name}: no explicit rule ({match_rule(cfg, f'{name}/x').source}) — config set roots.{name} <repo|store>"
        for name in collection_roots(known)
        if match_rule(cfg, f"{name}/x").source in UNDECIDED_SOURCES
    ]
    return out + inert_root_rules(cfg, known)


def collection_roots(repos: list[str]) -> list[str]:
    """Top-level names that are directories *holding* repos — never a repository itself.

    A git repo is not a candidate root, and this is where that matters most. `[roots]` keys are path
    *prefixes*, so an entry naming a repo cloned straight into the projects root is never consulted;
    telling the user to write one is the tool proposing the mistake `inert_root_rules` then reports.
    Excluding those repos from the list entirely is the stronger form of the same fix, and it is
    what keeps the flat `~/projects/<repo>` layout — the more common one in the wild — from turning
    `doctor` and the install walkthrough into one line per clone on the machine.

    Reported by the user 2026-09-07 against exactly that layout. The per-repo decision still exists;
    it is simply made once, when a plan is first written there, rather than nagged about for every
    repo at setup time. A repo that genuinely needs its own answer takes a `[repos]` entry, and
    `doctor` still names one that holds plans with no rule routing it.
    """
    at_root = {rel for rel in repos if "/" not in rel}
    return sorted({rel.split("/")[0] for rel in repos} - at_root)


def classifiable_roots(repos: list[str]) -> list[str]:
    """The names onboarding classifies: the collection roots, or on a flat layout every repo.

    Everything that reads the classification keys a repo by its first path segment, and on a flat
    `~/projects/<repo>` layout that segment is the repo itself, so `ownership.<repo>` and
    `activity.<repo>` route, tier and scan it exactly as a root's entry would. Until 2026-11-27 a
    flat layout was asked `public_roots` and `shareable_roots` instead, which cover visibility and
    nothing else, so a client's repo cloned there got no compartment and no store of its own.

    Per repo there because there is nothing coarser to ask about, and the questions are ones the
    user can answer from the suggestion, which reads each repo's own remote. A repo cloned straight
    into the root of a tree that also has collection roots is still not asked: it is the exception
    beside them, and `default` answers it as it always has.
    """
    return collection_roots(repos) or sorted(set(repos))


def inert_root_rules(cfg: Config, known: list[str]) -> list[str]:
    """`[roots]` entries that name a repo rather than a directory of repos, and so match nothing.

    `match_rule` walks a path's *proper* prefixes, so a key equal to a whole repo path is never
    consulted and the repo falls through to `default` — reported by `where` as `(default)` while an
    entry naming that exact repo sits in the config, unread. Reproduced 2026-08-29 against a scratch
    root with a repo cloned straight into it, which is where a one-segment path makes the prefix walk
    empty.

    Reported rather than made to match: `[roots]` means "a directory containing repos" and `[repos]`
    means "one repo", and collapsing that distinction would lose the only thing the two sections are
    for. `[repos]` is the working spelling, verified in the same run.
    """
    return [
        f'roots entry "{rel}" names a repo, not a directory of repos, so it matches nothing — '
        f"config set repos.{rel} <repo|store>"
        for rel in known
        if rel in cfg.roots
    ]


def _all_problems(ws: Workspace, unrouted: list[str], *, strict: bool = False) -> list[str]:
    """Everything wrong, in one list: the store, the tree's shape, ownership, and unrouted repos."""
    routing = [f"{rel} holds plans but no rule routes it" for rel in unrouted]
    return (
        onboarding_problems(ws)
        + store_problems(ws.config)
        + layout_problems(ws, strict=strict)
        + org_problems(ws.config, ws.known_orgs)
        + routing
        + link_problems(ws.config)
        + standard_problems(ws)
        + dependency_problems(ws)
    )


def dependency_problems(ws: Workspace) -> list[str]:
    """A `depends_on` plan name nothing answers to: not a live plan anywhere in the family, and never
    a file in the dependent plan's own repository's history.

    `list --ready` reads a missing name as retired, because retiring deletes a plan, so a typo would
    otherwise pass as "already done" in silence. A plan retired from a *different* repo is also
    absent from this history; the message says so rather than guessing. Dependencies are rare, so
    the one `git log` per unknown name costs nothing on a store without them.
    """
    open_entries = [entry for entry in ws.family_plans if entry.plan.group not in TERMINAL_STATUSES]
    live = {entry.plan.path.stem for entry in ws.family_plans}
    wanted = [(e, name) for e in open_entries for name in dict.fromkeys(plan_dependencies(e.plan)) if name not in live]
    problems = []
    for entry, name in sorted(wanted, key=lambda pair: (pair[0].plan.path.name, pair[1])):
        held = git(["log", "-1", "--format=%h", "--all", "--", f":(glob)**/{name}.md"], entry.plan.path.parent)
        if not held:
            problems.append(
                f"{entry.repo}/{entry.plan.path.name} depends on {name}, which no plan here is and this "
                "repository never held — a typo, or a plan retired from another repo? list --ready reads it as done"
            )
    return problems


# --------------------------------------------------------------------------------------------
# the plan standard, and bringing plans written by older versions up to it
#
# What a plan file is, as of 2026-12-09: UTF-8 without a byte-order mark, LF line ends, a closed
# frontmatter block, a status in the vocabulary, `repo:` an identity
# rather than a URL, and `source_moment` an ISO 8601 date or UTC instant. Every writer here produces
# that; a plan from an older version, another tool or a hand edit may not. `doctor` counts what
# does not conform, and `fix` converts what can be converted mechanically. It reports the rest,
# because what a missing status *should* be is a judgement, not a rewrite. A project may add keys of
# its own: only one that reads as a misspelling of a key below is a fault, since that field is then
# silently not read.

KNOWN_FRONTMATTER_KEYS = (
    "status",
    "updated",
    "repo",
    "depends_on",
    "source_repo",
    "source_session",
    "source_moment",
    "source_plan",
    "migrated_from",
    "ledger",
    "wait",
)
MOMENT_SHAPE = re.compile(r"\d{4}-\d\d-\d\d(T\d\d:\d\d(:\d\d)?Z)?")


class Conformance(NamedTuple):
    """One way a plan file falls short of the plan standard."""

    path: Path
    code: str
    detail: str
    fixable: bool


def conformance(cfg: Config, path: Path) -> tuple[list[Conformance], str | None]:
    """What is wrong with one plan file, and its text brought to the standard (None if unchanged).

    The fixed text is computed here, from the same reading that found the faults, so `fix` writes
    exactly what `doctor` described and nothing it did not.
    """
    text, encoding = decode_plan(path.read_bytes())
    found = [Conformance(path, code, detail, True) for code, detail in _byte_faults(text, encoding)]
    put: dict[str, str] = {}
    if _frontmatter_end(text.splitlines()) is None:
        found.append(Conformance(path, "frontmatter", "no closed frontmatter block", False))
    else:
        field_faults, put = _field_faults(cfg, parse_frontmatter(text))
        found += [Conformance(path, code, detail, fixable) for code, detail, fixable in field_faults]
    if not any(fault.fixable for fault in found):
        return found, None
    return found, rewrite_frontmatter(text, put) if put else text.replace("\r\n", "\n").lstrip(BOM)


def _byte_faults(text: str, encoding: str) -> list[tuple[str, str]]:
    """The two faults in how a plan is stored rather than what it says; both always convertible."""
    faults = [("encoding", f"{encoding}, not UTF-8")] if encoding != PLAN_ENCODING else []
    return faults + ([("line-ends", "CRLF line ends")] if "\r" in text else [])


def _field_faults(cfg: Config, fields: dict[str, str]) -> tuple[list[tuple[str, str, bool]], dict[str, str]]:
    """What is wrong with a plan's frontmatter values, and the values `fix` would write instead."""
    faults: list[tuple[str, str, bool]] = [
        ("missing", f"no `{key}:`", False) for key in ("status", "updated") if not fields.get(key)
    ]
    put: dict[str, str] = {}
    if status := fields.get("status", ""):
        try:
            normal = normalized_status(status)
        except PlanError:
            faults.append(("status", f"`{status}` is not in the vocabulary", False))
        else:
            if normal != status:
                faults.append(("status", f"`{status}` -> `{normal}`", True))
                put["status"] = normal
    repo = fields.get("repo", "")
    if "://" in repo or repo.startswith("git@"):
        identity = repo_value_identity(cfg, repo)
        faults.append(
            ("repo", f"a remote URL rather than an identity{f' -> `{identity}`' if identity else ''}", bool(identity))
        )
        if identity:
            put["repo"] = identity
    moment = fields.get("source_moment", "")
    if moment and not MOMENT_SHAPE.fullmatch(moment):
        utc = _as_utc_moment(moment)
        faults.append(("moment", f"source_moment `{moment}`{f' -> `{utc}`' if utc else ' is not ISO 8601'}", bool(utc)))
        if utc:
            put["source_moment"] = utc
    faults += [
        ("key", f"frontmatter key `{key}` reads as a misspelt `{meant}`, so nothing reads it", False)
        for key in fields
        if (meant := misspelt_key(key))
    ]
    return faults, put


def misspelt_key(key: str) -> str | None:
    """The known key this one is a misspelling of; None for a known key or a project's own.

    Until 2026-12-25 every key outside the list was a fault, and 45 of 502 plans were below the
    standard, nearly all for one project's `discipline:`, which it groups its plans by.
    """
    if key in KNOWN_FRONTMATTER_KEYS:
        return None
    plain = key.lower().replace("-", "_").replace(" ", "_")
    return next(iter(difflib.get_close_matches(plain, KNOWN_FRONTMATTER_KEYS, n=1, cutoff=0.8)), None)


def _as_utc_moment(value: str) -> str | None:
    """An ISO 8601 instant with an offset, as the same instant in UTC; None for anything else.

    Seconds are kept: a moment is how a reader finds the turn in a transcript, whose own timestamps
    are UTC to the millisecond, so converting to Z makes it greppable there and dropping the
    seconds would throw away the precision the writer had.
    """
    with contextlib.suppress(ValueError):
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is not None:
            return parsed.astimezone(UTC).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")
    return None


def standard_problems(ws: Workspace) -> list[str]:
    """One `doctor` line counting the plans below the standard, by kind, and what to run."""
    counts: Counter[str] = Counter()
    plans_hit: set[Path] = set()
    for scoped in ws.family_plans:
        faults, _ = conformance(ws.config, scoped.plan.path)
        for fault in faults:
            counts[fault.code] += 1
            plans_hit.add(fault.path)
    if not plans_hit:
        return []
    kinds = ", ".join(f"{count} {code}" for code, count in counts.most_common())
    return [
        f"{len(plans_hit)} plan(s) below the plan standard ({kinds}) — plans.py fix --scope family to "
        "see each, --apply to convert what can be"
    ]


def cmd_fix(args: argparse.Namespace, ws: Workspace) -> int:
    """Bring plans written by an older version, another tool or a hand edit up to the plan standard.

    A dry run unless `--apply`, and `--diff` prints each change in full first, so the whole upgrade
    can be read before anything is written. `--apply` writes only where this session may: its own
    repo's `plans/` and the stores, never another repo's working tree. A plan there is listed with
    the session it needs. The store files it changed are committed in each store, one commit each.
    """
    cfg = ws.config
    routing = ws.require_routable()
    if args.scope == "family":
        paths = [scoped.plan.path for scoped in ws.family_plans]
    else:
        paths = [plan.path for _, directory in visible_dirs(cfg, routing) for plan in plans_in(directory, "")]
    writable = [d for d in (routing.repo_root, *(s.path.expanduser() for s in cfg.stores()), cfg.unscoped) if d]
    writable += [cfg.client_store(root).path.expanduser() for root in cfg.client_roots()]

    report: list[list[Conformance]] = []
    changed: list[Path] = []
    elsewhere: list[Path] = []
    for path in sorted(set(paths)):
        faults, fixed = conformance(cfg, path)
        if not faults:
            continue
        report.append(faults)
        if fixed is None:
            continue
        if args.diff and not args.json:
            before = decode_plan(path.read_bytes())[0].replace("\r\n", "\n").lstrip(BOM)
            diff = difflib.unified_diff(
                before.splitlines(), fixed.splitlines(), str(path), f"{path} (fixed)", lineterm="", n=1
            )
            print("\n".join(diff) or f"--- {path}: bytes only (encoding or line ends)")
        if not args.apply:
            continue
        if not any(_inside(directory, path) for directory in writable):
            elsewhere.append(path)
            continue
        path.write_text(fixed, encoding="utf-8", newline="\n")
        changed.append(path)

    stores = [s.path.expanduser() for s in cfg.stores()]
    stores += [cfg.client_store(root).path.expanduser() for root in cfg.client_roots()]
    committed = _commit_fixed_store_plans(stores, changed) if args.apply else []
    in_repo = [path for path in changed if not any(_inside(store, path) for store in stores)]
    if args.json:
        plans_out = [
            {"path": str(faults[0].path), "faults": [f._asdict() | {"path": str(f.path)} for f in faults]}
            for faults in report
        ]
        payload = {"plans": plans_out, "applied": [str(p) for p in changed], "elsewhere": [str(p) for p in elsewhere]}
        print(json.dumps({**payload, "committed": committed, "uncommitted": [str(p) for p in in_repo]}, indent=2))
        return 0
    _print_fix_report(report, len(changed), committed, in_repo, elsewhere, applied=args.apply)
    return 0


def cmd_rehearse(args: argparse.Namespace, ws: Workspace) -> int:
    """Run any plans.py command against a throwaway copy of this machine's plans, then show the result.

    For trying an upgrade (`rehearse -- fix --scope family --apply`), a `links fix --yes` or a
    `migrate` without touching a real plan, store or repo. The copy:

    - each store, by `git clone --local`, with its remote pointed back at the real one's URL so
      identities match. Sync is off in the copy's config, so nothing is fetched or pushed;
    - each repo holding plans, cloned the same way at its relative path, with its working-tree
      `plans/` copied over so uncommitted plans are rehearsed too;
    - the config, with every path pointing into the copy.

    The command runs in a child process with the environment pointed at the copy. The copy is
    deleted afterwards unless --keep, and its path is printed either way.
    """
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        raise PlanError("rehearse needs a command: plans.py rehearse -- fix --scope family --apply")
    args.command = command
    cfg = ws.config
    sandbox = Path(tempfile.mkdtemp(prefix="plan-conveyor-rehearsal-"))
    try:
        env, here = _build_rehearsal(ws, cfg, sandbox)
        copies = sorted(p.parent for p in sandbox.rglob(".git") if p.is_dir())
        heads = {repo: git(["rev-parse", "HEAD"], repo) for repo in copies}
        print(f"rehearsal: {sandbox}")
        argv = [sys.executable, str(Path(__file__).resolve()), *args.command]
        done = subprocess.run(argv, cwd=here, env=env, check=False)
        print(f"\nrehearsal: the command exited {done.returncode}. What it changed in the copy:")
        quiet = True
        for repo in copies:
            changed = [line.strip() for line in (git(["status", "--short"], repo) or "").splitlines()]
            made = (git(["log", "--oneline", f"{heads[repo]}..HEAD"], repo) or "").splitlines() if heads[repo] else []
            if changed or made:
                quiet = False
                print(f"  {repo.relative_to(sandbox).as_posix()}:")
                print(
                    "".join(f"    committed: {line}\n" for line in made) + "".join(f"    {line}\n" for line in changed),
                    end="",
                )
        if quiet:
            print("  nothing")
        return done.returncode
    finally:
        if args.keep:
            print(f"kept: {sandbox}")
        else:
            remove_tree(sandbox)


def remove_tree(path: Path) -> None:
    """Delete a directory tree that holds git repositories, on Windows too.

    Git marks its object files read-only, and on Windows a read-only file cannot be deleted, so
    `rmtree(ignore_errors=True)` left a rehearsal's copies behind without a word (2026-12-09).
    """

    def writable_then_retry(func: Callable[[str], object], name: str, _exc: object) -> None:
        Path(name).chmod(stat.S_IWRITE)
        func(name)

    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=writable_then_retry)
    else:  # pragma: no cover - the 3.11 floor's spelling of the same hook
        shutil.rmtree(path, onerror=writable_then_retry)


def _build_rehearsal(ws: Workspace, cfg: Config, sandbox: Path) -> tuple[dict[str, str], Path]:
    """Lay the copy out under `sandbox` and return the environment that points at it, and the cwd."""
    projects = sandbox / "projects"
    stores = {store.path.expanduser(): sandbox / "stores" / store.path.expanduser().name for store in cfg.stores()}
    stores |= {cfg.client_store(r).path.expanduser(): sandbox / "clients" / r for r in cfg.client_roots()}
    for real, copy in stores.items():
        if is_git_repo(real):
            _clone_for_rehearsal(real, copy)
    held = sorted({rel for rel in ws.repos if (cfg.projects_root / rel / "plans").is_dir()})
    for rel in held:
        real = cfg.projects_root / rel
        _clone_for_rehearsal(real, projects / rel)
        shutil.copytree(real / "plans", projects / rel / "plans", dirs_exist_ok=True)

    config = sandbox / "config.toml"
    shutil.copyfile(config_path(), config)
    set_config_value(config, "projects_root", projects.as_posix())
    set_config_value(config, "store", stores.get(cfg.store.path.expanduser(), sandbox / "stores" / "plans").as_posix())
    sensitive = stores.get(cfg.sensitive_store.path.expanduser(), sandbox / "stores" / "plans-sensitive")
    set_config_value(config, "sensitive_store", sensitive.as_posix())
    set_config_value(config, "client_stores", (sandbox / "clients").as_posix())
    set_config_value(config, "sync", "off")

    env = {
        k: v for k, v in os.environ.items() if k not in ("CLAUDE_CODE_SESSION_ID", "PLANS_HOME", "PLANS_SENSITIVE_HOME")
    }
    env |= {CONFIG_VAR: str(config), "XDG_STATE_HOME": str(sandbox / "state"), "PYTHONUTF8": "1"}
    here = Path.cwd()
    try:
        rel = here.resolve().relative_to(cfg.projects_root.resolve()).as_posix()
        here = projects / rel if (projects / rel).is_dir() else sandbox
    except ValueError:
        here = sandbox
    env["PLAN_CONVEYOR_SESSION_REPO"] = str(here)
    return env, here


def _clone_for_rehearsal(real: Path, copy: Path) -> None:
    """A local clone of `real` at `copy`, its remote pointing where the real one's does."""
    copy.parent.mkdir(parents=True, exist_ok=True)
    if (
        git(["clone", "--quiet", "--local", "--no-hardlinks", str(real), str(copy)], copy.parent, timeout=PUSH_TIMEOUT)
        is None
    ):
        raise PlanError(f"could not clone {real} for the rehearsal")
    origin = git(["remote", "get-url", "origin"], real)
    if origin:
        git(["remote", "set-url", "origin", origin], copy)
    else:
        git(["remote", "remove", "origin"], copy)
    for key in ("user.name", "user.email"):
        if value := git(["config", key], real):
            git(["config", key, value], copy)


def _commit_fixed_store_plans(stores: list[Path], changed: list[Path]) -> list[str]:
    """One commit per store holding a plan `fix` changed; a repo's own plans are left for its gate."""
    done: list[str] = []
    for store in stores:
        mine = [path for path in changed if _inside(store, path)]
        if mine and is_git_repo(store):
            sha = commit_paths(store, mine, f"plans: bring {len(mine)} plan(s) to the plan standard")
            done.append(f"{sha[:12]} in {store}")
    return done


def _print_fix_report(
    report: list[list[Conformance]],
    converted: int,
    committed: list[str],
    in_repo: list[Path],
    elsewhere: list[Path],
    *,
    applied: bool,
) -> None:
    for faults in report:
        print(display_path(faults[0].path))
        for fault in faults:
            print(f"  {'fix ' if fault.fixable else 'read'}  {fault.code:<11} {fault.detail}")
    fixable = sum(fault.fixable for faults in report for fault in faults)
    print(f"\n{len(report)} plan(s) below the standard; {fixable} fault(s) `fix` converts, the rest marked `read`")
    if not applied:
        if fixable:
            print("dry run: nothing written. --diff shows each change; --apply writes them.")
        return
    print(f"converted: {converted} plan(s)")
    for line in committed:
        print(f"committed: {line}")
    if in_repo:
        print(f"uncommitted: {len(in_repo)} plan(s) in this repo's working tree, for its own gate and commit")
    if elsewhere:
        print(f"\n{len(elsewhere)} plan(s) in another repo's working tree were left alone; run fix there:")
        for path in elsewhere[:10]:
            print(f"  {display_path(path)}")


def onboarding_problems(ws: Workspace) -> list[str]:
    """Unfinished onboarding, or a decision that appeared after it — a new root, usually.

    One line rather than one per decision: the walkthrough lists them, and doctor's job is to say
    that it is needed and what blocks meanwhile.
    """
    cfg = ws.config
    pending = open_decisions(ws)
    if not pending:
        return []
    open_keys = [decision.key for decision in pending]
    # On a flat layout each per-root key names one clone, and listing them is a roster of the machine.
    keys = _summarise_keys(open_keys) if not collection_roots(ws.repos) else ", ".join(open_keys)
    if not cfg.onboarded:
        return [
            f"onboarding is unfinished, so scan, sync, push and join refuse: {len(pending)} open "
            f"({keys}) — plans.py install --explain, ask the user, then plans.py install"
        ]
    return [
        f"onboarding reopened since {cfg.onboarded}: {keys} — until answered, an unclassified root's "
        "names stay out of every published repo. plans.py install --explain"
    ]


def _summarise_keys(keys: list[str]) -> str:
    """Decision keys for one line, each per-repo table counted rather than listed.

    On a flat layout every repo carries its own `ownership.<repo>`, so listing them would make
    doctor's one onboarding line a roster of every clone on the machine — the per-repo noise the
    user asked to be rid of 2026-09-07. The walkthrough still names each one.
    """
    tables: dict[str, int] = {}
    plain: list[str] = []
    for key in keys:
        table, dot, _ = key.partition(".")
        if dot and table in CONFIG_TABLES:
            tables[table] = tables.get(table, 0) + 1
        else:
            plain.append(key)
    return ", ".join([*plain, *(f"{table}.* ({count})" for table, count in tables.items())])


def link_problems(cfg: Config) -> list[str]:
    """What `links fix` would stop on or ask about, summarised for `doctor` — which never repairs.

    Every finding is a problem except the automatic group, which is summarised as one line: a store
    that has not been moved onto links yet is the ordinary state before first adoption, and a row
    per folder would bury the findings that actually need a person.
    """
    found: list[str] = []
    if moves := planned_moves(cfg):
        found.append(
            f"{len(moves)} linked folder(s) are named after a machine's directories, or sit outside their "
            "client's store — plans.py links rename (a dry run), then --yes"
        )
    for survey in survey_links(cfg):
        found += [finding.text for finding in survey.findings if finding.group in ("first", "decision")]
        if survey.to_link or survey.rewrites:
            found.append(
                f"{display_path(survey.store.path.expanduser())}: {len(survey.to_link)} folder(s) to link and "
                f"{len(survey.rewrites)} repo: value(s) to rewrite — plans.py links fix, then --yes"
            )
    return found


def cmd_doctor(args: argparse.Namespace, ws: Workspace) -> int:
    """Where plans live, which repos are enrolled, how many there are, and what is broken.

    Deliberately not called `status`: `set-status` already exists and `status:` is a plan's own
    frontmatter field, so `plans.py status` would read as a question about one plan.
    """
    cfg = ws.config
    try:
        entries = ws.family_plans
    except PlanError as exc:
        # A layout fatal enough to stop every other command still has to be diagnosable, and this
        # is the command you run to find out what is wrong. Report it and the locations, which need
        # no walk, rather than dying with the same message every other command already gives.
        print(f"config:        {cfg.path}{'' if cfg.path.is_file() else ' (does not exist)'}")
        print(f"projects_root: {cfg.projects_root}")
        _print_stores(cfg)
        print("\nproblems (1)")
        print(f"  - {exc}")
        return 0
    counts: dict[str, int] = {}
    for entry in entries:
        counts[entry.repo] = counts.get(entry.repo, 0) + 1

    # Aggregated per root, not per repo. Routing is a per-root decision, so the root is the unit
    # that answers "what is enrolled" — and a per-repo listing on this author's machine was 71 rows
    # naming every employer and client repo on it, which is a listing this skill exists to keep from
    # being produced casually. A repo is named below only when it actually holds plans.
    roots: dict[str, list[str]] = {}
    for rel in ws.repos:
        roots.setdefault(rel.split("/")[0], []).append(rel)
    holding = sorted(
        (RepoPlanCount(rel, counts[rel]) for rel in counts if rel != UNSCOPED_DIR and counts[rel]),
        key=lambda held: -held.plans,
    )
    # A routing rule answers where *this machine's* clone files its plans, so a linked store folder
    # with no clone at that path needs none: it was filed by another machine, under that machine's
    # root names, which this config has no reason to know. Asked for anyway until 2026-11-25, once
    # per repo cloned only on the other side of a joined store.
    linked = {folder for store in cfg.stores() for folder in read_links(store).entries.values()}
    local = set(ws.repos)
    unrouted = [
        held.repo
        for held in holding
        if (held.repo in local or held.repo not in linked)
        # Not OWNERSHIP_UNDECIDED_SOURCE: an own repo holding plans has no `plans/` (that would be a
        # repo route), so its plans are in the store — the choice resolve() reads as made.
        and match_rule(cfg, held.repo, ws.remotes.get(held.repo)).source == "no rule"
    ]

    if args.json:
        payload = {
            "config": str(cfg.path),
            "exists": cfg.path.is_file(),
            "projects_root": str(cfg.projects_root),
            "store": str(cfg.store.path),
            "store_source": cfg.store.source,
            "sync": cfg.sync,
            "stores": [
                {
                    # Null on a one-store machine for the same reason the root rows are: `single` is
                    # the internal key, not a word a consumer should have to interpret.
                    "tier": store.tier if cfg.split_by_sensitivity else None,
                    "path": str(store.path),
                    "source": store.source,
                    "git": is_git_repo(store.path),
                    "remotes": (git(["remote"], store.path) or "").split(),
                    "sync_state": sync_state(store.path.expanduser()) if is_git_repo(store.path) else "",
                }
                for store in cfg.stores()
            ],
            "unscoped": str(cfg.unscoped),
            "idea_limit": cfg.idea_limit,
            "roots": [
                {
                    "root": name,
                    "rule": (rule.describe() if (rule := match_rule(cfg, f"{name}/x").rule) else "(no rule — asks)"),
                    "source": match_rule(cfg, f"{name}/x").source,
                    # Null rather than "single" on a machine with one store: a consumer reading a
                    # tier name would have to know it is not a claim about the material, and null
                    # cannot be misread.
                    "tier": cfg.tier_of(name) if cfg.split_by_sensitivity else None,
                    "repos": len(members),
                }
                for name, members in sorted(roots.items())
            ],
            "holding_plans": [held._asdict() for held in holding],
            "attachments_not_here": [
                {"plan": str(gone.plan), "name": gone.name, "recorded": gone.recorded}
                for gone in missing_local_attachments(cfg, [entry.plan.path for entry in entries])
            ],
            "statuses": dict(Counter(entry.plan.group for entry in entries)),
            "problems": _all_problems(ws, unrouted, strict=args.strict),
        }
        print(json.dumps(payload, indent=2))
        return 0

    _print_doctor(ws, entries, roots, counts, holding, unrouted, strict=args.strict)
    return 0


def _print_doctor(
    ws: Workspace,
    entries: list[ScopedPlan],
    roots: dict[str, list[str]],
    counts: dict[str, int],
    holding: list[RepoPlanCount],
    unrouted: list[str],
    *,
    strict: bool = False,
) -> None:
    cfg = ws.config
    anchor, source = session_anchor(cfg)
    print(f"session repo:  {anchor or '(not in a git repository)'}  [{source}]")
    print(f"config:        {cfg.path}{'' if cfg.path.is_file() else ' (does not exist)'}")
    print(f"projects_root: {cfg.projects_root}")
    _print_stores(cfg)
    print(f"unscoped:      {cfg.unscoped}")
    print(f"idea_limit:    {cfg.idea_limit}")

    print(f"\nenrolled ({len(roots)} root(s), {sum(len(m) for m in roots.values())} repo(s))")
    width = max((len(name) for name in roots), default=0)
    for name, members in sorted(roots.items()):
        rule, source = match_rule(cfg, f"{name}/x")
        described = rule.describe() if rule else "(no rule — asks)"
        with_plans = sum(1 for rel in members if counts.get(rel))
        # No tier column where there is one store: printing `sensitive` against every root — the
        # user's own included — is what made the label read as a claim about the material.
        tier = f"{cfg.tier_of(name):<10} " if cfg.split_by_sensitivity else ""
        print(
            f"  {name.ljust(width)}  {described:<24} {source:<22} {tier}"
            f"{len(members):>3} repo(s), {with_plans} with plans"
        )

    ignored = sum(1 for problem in ws.projects.problems if problem.kind == "no repos")
    if ignored and not strict:
        # Counted here rather than listed under problems: on a healthy machine these are all
        # deliberate — playgrounds, docs, scratch folders — and a permanent entry in a problems
        # list is how a problems list stops being read.
        print(f"  … {ignored} director(ies) hold no repos and are ignored — doctor --strict to list them")

    if holding:
        print(f"\nholding plans ({len(holding)})")
        width = max(len(held.repo) for held in holding)
        for held in holding:
            print(f"  {held.repo.ljust(width)}  {held.plans} plan(s)")

    statuses = Counter(entry.plan.group for entry in entries)
    tally = "  ".join(f"{statuses[name]} {name}" for name in (*STATUS_ORDER, "unknown") if statuses[name])
    tags = Counter(name for entry in entries for name in entry.plan.tags.elements())
    print(f"\ntally ({len(entries)} plan(s))")
    print(f"  {tally or '(none)'}")
    if tags:
        print("  " + "  ".join(f"{tags[name]} {name}" for name in TAG_NAMES if tags[name]))

    _print_attachments_not_here(cfg, entries)

    problems = _all_problems(ws, unrouted, strict=strict)
    print(f"\nproblems ({len(problems)})")
    for problem in problems:
        print(f"  - {problem}")
    if not problems:
        print("  (none)")
    _print_archived(cfg)

    public = set(cfg.public_root_names())
    if any(name not in public for name in roots):
        print("\nRoot and repo names above that are not under a public root are not yours to disclose —")
        print("this is for setting the machine up, never for pasting into a repo you publish.")


def _print_attachments_not_here(cfg: Config, entries: list[ScopedPlan]) -> None:
    """Its own section rather than a problem: on a second machine this is the expected state, and a
    permanent entry in a problems list is how a problems list stops being read."""
    missing = missing_local_attachments(cfg, [entry.plan.path for entry in entries])
    if not missing:
        return
    print(f"\nlocal attachments not on this machine ({len(missing)})")
    for gone in missing:
        print(f"  {gone.plan.name}: {gone.name} — attached elsewhere, in {gone.recorded}")
    print("  _attachments/ never syncs; the file is safe on the machine that attached it.")


def _print_stores(cfg: Config) -> None:
    """Every store, its git state, and — on the guarded one — whether its remote was sanctioned.

    Printed per store rather than as one `store:` line, because "which tier has a remote" is the
    question the split creates and the one thing a session cannot infer from the paths. The tier is
    named only where there are two of them; a machine with one store has no choice to report.

    The `(sanctioned)` mark is worth its word: without it, a destination somebody recorded and one
    nobody has looked at read identically, since both are simply absent from the problems list.
    """
    for store in cfg.stores():
        guarded = any(store.path == candidate.path for candidate in cfg.guarded_stores())
        if not store.path.is_dir():
            state = "missing"
        elif not is_git_repo(store.path):
            state = "not a git repository"
        else:
            remotes = remote_urls(store.path)
            marks = [
                f"{name}{' (sanctioned)' if guarded and remote_is_sanctioned(url, cfg.sanctioned_remotes) else ''}"
                for name, url in sorted(remotes.items())
            ]
            state = f"remote: {', '.join(marks)}" if marks else "no remote"
            if marks and (synced := sync_state(store.path.expanduser())):
                state += f"; {synced}"
        tier = f"{store.tier}, " if cfg.split_by_sensitivity else ""
        print(f"store:         {store.path} (from {store.source})  [{tier}{state}]")
    print(f"sync:          {cfg.sync}{'' if cfg.sync != SYNC_OFF else '  (local-only — no command reaches a remote)'}")


def cmd_uninstall(args: argparse.Namespace, ws: Workspace) -> int:
    """Undo `install`. The store is never removed silently — it is the only copy of those plans."""
    cfg = ws.config
    if cfg.path.exists():
        if args.keep_config:
            print(f"kept:        {cfg.path}")
        else:
            cfg.path.unlink()
            print(f"removed:     {cfg.path}")
    else:
        print(f"absent:      {cfg.path}")

    holding = {store.tier: store_plan_files(store) for store in cfg.stores()}
    attached = {store.tier: store_attachments(store) for store in cfg.stores()}
    if not args.purge_store:
        for store in cfg.stores():
            extra = f", {len(attached[store.tier])} attachment(s)" if attached[store.tier] else ""
            tier = f" [{store.tier}]" if cfg.split_by_sensitivity else ""
            print(
                f"kept:        {store.path} ({len(holding[store.tier])} plan file(s){extra})"
                f"{tier} — --purge-store to delete it"
            )
        return 0
    held = sum(len(files) for files in holding.values())
    attachments = sum(len(files) for files in attached.values())
    if (held or attachments) and not args.force:
        # Counted across both stores before deleting either: purging one and stopping at the other
        # would be a half-done irreversible action, which is worse than refusing the whole thing.
        # Attachments are counted too, and are the worse half — a plan is at least in the store's
        # git history until the directory goes, while a local attachment is in no history anywhere.
        raise PlanError(
            f"the store still holds {held} plan file(s) and {attachments} attachment(s) across "
            f"{len(cfg.stores())} tier(s); this is their only copy, and an attachment is in no git "
            "history at all. Move what matters out first, or re-run with --force to delete them."
        )
    for store in cfg.stores():
        if store.path.is_dir():
            shutil.rmtree(store.path)
            extra = f", {len(attached[store.tier])} attachment(s)" if attached[store.tier] else ""
            tier = f" [{store.tier}]" if cfg.split_by_sensitivity else ""
            print(f"removed:     {store.path} ({len(holding[store.tier])} plan file(s){extra} deleted){tier}")
    return 0


class ConfigKey(NamedTuple):
    """A dotted config key split into the table it lives in and the name inside it.

    An empty `table` means the key is a top-level one, not that it is unknown.
    """

    table: str
    name: str


def split_config_key(key: str) -> ConfigKey:
    """`view.idea_limit` -> ("view", "idea_limit"); `roots.github.com-personal` -> ("roots", rest).

    Split on the first dot only, and only when what precedes it is a known table: a repo key is a
    path full of dots, and naively splitting on every dot turns one entry into a nested table.

    A name arriving already wrapped in quotes is unwrapped, because that mistake is silent: the
    quotes are how a `[repos]` or `[orgs]` key is spelled *inside* the TOML file, so an agent
    copying one out of the config — or out of a shell line where the shell would have stripped them
    — writes a key whose literal first character is `"`, which is well-formed TOML and matches no
    repo or organisation ever.
    """
    table, _, rest = key.partition(".")
    if rest and table in CONFIG_TABLES:
        if len(rest) > 1 and rest[0] == rest[-1] and rest[0] in "\"'":
            rest = rest[1:-1]
        return ConfigKey(table, rest)
    return ConfigKey("", key)


# Keys whose value is a list of strings. For these `config set` also takes `a,b` or `a, b`: the TOML
# literal `'["a","b"]'` was the only spelling that worked, and PowerShell splits an unquoted `a,b`
# into two arguments while `'a, b'` failed as "must be a list of strings" (2026-12-09).
LIST_KEYS = (
    "activities",
    "own_accounts",
    "public_roots",
    "shareable_roots",
    "sanctioned_remotes",
    "archive_stores",
    "private.extra",
    "private.ignore",
)


def list_value(key: str, raw: str) -> str:
    """`raw` as a TOML array when `key` takes a list and `raw` is not already TOML; else `raw`."""
    if (key not in LIST_KEYS and not key.startswith("private_terms.")) or raw.lstrip().startswith("["):
        return raw
    return json.dumps([item.strip() for item in raw.split(",") if item.strip()])


def render_toml_value(raw: str) -> str:
    """Encode a CLI string as a TOML value, letting TOML itself decide whether it already is one.

    `10` stays an integer, `["a", "b"]` an array, `{ mode = "both" }` an inline table — while a bare
    `store` or `~/plans`, which is not valid TOML on its own, becomes the string it obviously means.
    No serializer of our own, and no way for the two to disagree.
    """
    try:
        tomllib.loads(f"v = {raw}")
    except tomllib.TOMLDecodeError:
        return json.dumps(raw)
    return raw


def render_toml_key(name: str) -> str:
    return name if re.fullmatch(r"[A-Za-z0-9_-]+", name) else json.dumps(name)


class LineSpan(NamedTuple):
    """A half-open range of line indices, as `range` and slicing take it."""

    start: int
    end: int


def table_span(lines: list[str], table: str) -> LineSpan | None:
    """The line range a table's entries live in, exclusive of its header. None if it has none."""
    if not table:
        end = next((i for i, line in enumerate(lines) if line.lstrip().startswith("[")), len(lines))
        return LineSpan(0, end)
    # A header may carry a trailing comment. Matched exactly, `[answered]  # when …` was not found,
    # a second `[answered]` table was appended, and every later command failed to parse the config
    # after `config set` had printed success (reproduced 2026-12-09).
    header = re.compile(rf"^\s*\[\s*{re.escape(table)}\s*\]\s*(#.*)?$")
    start = next((i for i, line in enumerate(lines) if header.match(line)), None)
    if start is None:
        return None
    end = next((i for i in range(start + 1, len(lines)) if lines[i].lstrip().startswith("[")), len(lines))
    return LineSpan(start + 1, end)


def _without_flat_key(lines: list[str], key: str) -> list[str]:
    """lines without a top-level "table.name" = ...: what a version wrote that did not know the table yet.
    It is a key of its own to TOML, so nothing reads it."""
    end = table_span(lines, "")
    stop = len(lines) if end is None else end.end
    return [line for i, line in enumerate(lines) if i >= stop or not line.startswith(json.dumps(key))]


def set_config_value(path: Path, key: str, value: str) -> str:
    """Write one key, preserving every comment in the file.

    Surgical line editing rather than a read-modify-serialize round trip, generalising what
    `describe` has always done. The skeleton's comments carry the reasoning for every key, and the
    rule that routing is configuration rather than a per-session judgement call rests on them being
    readable — a hand-rolled serializer would drop all of them, and `tomllib` cannot write at all.
    A commented-out example is replaced in place, which leaves the explanation above it attached to
    the value it explains.
    """
    table, name = split_config_key(key)
    entry = f"{render_toml_key(name)} = {render_toml_value(value)}"
    lines = path.read_text(encoding="utf-8").splitlines()
    if table:
        lines = _without_flat_key(lines, f"{table}.{name}")

    span = table_span(lines, table)
    if span is None:
        lines += ["", f"[{table}]", entry]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        return "added"

    start, end = span
    # The key in any spelling TOML allows for it: bare, "double" or 'single' quoted. Matching only
    # the spelling this file writes added a duplicate of a hand-written 'x' key, which TOML refuses.
    spellings = {render_toml_key(name), json.dumps(name), f"'{name}'"}
    if re.fullmatch(r"[A-Za-z0-9_-]+", name):
        spellings.add(name)
    pattern = re.compile(rf"^(\s*)(#\s*)?(?:{'|'.join(map(re.escape, sorted(spellings)))})\s*=")
    live = [i for i in range(start, end) if pattern.match(lines[i]) and not lines[i].lstrip().startswith("#")]
    commented = [i for i in range(start, end) if pattern.match(lines[i])]
    if live:
        lines[live[0]] = entry
        action = "updated"
    elif commented:
        lines[commented[0]] = entry
        action = "set"
    else:
        insert = end
        while insert > start and not lines[insert - 1].strip():
            insert -= 1
        lines.insert(insert, entry)
        action = "added"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return action


def cmd_config(args: argparse.Namespace, ws: Workspace) -> int:
    path = config_path()
    if args.action == "path":
        print(path)
        return 0
    if args.action == "init":
        if path.exists():
            print(f"exists:  {path} (left alone)")
            return 0
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(CONFIG_SKELETON, encoding="utf-8", newline="\n")
        print(f"created: {path}")
        return 0
    if args.action == "set":
        if args.key is None or args.value is None:
            raise PlanError("config set needs a key and a value, e.g. config set view.idea_limit 20")
        if not path.exists():
            # Recording an answer is the first thing onboarding does, and it used to fail here with
            # "run install", which is the step *after* answering (2026-12-09). The skeleton is what
            # `config init` and `install` would have written, so creating it loses nothing.
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(CONFIG_SKELETON, encoding="utf-8", newline="\n")
            print(f"created: {path}")
        original = path.read_text(encoding="utf-8")
        try:
            action = set_config_value(path, args.key, list_value(args.key, args.value))
            _mark_answered(path, args.key)
            # Re-read so a value the config's own schema rejects fails here, next to the change,
            # rather than on some later command that has nothing to do with it. Restore first: a
            # rejected value left on disk breaks every subsequent command, which is a worse failure
            # than the one being reported. The answered-record is inside the guard too: written
            # after it, a malformed record was left on disk behind a printed success.
            #
            # `load_config()` and deliberately not `ws.config`: this has to read what was just
            # written, and the workspace caches for the whole invocation. It is the one place that
            # wants a second read of the same file, which is what a cache is there to prevent.
            load_config()
        except PlanError:
            path.write_text(original, encoding="utf-8", newline="\n")
            raise
        print(f"{action}:  {args.key}")
        print(f"config:  {path}")
        return 0
    if args.action == "confirm" and args.suggested:
        return confirm_derived(ws, path, args.key or "*")
    if args.action == "confirm":
        return confirm_decision(ws, path, args.key)

    return show_config(ws.config, as_json=args.json)


def decision_key(key: str) -> str:
    """A config key as `[answered]` records it: the table and the unquoted name, dot-joined."""
    table, name = split_config_key(key)
    return f"{table}.{name}" if table else name


def _mark_answered(path: Path, key: str) -> None:
    """Record that the user answered this key today — the onboarding record `install` reads.

    Every `config set` counts, because the walkthrough's rule is that only the user's answer is
    recorded with it. The record itself and `onboarded` are bookkeeping, not answers.
    """
    recorded = decision_key(key)
    if recorded.startswith("answered.") or recorded == "onboarded":
        return
    set_config_value(path, f"answered.{recorded}", today())


def confirm_decision(ws: Workspace, path: Path, key: str | None) -> int:
    """The user keeps the current value: record it as their answer without changing it.

    Separate from `set` so that keeping a default needs no retyping of a value that may be long or
    derived, and so it is refused for anything that is not an onboarding decision — confirming an
    arbitrary key would let a session mark a question answered that nobody ever asked.
    """
    if key is None:
        raise PlanError("config confirm needs a decision key, e.g. config confirm store")
    if not path.exists():
        raise PlanError(f"no config at {path} — run: plans.py install")
    recorded = decision_key(key)
    known = {decision.key: decision for decision in install_decisions(ws)}
    if recorded not in known:
        raise PlanError(f"{recorded} is not one of this machine's decisions: {', '.join(sorted(known))}")
    decision = known[recorded]
    if decision.current.startswith("(unanswered"):
        raise PlanError(f"{recorded} has no value to keep — record one with: plans.py config set {recorded} <value>")
    set_config_value(path, f"answered.{recorded}", today())
    print(f"confirmed: {recorded} = {decision.current}")
    print(f"config:    {path}")
    return 0


def _print_decision(decision: Decision) -> None:
    print(f"\ndecision: {decision.key}")
    print(f"  answered: {decision.answered or 'no — ask'}")
    print(f"  what:    {decision.what}")
    print(f"  current: {decision.current}")
    print(f"  suggest: {decision.suggest}")
    print(f"  cost:    {decision.cost}")
    if decision.answered is None:
        print(f"  record:  plans.py config set {decision.key} <value>   (or config confirm {decision.key})")
        if decision.derived:
            print(f"  derived: {decision.derived} — every remote here says so")


def confirm_derived(ws: Workspace, path: Path, pattern: str) -> int:
    """Record every open decision the machine answers by itself, among those matching `pattern`.

    For the case onboarding measured at its worst: a flat layout of 30 repos asked ownership 30
    times, each time after printing the answer its own remotes already gave (2026-12-09). Only a
    `derived` value is taken, never a suggestion written as advice, and each one is printed, so the
    user sees what was recorded on their behalf and can `config set` any of it back.
    """
    if not path.exists():
        raise PlanError(f"no config at {path} — run: plans.py install")
    chosen = [d for d in open_decisions(ws) if d.derived and fnmatch.fnmatchcase(d.key, pattern)]
    for decision in chosen:
        set_config_value(path, decision.key, decision.derived)
        _mark_answered(path, decision.key)
        print(f"recorded: {decision.key} = {decision.derived}   ({decision.suggest})")
    # A fresh workspace: this one cached the config as it was before the writes above, and building
    # the new one's config also fails here, next to the change, if anything written does not parse.
    left = [d.key for d in open_decisions(Workspace(ws.path)) if fnmatch.fnmatchcase(d.key, pattern)]
    print(f"{len(chosen)} decision(s) recorded from what this machine shows; {len(left)} still need the user")
    return 0


def show_config(cfg: Config, *, as_json: bool = False) -> int:
    if as_json:
        payload = {
            "config": str(cfg.path),
            "exists": cfg.exists,
            "projects_root": str(cfg.projects_root),
            "stores": [{"path": str(s.path), "tier": s.tier, "source": s.source} for s in cfg.stores()],
            "public_roots": list(cfg.public_root_names()),
            "shareable_roots": list(cfg.shareable_root_names()) if cfg.split_by_sensitivity else None,
            "sanctioned_remotes": list(cfg.sanctioned_remotes),
            "sync": cfg.sync,
            "own_accounts": list(cfg.own_accounts),
            "default": cfg.default.describe() if cfg.default else None,
            "rules": {
                section: {key: rule.describe() for key, rule in sorted(rules.items())}
                for section, rules in (("roots", cfg.roots), ("repos", cfg.repos), ("orgs", cfg.orgs))
            },
        }
        print(json.dumps(payload, indent=2))
        return 0
    print(f"config:        {cfg.path}{'' if cfg.exists else ' (does not exist)'}")
    print(f"projects_root: {cfg.projects_root}")
    for store in cfg.stores():
        tier = f"  [{store.tier}]" if cfg.split_by_sensitivity else ""
        print(f"store:         {store.path} (from {store.source}){tier}")
    print(f"public_roots:  {', '.join(cfg.public_root_names()) or '(none)'}")
    if cfg.split_by_sensitivity:
        fallback = "" if cfg.shareable_roots else "  (unset — falls back to public_roots)"
        print(f"shareable:     {', '.join(cfg.shareable_root_names()) or '(none)'}{fallback}")
    sanctioned = ", ".join(cfg.sanctioned_remotes) or "(unset — any remote on the guarded store is reported)"
    print(f"sanctioned:    {sanctioned}")
    print(f"sync:          {cfg.sync}")
    print(f"own_accounts:  {', '.join(cfg.own_accounts) or '(unset — no ownership is checked)'}")
    print(f"default:       {cfg.default.describe() if cfg.default else _no_default_description(cfg)}")
    for section, rules in (("roots", cfg.roots), ("repos", cfg.repos), ("orgs", cfg.orgs)):
        for key, rule in sorted(rules.items()):
            print(f"{section:<6} {key}: {rule.describe()}")
    return 0


# --------------------------------------------------------------------------------------------

# The second layer of the skill: SKILL.md keeps the rules for every turn, and each moment's
# procedure is one reference file, printed here so an agent reads it at the moment it arrives and
# not before. Measured 2026-12-09: the whole procedure in SKILL.md cost ~44.6k tokens on every model
# call of a session, and a slim core routing to these files passed the same behaviour evals at 43%
# less cost (plans/2026-12-09-plan-conveyor-progressive-disclosure-and-behaviour-evals.md).
GUIDES: dict[str, tuple[str, str]] = {
    "setup": ("setup-and-machine", "setting a machine up, routing a repo, doctor, after an upgrade"),
    "stores": ("confidentiality-and-stores", "scanning for private names, pushing or syncing a store"),
    "cross-repo": ("cross-repo-and-absorb", "something belongs to another repo; absorbing what was filed here"),
    "plans": ("working-with-plans", "listing, searching, creating, attaching evidence"),
    "commit": ("committing", "committing, renaming, what is uncommitted"),
    "tags": ("tags-and-status", "tags, and promoting a plan to planned"),
    "clarify": ("clarifying", "interviewing the user on a plan's open questions, one at a time"),
    "decisions": ("decisions", "recording what the user decided, asking them, looking a decision up"),
    "retire": ("retiring", "retiring a landed or abandoned plan, getting one back"),
    "consolidate": ("consolidating", "consolidating a session into one plan, migrating a legacy doc"),
    "disclosure": ("disclosure", "exactly what each command reads, runs and writes"),
}
GUIDE_ALIASES = {
    "absorb": "cross-repo",
    "confidentiality": "stores",
    "scan": "stores",
    "push": "stores",
    "sync": "stores",
    "doctor": "setup",
    "install": "setup",
    "routing": "setup",
    "migrate": "consolidate",
    "rename": "commit",
    "attach": "plans",
    "promote": "tags",
    "grill": "clarify",
    "interview": "clarify",
    "questions": "clarify",
    "retiring": "retire",
    "ledger": "decisions",
}
REFERENCES = Path(__file__).resolve().parent.parent / "references"


def tag_name(value: str) -> str:
    """`needs-clarification` and `NEEDS_CLARIFICATION` both mean the tag spelled with a space, which
    is the one spelling a shell makes awkward to type."""
    return value.upper().replace("-", " ").replace("_", " ")


# Which guide holds each command's procedure, printed at the foot of `<command> --help` so the flag
# listing an agent reaches for first also says where the rules for using it are.
COMMAND_GUIDES = {
    "where": "setup",
    "new": "plans",
    "list": "plans",
    "search": "plans",
    "about": "plans",
    "tags": "tags",
    "set-status": "tags",
    "resolve": "tags",
    "check": "tags",
    "absorb": "cross-repo",
    "link": "setup",
    "links": "setup",
    "move": "setup",
    "rename": "commit",
    "push": "stores",
    "sync": "stores",
    "join": "stores",
    "attach": "plans",
    "commit": "commit",
    "pending": "commit",
    "migrate": "consolidate",
    "note": "consolidate",
    "refs": "retire",
    "archive": "retire",
    "scan": "stores",
    "repos": "cross-repo",
    "orgs": "setup",
    "describe": "cross-repo",
    "graduate": "cross-repo",
    "install": "setup",
    "doctor": "setup",
    "fix": "setup",
    "rehearse": "setup",
    "uninstall": "setup",
    "config": "setup",
}
# The commands sessions run most (measured 2026-12-09: scan, commit, new, set-status, list, absorb
# are almost all the use), each with the spelling a first call gets right.
COMMAND_EXAMPLES = {
    "new": (
        "new store-routing                     # this repo's plan, wherever its routing puts it",
        "new retry-on-timeout --for tools      # another repo's; a bare name works when one repo has it",
        "new an-idea --unscoped                # no repo yet",
        "new store-routing --status in-progress --body $text   # the whole plan at once, nothing to edit after",
    ),
    "list": ("list", "list --scope family --status in-progress", "list --tag NEEDS-CLARIFICATION --json"),
    "about": ("about src/tools/retry.py     # before editing it", "about tools/retry.py tools/http.py --json"),
    "search": ("search rate limit", "search oauth --scope family --all"),
    "set-status": (
        "set-status scan-merges planned",
        "set-status 2026-12-09-scan-merges.md 'blocked on review'",
        "set-status scan-merges idea --wait 2027-03-01   # snooze it out of `list` until then",
    ),
    "commit": (
        "commit plans/2026-12-09-topic.md --body 'what it is for, and what it settles'",
        "commit topic-one topic-two -m 'plans: two related designs'",
    ),
    "scan": ("scan --mode outgoing     # before every push", "scan --path draft.md      # before filing it"),
    "absorb": (
        "absorb            # what is owed; silent when nothing is",
        "absorb --apply    # at a batch's end, in the main checkout",
    ),
    "tags": ("tags", "tags --tag DEFERRED --scope family"),
    "resolve": (
        "resolve scan-merges --answer 'retry three times, then give up'",
        "resolve scan-merges 'back off' --answer 'retry three times'   # one of several, by its words",
    ),
    "migrate": ("migrate ledger", "migrate start one-plan --from NOTES.md DESIGN.md", "migrate check one-plan"),
    "refs": (
        "refs scan-merges                       # inbound references, before retiring",
        "refs scan-merges --to docs/merging.md  # the same, redirected; a dry run until --apply",
    ),
    "guide": ("guide", "guide retire"),
}


def cmd_guide(args: argparse.Namespace, _ws: Workspace) -> int:
    """Print the procedure for one moment, or the list of moments."""
    if args.moment is None:
        if args.json:
            print(json.dumps([{"moment": k, "file": f"references/{f}.md", "when": w} for k, (f, w) in GUIDES.items()]))
            return 0
        print("the moments, each with its procedure — plans.py guide <moment>:\n")
        for moment, (_, when) in GUIDES.items():
            print(f"  {moment:<12} {when}")
        return 0
    moment = GUIDE_ALIASES.get(args.moment, args.moment)
    if moment not in GUIDES:
        raise PlanError(f"no guide named {args.moment!r} — one of: {', '.join(GUIDES)}")
    path = REFERENCES / f"{GUIDES[moment][0]}.md"
    if not path.is_file():
        raise PlanError(f"{path} is missing — this install of plan-conveyor is incomplete; reinstall it")
    print(path.read_text(encoding="utf-8"), end="")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="plans.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name: str, help_text: str) -> argparse.ArgumentParser:
        foot = [f"  plans.py {example}" for example in COMMAND_EXAMPLES.get(name, ())]
        foot = ["examples:", *foot, ""] if foot else []
        if name in COMMAND_GUIDES:
            foot.append(f"procedure: plans.py guide {COMMAND_GUIDES[name]}")
        child = sub.add_parser(
            name,
            help=help_text,
            description=help_text[:1].upper() + help_text[1:] + ".",
            epilog="\n".join(foot) or None,
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )
        child.add_argument("--path", type=Path, default=Path.cwd(), help="a path inside the repo (default: cwd)")
        return child

    where = add("where", "print the plan directories this repo reads and writes")
    where.add_argument("--json", action="store_true")
    where.set_defaults(func=cmd_where)

    guide = add("guide", "print the procedure for one moment (retire, consolidate, setup, ...); bare lists them")
    guide.add_argument("moment", nargs="?", help="the moment, e.g. retire; omit to list every one")
    guide.add_argument("--json", action="store_true")
    guide.set_defaults(func=cmd_guide)

    new = add("new", "create today's plan file in the right directory")
    new.add_argument("topic", help="kebab-case topic, e.g. store-routing")
    new.add_argument("--status", default="idea", help="frontmatter status (default: idea)")
    new.add_argument(
        "--body",
        metavar="TEXT",
        help="the whole plan below the frontmatter, instead of the skeleton; without a `# ` title it gets the "
        "topic's (under about 30 KB on Windows)",
    )
    new.add_argument("--to", choices=("repo", "store"), help="override the configured write target")
    new.add_argument(
        "--for",
        dest="for_repo",
        metavar="REPO",
        help="file against another repo without touching its tree: a path, a path under projects_root, "
        "or a repo's name or the tail of its path when only one repo ends with it",
    )
    new.add_argument("--unscoped", action="store_true", help="an idea with no repo yet; needs no repo at all")
    new.add_argument(
        "--supersedes",
        metavar="PLAN",
        help="this plan replaces PLAN: links both ways and sets PLAN's status to 'superseded by <new>'",
    )
    new.set_defaults(func=cmd_new)

    listing = add("list", "what is open — this repo by default, every repo with --scope family")
    listing.add_argument("--scope", choices=SCOPES, default="auto", help="breadth (default: auto)")
    listing.add_argument("--status", help="only plans whose status starts with this")
    listing.add_argument("--tag", type=tag_name, choices=TAG_NAMES, help="only plans carrying this open tag")
    listing.add_argument("--search", metavar="WORDS", help="only plans containing every one of these words")
    listing.add_argument("--stale", type=int, metavar="DAYS", help="only plans not updated in this many days")
    listing.add_argument("--since", type=iso_date, metavar="YYYY-MM-DD", help="only plans updated on or after this")
    listing.add_argument("--limit", type=int, help="cap the idea tier (0 = no cap; default: config)")
    listing.add_argument("--all", action="store_true", help="include landed, abandoned and superseded")
    listing.add_argument("--gist", action="store_true", help="each plan's first sentence, under its title")
    listing.add_argument("--count", action="store_true", help="only how many, by status — no rows")
    listing.add_argument(
        "--ready",
        action="store_true",
        help="only plans nothing open blocks: not `blocked on …`, and every plan in depends_on finished",
    )
    listing.add_argument("--json", action="store_true")
    listing.set_defaults(func=cmd_list)

    search = add("search", "which open plans mention every one of these words, and where")
    search.add_argument("words", nargs="+", help="words, all of which must appear (case-insensitive)")
    search.add_argument("--scope", choices=("auto", "repo", "family"), default="auto", help="breadth (default: auto)")
    search.add_argument("--all", action="store_true", help="include landed, abandoned and superseded")
    search.add_argument("--gist", action="store_true", help="each plan's first sentence, under its title")
    search.add_argument("--limit", type=int, default=20, help="plans to show (0 = all; default: 20)")
    search.add_argument("--lines", type=int, default=3, help="matching lines per plan (default: 3)")
    search.add_argument("--json", action="store_true")
    search.set_defaults(func=cmd_search)

    about = add("about", "the open plans that concern a file, from their text and the commits naming them")
    about.add_argument("files", nargs="+", metavar="file", help="a file's path, or a unique tail of it")
    about.add_argument("--json", action="store_true")
    about.set_defaults(func=cmd_about)

    check = add("check", "open plans that later commits speak against, in the repo's plans/ and its store folder")
    check.add_argument("--since", metavar="COMMIT", help="only what came after this commit (not a date)")
    check.add_argument("--all", action="store_true", help="also plans that only name a file that changed")
    check.add_argument("--json", action="store_true")
    check.set_defaults(func=cmd_check)

    tags = add("tags", "anchored search for the five plan-conveyor tags")
    tags.add_argument("--tag", type=tag_name, choices=TAG_NAMES, help="one tag (default: all five)")
    tags.add_argument("--file", help="one plan, by path or bare filename (default: all)")
    tags.add_argument("--scope", choices=("repo", "family"), default="repo", help="this repo, or every repo")
    tags.add_argument("--status", help="only plans whose status starts with this")
    tags.add_argument("--json", action="store_true")
    tags.set_defaults(func=cmd_tags)

    status = add("set-status", "rewrite a plan's status and updated date, running the gate first")
    status.add_argument("file", help="plan path or bare filename")
    status.add_argument(
        "status", help="idea | planned | in-progress | blocked on … | landed | abandoned | superseded by …"
    )
    status.add_argument("--force", action="store_true", help="write the status even if its gate fails")
    status.add_argument(
        "--wait",
        type=wait_date,
        metavar="YYYY-MM-DD",
        help="snooze: hide the plan from `list` until this date; `none` clears it (a terminal status clears it too)",
    )
    status.add_argument("--json", action="store_true")
    status.set_defaults(func=cmd_set_status)

    resolve = add("resolve", "turn an open question into a decision, keeping the question underneath")
    resolve.add_argument("file", help="the plan: a path, a filename or a unique part of one")
    resolve.add_argument("which", nargs="?", help="the question's line number or words in it (omit if only one)")
    resolve.add_argument("--answer", required=True, help="the decision, as the user gave it")
    resolve.set_defaults(func=cmd_resolve)

    absorb = add("absorb", "take plans filed for this repo out of the store into its own plans/")
    absorb.add_argument("--apply", action="store_true", help="actually move them (default: report only)")
    absorb.add_argument("--only", nargs="*", default=[], metavar="FILE", help="absorb just these filenames")
    absorb.add_argument("--verbose", action="store_true", help="say so when there is nothing to absorb")
    absorb.add_argument("--json", action="store_true")
    absorb.set_defaults(func=cmd_absorb)

    link = add("link", "which repository this clone is, and which store folder holds its plans")
    change = link.add_mutually_exclusive_group()
    change.add_argument("--remote", metavar="NAME", help="no origin: this clone is the repository that remote names")
    change.add_argument(
        "--to", metavar="FOLDER", help="use this existing store folder (a renamed remote, a first push)"
    )
    change.add_argument(
        "--new",
        nargs="?",
        const="",
        metavar="FOLDER",
        help="a different repository: give it its own folder (default: the clone path)",
    )
    change.add_argument(
        "--move-to", choices=("private",), help="move this repository's folder and links to the private store"
    )
    link.add_argument("--json", action="store_true", help="the bare `link` answer as data")
    link.set_defaults(func=cmd_link)

    links = add("links", "every store's link table: show, fix (migrate and repair), merge or claim folders")
    links.add_argument("action", nargs="?", choices=("show", "fix", "rename", "merge", "claim"), default="show")
    links.add_argument("names", nargs="*", metavar="NAME", help="merge: <folder>; claim: <folder> <identity>")
    links.add_argument("--into", metavar="FOLDER", help="merge: the folder to keep")
    links.add_argument(
        "--yes", action="store_true", help="fix, rename: apply what the dry run listed (default: dry run)"
    )
    links.add_argument("--prune-empty", action="store_true", help="fix --yes: also remove empty folders")
    links.add_argument("--json", action="store_true", help="show: every table as data")
    links.set_defaults(func=cmd_links)

    move = add("move", "move a plan between the repo and the store")
    move.add_argument("file", help="plan path or bare filename")
    move.add_argument("--to", choices=("repo", "store"), required=True)
    move.set_defaults(func=cmd_move)

    rename = add("rename", "give a plan a new topic, taking its attachments and citations with it")
    rename.add_argument("file", help="plan path or bare filename")
    rename.add_argument("topic", help="the new kebab-case topic; the date prefix is kept")
    rename.add_argument("--update-refs", action="store_true", help="rewrite the filename in every file citing it")
    rename.add_argument("--commit", action="store_true", help="commit the rename on its own once it is done")
    rename.set_defaults(func=cmd_rename)

    push = add("push", "scan what a push would publish, then push the store")
    push.add_argument("--dry-run", action="store_true", help="scan and report, push nothing")
    push.add_argument("--samples", type=int, default=20, help="how many hit lines to print (default: 20)")
    push.set_defaults(func=cmd_push)

    sync = add("sync", "bring each store's remote in, settle the known conflicts, then scan and push")
    sync.add_argument("--dry-run", action="store_true", help="fetch and merge, scan, but push nothing")
    sync.add_argument("--samples", type=int, default=20, help="how many hit lines to print (default: 20)")
    sync.set_defaults(func=cmd_sync)

    join = add("join", "tie this machine's store to a remote you confirmed, keeping every local plan")
    join.add_argument("url", help="the store's git remote, exactly as the user confirmed it")
    join.add_argument("--dry-run", action="store_true", help="say what joining would do; change nothing")
    join.add_argument("--remote-name", default="origin", help="the name to give the remote (default: origin)")
    join.set_defaults(func=cmd_join)

    attach = add("attach", "copy evidence somewhere stable and record it in the plan")
    attach.add_argument("plan", help="plan path or bare filename")
    attach.add_argument("files", nargs="+", metavar="FILE", help="the files to copy in")
    destination = attach.add_mutually_exclusive_group()
    destination.add_argument(
        "--commit", action="store_true", help="beside the plan, committed with it, whatever the size"
    )
    destination.add_argument(
        "--local", action="store_true", help="into the store's attachments area, which git never sees"
    )
    attach.add_argument("--json", action="store_true")
    attach.set_defaults(func=cmd_attach)

    commit = add("commit", "commit these plans, alone, without taking a parallel session's staged work")
    # The help is where a caller looks when the command seems to need pointing somewhere else: a
    # session that could not commit a store removal read `--path` here, was refused, and fell back to
    # raw git (2026-09-13). So it says the store-relative spelling works and `--path` is not needed.
    commit.add_argument(
        "file",
        nargs="+",
        help="plan path(s) — absolute, relative to here, or relative to a store as absorb prints them, "
        "so a store removal needs no --path — or bare filename(s) to search; all in one repository",
    )
    wording = commit.add_mutually_exclusive_group()
    wording.add_argument("-m", "--message", help="the whole message, overriding the derived subject")
    # The standard, not just the placement. "the reason" invites a clause, while `-m` invites a
    # commit message and gets one — the asymmetry is in the flag's name, so the help has to close it.
    wording.add_argument(
        "--body",
        metavar="TEXT",
        help="the commit body: what the change is for, what it beat, what it cost. Goes under "
        "the derived subject, never replaces it — where no subject can be derived, use -m",
    )
    commit.add_argument(
        "--no-sync", action="store_true", help='with sync = "auto": keep this store commit local for now'
    )
    commit.set_defaults(func=cmd_commit)

    pending = add("pending", "plan files git does not agree with, and what committing each would say")
    pending.add_argument("--json", action="store_true")
    pending.set_defaults(func=cmd_pending)

    migrate = add("migrate", "consolidate plans and loose docs into one plan, and prove nothing was lost")
    migrate.add_argument("action", choices=("ledger", "start", "check", "finish"))
    migrate.add_argument(
        "target",
        nargs="?",
        help="ledger: the ledger name (default: this session's). start: the kebab-case topic. check/finish: the plan",
    )
    migrate.add_argument(
        "--ledger",
        metavar="NAME",
        help="ledger/start: which session's conversation ledger (default: Claude Code's session id)",
    )
    migrate.add_argument(
        "--no-ledger",
        action="store_true",
        help="start: consolidate files alone, deliberately — a document with no conversation behind it",
    )
    migrate.add_argument("--transcript", metavar="PATH", help="ledger: the transcript to read the user's words from")
    migrate.add_argument("--no-transcript", action="store_true", help="ledger: fill nothing from a transcript")
    migrate.add_argument(
        "--from",
        dest="sources",
        nargs="+",
        default=[],
        metavar="FILE",
        help="start: the plans and documents to consolidate, all in this repository",
    )
    migrate.add_argument("--status", default="idea", help="start: frontmatter status (default: idea)")
    migrate.add_argument("--to", choices=("repo", "store"), help="start: override the configured write target")
    migrate.add_argument(
        "--delete-sources",
        action="store_true",
        help="finish: delete the sources it offered, once the user has said yes",
    )
    migrate.add_argument("--json", action="store_true")
    migrate.set_defaults(func=cmd_migrate)

    note = add("note", "record one thing the session settled, as it happens, in this session's ledger")
    note.add_argument("kind", choices=tuple(NOTE_KINDS), help="which ledger section it belongs under")
    note.add_argument("text", nargs="+", help="the item, one line: a decision names the option it beat and why")
    note.add_argument("--ledger", metavar="NAME", help="the ledger name (default: Claude Code's session id)")
    note.add_argument("--json", action="store_true")
    note.set_defaults(func=cmd_note)

    refs = add("refs", "inbound references to a plan, across the repo and the store")
    refs.add_argument("file", help="plan path or bare filename")
    refs.add_argument("--to", metavar="PAGE", help="show each citation redirected to this page of the repo")
    refs.add_argument("--apply", action="store_true", help="with --to: write them (default: a dry run)")
    refs.add_argument("--json", action="store_true")
    refs.set_defaults(func=cmd_refs)

    archive = add("archive", "retired plans, read back out of git history")
    archive.add_argument("--search", help="only plans whose content ever contained this phrase")
    archive.add_argument("--file", help="one plan's whole lifecycle: every commit that touched it")
    archive.add_argument("--show", metavar="FILE", help="print a retired plan's final content")
    archive.add_argument("--all", action="store_true", help="every repo on the machine, plus the whole store")
    archive.add_argument("--limit", type=int, default=40, help="how many to list (default: 40)")
    archive.add_argument("--json", action="store_true")
    archive.set_defaults(func=cmd_archive)

    scan = add("scan", "fail if a private name reaches a repo you publish")
    scan.add_argument(
        "--mode",
        choices=("tree", "staged", "outgoing", "history"),
        default="tree",
        help="what to scan: the working tree, the staged diff, what a push would publish, or all of history "
        "(default: tree)",
    )
    scan.add_argument("--range", metavar="A..B", help="with --mode history, only these commits")
    scan.add_argument(
        "--commits",
        metavar="SHA",
        nargs="+",
        help="with --mode history, exactly these commits and none that one of them merged in (a session's own)",
    )
    scan.add_argument("--samples", type=int, default=40, help="how many hit lines to print (default: 40)")
    scan.add_argument("--list-terms", action="store_true", help="print the derived terms and stop")
    scan.add_argument("--json", action="store_true", help="the verdict as data; the exit code is unchanged")
    scan.set_defaults(func=cmd_scan)

    repos = add("repos", "what each repo is for, to route a plan by")
    repos.add_argument("--search", help="rank by these words appearing in the path or description")
    repos.add_argument("--public-only", action="store_true", help="only repos under a public root")
    repos.add_argument("--limit", type=int, default=40)
    repos.add_argument("--json", action="store_true")
    repos.set_defaults(func=cmd_repos)

    orgs = add("orgs", "which organisation each repo's remote belongs to, and who decided its route")
    orgs.add_argument("--repos", action="store_true", help="list each organisation's repos")
    orgs.add_argument("--json", action="store_true")
    orgs.set_defaults(func=cmd_orgs)

    describe = add("describe", "record what a repo is for, in the config")
    describe.add_argument("repo", help="path relative to projects_root, e.g. github.com-personal/agent-skills")
    describe.add_argument("about", help="one line: what belongs in that repo")
    describe.set_defaults(func=cmd_describe)

    graduate = add("graduate", "move an unscoped plan into the repo that now exists for it")
    graduate.add_argument("file", help="plan filename in the unscoped area, or a path")
    graduate.add_argument("--to", required=True, help="a path inside the destination repo")
    graduate.set_defaults(func=cmd_graduate)

    install = add("install", "set this machine up: config, store, unscoped area")
    install.add_argument("--quiet", action="store_true")
    install.add_argument(
        "--explain", action="store_true", help="what it would do and what you must decide; writes nothing"
    )
    install.add_argument("--json", action="store_true", help="with --explain: the decisions as data")
    install.add_argument("--all", action="store_true", help="with --explain: answered decisions too")
    install.set_defaults(func=cmd_install)

    doctor = add("doctor", "where plans live, which repos are enrolled, the tally, and what is broken")
    doctor.add_argument("--strict", action="store_true", help="also list directories that hold no repos")
    doctor.add_argument("--json", action="store_true")
    doctor.set_defaults(func=cmd_doctor)

    fix = add("fix", "bring plans up to the plan standard: a dry run unless --apply")
    fix.add_argument("--scope", choices=("repo", "family"), default="repo", help="this repo's plans, or every plan")
    fix.add_argument("--diff", action="store_true", help="print each change in full")
    fix.add_argument("--apply", action="store_true", help="write the changes, and commit the store files changed")
    fix.add_argument("--json", action="store_true")
    fix.set_defaults(func=cmd_fix)

    rehearse = add("rehearse", "run a plans.py command against a throwaway copy of this machine's plans")
    rehearse.add_argument("--keep", action="store_true", help="leave the copy for inspection")
    rehearse.add_argument("command", nargs=argparse.REMAINDER, help="the command, after --")
    rehearse.set_defaults(func=cmd_rehearse)

    uninstall = add("uninstall", "undo install; never deletes plans without being told twice")
    uninstall.add_argument("--keep-config", action="store_true", help="leave the config file in place")
    uninstall.add_argument("--purge-store", action="store_true", help="also delete the store directory")
    uninstall.add_argument("--force", action="store_true", help="allow --purge-store to delete plan files")
    uninstall.set_defaults(func=cmd_uninstall)

    config = add("config", "show, locate, create or edit the routing config")
    config.add_argument("action", choices=("show", "path", "init", "set", "confirm"), nargs="?", default="show")
    config.add_argument(
        "key", nargs="?", help="set/confirm: e.g. activities, ownership.<root>, view.idea_limit, roots.<root>"
    )
    config.add_argument("value", nargs="?", help="set: a TOML literal, or a bare string")
    config.add_argument(
        "--suggested",
        action="store_true",
        help="confirm: record every open decision the machine answers by itself (key is a glob: 'ownership.*')",
    )
    config.add_argument("--json", action="store_true", help="show: the effective config as data")
    config.set_defaults(func=cmd_config)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    # One workspace per invocation, built here and handed to the command: `--path` is on every
    # subcommand, and it is the only input the resolution needs. Nothing is read until a command
    # asks for it.
    ws = Workspace(args.path)
    try:
        return int(args.func(args, ws))
    except NeedsDecision as exc:
        print("verdict: needs-decision", file=sys.stderr)
        if exc.explained:
            print(exc, file=sys.stderr)
        else:
            print(f"reason:  {exc}", file=sys.stderr)
            print(route_choices(), file=sys.stderr)
        print("guide:   plans.py guide setup — the background; put the choice to the user", file=sys.stderr)
        return NEEDS_DECISION
    except PlanError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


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
    raise SystemExit(main())
