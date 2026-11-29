---
status: landed
updated: 2026-11-29
source_repo: github.com-personal/power-user-linux-setup
source_session: 8cc35a74-7667-47a4-92d5-5a1f26a0896e.jsonl
source_moment: 2026-11-27T20:17:00+02:00
source_plan:
---

# `scan` passes a filing that names this user's machine, so a public repo nearly got a hostname

## Context

`plans.py scan` derives its forbidden terms from the directory names under `projects_root` and adds
secret patterns. The global rule "Keeping personal details out of a repo" also forbids a computer
name, OS username, home path, key names and hardware, and nothing mechanical checks those.

A plan an agent-skills session filed `--for` power-user-linux-setup carried the Windows machine's
hostname, inside a `herdr-remote.py doctor --host <name>` line. power-user-linux-setup is public. On
absorption, `scan --mode staged` and `scan --mode tree` both reported **0 hits** on the commit
holding it. The name came out only because the absorbing session ran its own `rg` for personal
details before pushing. It folded the fix into the unpushed commit, so nothing was published.

Kind of misuse: a rule **followed and still producing the wrong outcome**. The scan was run before
the commit and the push, as the rule says, and it is aimed at client names, not at the machine.

## Evidence

- The absorbing session's transcript, `source_moment` above: the absorbed plan's Evidence section,
  the clean `scan` results, then the `rg -i` that found the hostname, and the amend before
  `git push`.

## Open questions

Settled 2026-11-29, following the recommended direction:

- **What is derived:** `scan` adds this machine's hostname (its bare name, before any domain) and
  its OS username, minus a short list of generic accounts (`root`, `runner`, `ubuntu`…). The home
  path needs no term of its own, since it contains the username.
- **What is not derived:** `~/.ssh/config` is not read. The machine's agent permissions deny that
  directory on purpose, and a script reading it would get around the denial rather than respect it.
  Another machine's names go in `[private] extra`, which SKILL.md now says.

## Recommended direction

Add the local identifiers `scan` can derive without reading secrets (`socket.gethostname()`,
`getpass.getuser()`, `Path.home()`) to its terms, reported like any other private term. Document
`[private] extra` as the place for another machine's name.

## Verification

- `test_the_machines_own_names_are_private_terms` stages `--host MY-PC` and a `C:\Users\my-user`
  path, and gets a hit for each. `test_a_generic_account_name_is_never_a_term` covers the skip list.
- `plans.py scan --mode history` over agent-skills with the new terms reports 0 hits for this
  machine's names. The audit for the other machine is in the next section.

## Migrated to

- **The rule and its scope**: SKILL.md's paragraph "This machine's own hostname and OS username are
  terms too", and `machine_terms`' docstring and `GENERIC_MACHINE_NAMES`' comment in
  `scripts/plans.py`.
- **Why `~/.ssh/config` is not read**: the same docstring, and the `Rejected:` trailer of `4490d0d`.
- **What the audit found, a decision still open**:
  `plans/2026-11-29-published-history-holds-machine-identifiers.md`.

## What the audit found (2026-11-29, local evidence)

A history search of agent-skills for Linux home paths found **the Linux machine's username in 55
places, across about 30 commits published since 2026-09-04**: evidence lines in absorbed plans, a
fixture in `tests/unit/test_audit.py`, and a committed `.claude/settings.json` removed in `fe68055`.
Four tracked files still carry it. `scan` could not have caught these: that username belongs to the
other machine, so it is derivable only there, or from `[private] extra`. The finding is reported to
the user and nothing was rewritten, since purging means rewriting history and force-pushing. The
commits are listed by
`git log --all --format='%h %ad %s' --date=short -G '/home/[a-z][a-z0-9_-]+/'`.

The original repro, rerun 2026-11-29 in the repo where it happened:
`plans.py scan --mode history --path ../power-user-linux-setup` on the Windows machine, with the new
terms. It found **this machine's hostname twice in that repo's published history**, as an SSH key's
name in a sentence that one commit added and a later one rewrote. That is the shape the plan
describes, and the new term catches it. It is reported to the user beside the agent-skills finding.
`plans.py scan --mode history --path ../power-user-linux-setup` reprints it.
