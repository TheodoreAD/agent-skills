---
name: plan-conveyor
description: "Use when capturing an idea, drafting a design, or tracking work-in-progress in a repo's plans/ directory — creating or updating a plans/YYYY-MM-DD-topic.md file (including a bug, idea or risk found in passing), asking what plans exist, searching them, or what to work on next, here or across every repo, advancing a status, retiring a landed/abandoned plan once its content has a permanent home, consolidating a session's plans and loose notes into one plan without loss, migrating a legacy PLAN.md/DESIGN.md onto this convention, or auditing AGENTS.md/README.md/docs for planning/status/future-work content that has drifted in and belongs in plans/ instead. Also owns where a plan file may live and what may be written in it: a work, client or employer repo that cannot take a plans/ directory keeps its plans in the store outside every working tree ($PLANS_HOME); an idea with no repo yet is filed unscoped and graduated later; and no plan committed to a repo you publish may name a client, employer or internal project."
compatibility: Python 3.11+ (stdlib only) and git. Optional Claude Code, whose exported session id anchors the cross-repo guard and keys the conversation ledger, and whose transcript fills the user's words in; any other harness exports PLAN_CONVEYOR_SESSION_REPO and passes --ledger instead. On the network, scan asks gh for your private repository names, and sync set to manual or auto reaches the git remote your store is joined to; without either it works and says what it did not check.
---

# Structured, stateful plan files

Convention for `plans/YYYY-MM-DD-topic.md`: one file per idea or design, a YAML frontmatter `status`
so its lifecycle is visible without opening it, and `plans/` kept a working set that empties out,
not an archive. `scripts/plans.py` (stdlib Python) does every mechanical step. Run it rather than
working an answer out by reading files. Write the path in full on every call:

```shell
python3 ~/.agents/skills/plan-conveyor/scripts/plans.py <command>
```

**This file holds the rules for every turn. Each moment's procedure is a reference file: read it
when you reach that moment, not before.** `plans.py guide <moment>` prints it, and the CLI's own
output and errors name the next command or the guide to read; follow what they print.

| when you reach                                                   | `guide`       | the file                                                                               |
| ---------------------------------------------------------------- | ------------- | -------------------------------------------------------------------------------------- |
| **setting a machine up, routing a repo, `doctor`, an upgrade**   | `setup`       | [`references/setup-and-machine.md`](references/setup-and-machine.md)                   |
| **scanning for private names, pushing or syncing a store**       | `stores`      | [`references/confidentiality-and-stores.md`](references/confidentiality-and-stores.md) |
| **something belongs to another repo; absorbing what was filed**  | `cross-repo`  | [`references/cross-repo-and-absorb.md`](references/cross-repo-and-absorb.md)           |
| **listing, searching, creating, attaching evidence**             | `plans`       | [`references/working-with-plans.md`](references/working-with-plans.md)                 |
| **committing, renaming, what is uncommitted**                    | `commit`      | [`references/committing.md`](references/committing.md)                                 |
| **tags, promoting to `planned`**                                 | `tags`        | [`references/tags-and-status.md`](references/tags-and-status.md)                       |
| **asking the user a plan's open questions, one at a time**       | `clarify`     | [`references/clarifying.md`](references/clarifying.md)                                 |
| **recording what the user decided, asking them, looking one up** | `decisions`   | [`references/decisions.md`](references/decisions.md)                                   |
| **retiring a landed or abandoned plan, getting one back**        | `retire`      | [`references/retiring.md`](references/retiring.md)                                     |
| **consolidating a session into one plan, a legacy doc**          | `consolidate` | [`references/consolidating.md`](references/consolidating.md)                           |
| **exactly what each command reads, runs and writes**             | `disclosure`  | [`references/disclosure.md`](references/disclosure.md)                                 |

Why the convention is shaped this way is
[`references/design-rationale.md`](references/design-rationale.md); whether an existing tracker
should have been adopted instead is
[`references/prior-art-task-trackers.md`](references/prior-art-task-trackers.md). Neither is needed
to follow it.

## What this skill reads, runs and writes

- **Reads**: the session repo's `plans/`, the plans stores (`$PLANS_HOME`, default `~/plans`, and
  its siblings), its config (`$PLAN_CONVEYOR_CONFIG`, else `~/.config/plan-conveyor/config.toml`),
  directory names under `projects_root`, git history of the repo and the stores, and on Claude Code
  the session's transcript path.
- **Runs**: `git`, and in `scan` `gh repo list` for your private repositories' names, kept for a day
  in `~/.cache/plan-conveyor/`. It commits only through its own commands, in the repository the
  named paths are in, and pushes only a plans store, only after scanning what the push publishes.
- **Writes**: its config, plan files in the session repo's `plans/` and the stores, decision records
  beside them (`docs/decisions/`, or `_decisions/` in a store) with a git ref for each number taken,
  the pieces to read on Crowley, what was shown there and what was said on either (`docs/reading/`,
  or `_reading/` in a store), the `read:` key of a note the person marks as read, committed alone
  (also in a listed place), a per-session ledger under the state directory, and nothing else in any
  other repo's working tree. It deletes files only through `migrate finish --delete-sources`, the
  retirement you perform and `crowley.py clean --apply`. The page for deciding (Crowley,
  `crowley.py`) keeps answers under the state directory, pictures of questions under
  `~/.local/share/plan-conveyor/`, and copies of default-branch files that a checkout lacks under
  `~/.cache/plan-conveyor/`. The full inventory, command by command, is
  [`references/disclosure.md`](references/disclosure.md).
- **Network**: none unless the store's `sync` is `manual` or `auto`, but for `scan`'s `gh` call,
  `crowley.py take`, which asks GitHub whether the repo is private. `crowley.py open` starts a web
  server that only this computer reaches and that ends by itself.

## Start here

| the question                                         | the command                                                         |
| ---------------------------------------------------- | ------------------------------------------------------------------- |
| **first call of a session, in any repo**             | `absorb` — silent unless something is owed                          |
| what is open? what should I work on?                 | `list` (`--scope family` for every repo, `--ready` for unblocked)   |
| which plans mention X?                               | `search <words>` (`--scope family`)                                 |
| about to edit a file: which plans concern it?        | `about <file>`                                                      |
| which plans has the work since made untrue?          | `check` (`--since <commit>`)                                        |
| write a new plan                                     | `new <topic>`                                                       |
| something belongs to a repo you are not in           | `new <topic> --for <repo>` — never edit that repo                   |
| change a plan's status                               | `set-status <file> <status>`                                        |
| commit plans                                         | `commit <file>... --body '<why>'`                                   |
| open questions, decisions, deferrals                 | `tags` (`--tag`, `--scope family`)                                  |
| the user asks to be asked a plan's open questions    | `guide clarify`, then `resolve` each answer as it is given          |
| record a decision, pitfall or question as it happens | `note <kind> "<one line>"` — the session ledger `migrate` carries   |
| a question for the user that work waits for          | `scripts/crowley.py` — `guide decisions`, "On the page"             |
| research or a report for the user to read            | a note with `## In short` — `guide decisions`, "On the page"        |
| a finished thing to look at, when they like          | `scripts/crowley.py show`. "Which?", "may I?" is a question         |
| the user decided something, or what did they decide? | `scripts/decisions.py find`, `new`, `list` — `guide decisions`      |
| write a session up as one plan                       | `migrate ledger`, then `migrate start` — `guide consolidate` first  |
| a batch landed: retire plans, carve out their tails  | `guide retire` first, then `refs <file>`, `--to <page>` to redirect |
| is this machine set up?                              | `doctor`                                                            |

A plan argument is a path, a filename, or a unique part of one (`scan-merges`). Every listing
command takes `--json`. `<command> --help` gives each one's flags.

## The rules that hold on every turn

1. **`status:` and `updated:` are written by `set-status`, never by hand.** It is the only thing
   that runs the gate and knows today's date. A hand edit bypasses the gate and leaves no trace.
   Statuses: `idea`, `planned`, `in-progress`, `blocked on <reason>`, `landed`, `abandoned`,
   `superseded by <plan>`. `planned` is refused while a `[NEEDS CLARIFICATION:]` is open, `landed`
   while that or an `[UNVERIFIED:]` is. When the gate refuses, tell the user what is open; never
   pass `--force` on your own. Record their answer with `resolve <file> [<words>] --answer '…'`,
   which turns the question into a `[DECISION:]` and keeps the question underneath.
2. **Where a plan goes is configuration, never a judgement.** `new` puts it in the right place. If
   it, `where` or any command exits 3, a decision is needed: ask the user, record it with the
   `config set` line it prints. When a store write stops with a message about links, follow the
   message; [`references/store-links.md`](references/store-links.md) is its background.
3. **Never write to another repo's working tree.** File it with `new <topic> --for <repo>`, which
   lands in that repo's store folder, and commit it at once with `commit`. The next session there is
   offered it by `absorb`. Never `cd` into another repo to work. **Filing is not where the work
   stops**: when what you are doing needs that change, a session in that repo takes the plan up now
   (`guide cross-repo`).
4. **Run `absorb` first in a session**, to see what is filed for this repo. **At the end of a batch
   the session that merges and pushes takes all of it in without asking**, `absorb --apply` in the
   main checkout, and names it in its report. A session in a worktree takes only the plan it was
   started for, `absorb --apply --only <file>`, and leaves retiring old plans to the user's own.
5. **Commit plans through `commit`**, which takes the named files alone through a private index, so
   another session's staged work never rides along. It derives the subject; give the why with
   `--body`. Run the repo's quality gate first. Rename with `rename`, never `git mv`.
6. **Nothing private reaches a repo you publish.** No employer, client, internal project, work repo
   or work email in any plan, file or commit message there. Before every push to a public repo run
   `scan --mode outgoing` and push only on 0 hits. Push a store with `push`, never `git push`.
7. **Anything turned up incidentally gets a plan** — a bug for later, a risk, an idea. Never leave
   it as future-work prose in a README, AGENTS.md, a doc or a code comment. A typo, a read-only
   question, or a change finished in the same turn needs no plan.
8. **Tag the claims that matter, one per line**, each opening its own line or list item:
   `[NEEDS CLARIFICATION: …]`, `[DECISION: …]`, `[PITFALL: …]`, `[DEFERRED: …]`, `[UNVERIFIED: …]`.
   **A question for the user has one home**: the decision record where the repo keeps them, else the
   list of `sessions.py ask` where that skill is installed, else the plan. Everywhere else holds a
   pointer to it, not a second text. Five is the whole vocabulary. A tag inside a code fence is an
   example, not an open item.
9. **Retire early, and carve the tail out.** An open plan costs every session that lists, searches
   or reads it, so retire as soon as the plan's main objective has landed and been pushed, not when
   its last bullet is done. What is not key to that objective (a later idea, a side finding, a
   question that gates nothing) moves to its own plan, or into the one that already owns the theme,
   and the parent retires. Do it at every batch boundary, through `guide retire`: it checks
   references, writes `## Migrated to`, and deletes in its own commit. Never delete a plan any other
   way.
10. **Consolidating a session is `migrate`, never a summary.** A summary loses what a later session
    needs; read `guide consolidate` before the first `migrate` command.

## A new plan

`new <topic>` writes `YYYY-MM-DD-topic.md` with correct frontmatter and the body skeleton:
`## Context`, `## Open questions` (each unresolved point an inline `[NEEDS CLARIFICATION: …]`),
`## Recommended direction`. **When you know what it says, give it all at once with `--body`**, and
no Read or Write follows. Promote in place, in the same file; never split one topic into two.
