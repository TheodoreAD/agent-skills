# Listing, creating and attaching

Read when the moment in the title arrives; SKILL.md keeps the rules for every turn.

## Contents

- [Run the script, don't re-derive it](#run-the-script-dont-re-derive-it)
- [Plans that belong to no repo yet](#plans-that-belong-to-no-repo-yet)
- [Asking what is open](#asking-what-is-open)
- [Which repo does a plan belong to?](#which-repo-does-a-plan-belong-to)
- [Creating a plan](#creating-a-plan)
- [Attaching evidence to a plan](#attaching-evidence-to-a-plan)
- [Don't stash future work in prose docs](#dont-stash-future-work-in-prose-docs)

## Run the script, don't re-derive it

[`scripts/plans.py`](../scripts/plans.py) (stdlib, read-only unless stated) owns every mechanical
step below: which directory a plan goes in, creating it with correct frontmatter, the status index,
the anchored tag greps, the promotion and deletion gates, inbound references. Run it instead of
opening files to work the answer out — the file reads are the expensive part, and each command below
is one of them.

**Write the path out in full on every call.** Shell variables do not survive between an agent's Bash
calls — only the working directory does — so a `P=…` assignment is empty by the next command and
every invocation below is the whole path:

```shell
python3 ~/.agents/skills/plan-conveyor/scripts/plans.py list
```

**`status:` and `updated:` are `set-status`' output. They are never lines you type.** This is a rule
about those two lines, not about any particular transition — it holds for `idea -> in-progress`, for
a bare `updated:` refresh, and for `landed`, the status that precedes deletion. Whatever else you
are editing in the file, the frontmatter is changed by `python3 <path> set-status <file> <status>`
and by nothing else, because that command is the only thing that runs the gate and the only thing
that knows today's date.

Measured across two repos and two sessions, 2026-08-30 and 2026-09-01: **four hand-edits, no gate
run.** Two `idea -> in-progress`, one `updated:` stamp that also dropped a `depends_on:`, and one
`idea -> landed` whose plan was then retired — `git rm` and all — in the next three commits. Every
one went through the file-editing tool. Neither session overrode a refusal; neither reached the code
path that could refuse. Both had this skill in context at the time, which is why the sentence above
is a rule about two lines rather than an argument that the gate matters.

[PITFALL: **the bypass leaves no trace, and the result is indistinguishable from a correct
promotion.** The frontmatter is well-formed, `list` renders the new status, and nothing records
whether the gate passed or was never consulted. In all four cases it would have passed — the tags
had been resolved first — but that was sequencing, not process.]

**Start here. These answer most sessions**, and nothing below is needed until the lifecycle reaches
it:

| the question                                            | the command                                                                                                                |
| ------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------- |
| **first call of a session, in any repo**                | `absorb` — silent unless something is owed                                                                                 |
| what is open? what should I work on?                    | `list` — see "Asking what is open"                                                                                         |
| which plans mention X?                                  | `search <words>` — every word, open plans, `--scope family` for every repo                                                 |
| where does a new plan go, and write it                  | `new <topic>`, or `new … --for <repo>`                                                                                     |
| **write up a session, its notes and docs, as one plan** | `migrate ledger`, then `migrate start <topic> --from <file>…` — **never a summary**; see "Consolidating a session's plans" |
| record a decision, pitfall or question as it happens    | `note <kind> "<one line>"` — the session's ledger, which `migrate` carries and gates                                       |
| is this machine set up, and how?                        | `doctor`                                                                                                                   |

<details>
<summary>The rest, by the moment you need them</summary>

```shell
# writing one down
python3 <path> where                        # which directories this repo reads and writes
python3 <path> repos --search <words>       # what each repo is for, to route a plan by
python3 <path> new <topic> --for <repo>     # something belonging to a repo you are not in
python3 <path> new <topic> --to store       # this repo's plan, kept out of a tree another session holds
python3 <path> commit <file>...             # commit these plans alone, subject read from the diff
python3 <path> pending                      # what is written but not committed, and what it would say
python3 <path> new <topic> --unscoped       # an idea with no repo yet
python3 <path> graduate <file> --to <repo>  # …once it has one

# working on it
python3 <path> set-status <file> planned    # refuses if the gate for that status fails
python3 <path> tags --tag DEFERRED          # anchored, across every plan this repo can see
python3 <path> tags --scope family --status in-progress   # …or every repo's, narrowed by status
python3 <path> search <words>...            # open plans containing every word, with the lines
python3 <path> about <file>...              # open plans that concern a file, before editing it
python3 <path> move <file> --to store       # a repo switching where it keeps plans
python3 <path> rename <file> <new-topic>    # takes its attachments and citations with it
python3 <path> attach <plan> <file>...      # copy evidence somewhere stable, and record it
python3 <path> migrate start <topic> --from <file>...  # several documents into one plan, losslessly
python3 <path> migrate check <plan>         # what of each source the rewrite has not accounted for
python3 <path> migrate finish <plan>        # the gate, then which sources may be deleted

# retiring it, and getting it back
python3 <path> refs <file>                  # inbound references, before retiring
python3 <path> refs <file> --to <page>      # those references, redirected; a dry run until --apply
python3 <path> archive --search <words>     # a retired plan, back out of git history

# keeping the machine right
python3 <path> scan                         # no private name reaches a repo you publish
python3 <path> push                         # scan what the push would publish, then push the store
python3 <path> sync                         # bring the remote in, settle known conflicts, scan, push
python3 <path> join <url> --dry-run         # what joining this machine's store to a remote would do
python3 <path> orgs                         # whose repo each directory is, from its own remote
python3 <path> link                         # which repository this clone is, and its store folder
python3 <path> links fix                    # move a store onto links, or repair them; --yes applies
python3 <path> install --explain            # set the machine up, one decision at a time; --json
python3 <path> fix --scope family           # plans below the plan standard; --diff, then --apply
python3 <path> rehearse -- <command>        # run any command against a throwaway copy first
```

</details>

Every command that lists plans or tags takes `--json` — `list`, `search`, `tags`, `refs`, `absorb`,
`pending`, `fix`, `doctor`, `install --explain` among them — so nothing there has to be parsed out
of its text output.

**`about <file>` finds about half of the plans that concern a file** (49% of those its commits name,
2026-12-23), from what the plans' text names and which plans the file's commits cite. So a plan it
lists is worth a look before the edit, and an empty answer proves nothing. The commits do most of
the work: a `Plan: plans/<file>.md` trailer is what makes the next session's answer better.

**A plan argument may be a unique part of its filename**, four characters or more:
`set-status
scan-merges planned` finds `2026-01-02-scan-merges.md`, and several matches are listed
rather than guessed between.

**The file argument is positional where a command requires one** — `set-status`, `move`, `refs`,
`graduate` — **and `--file` where it narrows a default of every plan**: `tags`, `archive`. Measured
2026-08-30: a session that had just run `tags --file <name> --tag DEFERRED` reached for the same
shape on the next command, ran `refs --file <name>` for seven files in one loop, got
`unrecognized arguments: --file` seven times, and re-ran the whole loop.

## Plans that belong to no repo yet

An idea, task or exploration that has not earned a repo goes to `$PLANS_HOME/_unscoped/`:

```shell
python3 <path> new <topic> --unscoped     # works anywhere, including outside any git repo
python3 <path> list --scope unscoped      # the repo-less backlog on its own
python3 <path> graduate <file> --to <path inside the new repo>
```

`graduate` routes the file through the destination repo's own rule — into its committed `plans/`, or
into that repo's store directory — and stamps the `repo:` frontmatter when the destination is the
store. Do it the moment the repo appears, not later: an unscoped plan whose work has moved into a
repo is a plan nobody will find again.

## Asking what is open

**Answer "what plans do we have" and "what should I work on" with one `list` call, not by opening
plan files.** The scope is chosen for you:

```shell
python3 <path> list                       # auto: this repo when in one, the machine when not
python3 <path> list --scope family        # every repo, always
python3 <path> list --stale 14            # only what nobody has touched in a fortnight
python3 <path> list --since 2026-08-01    # only what moved on or after a date
python3 <path> list --tag DEFERRED        # only plans carrying that open tag
python3 <path> list --all                 # include landed, abandoned and superseded
python3 <path> list --limit 0             # every idea, uncapped
```

`--scope auto` is the default and resolves to `repo` inside a routed repo, `family` outside any repo
and inside the store itself — so a session that has cd'd nowhere in particular gets the machine-wide
answer without asking for it.

**Repo scope reads the repo's `plans/`, its store mirror, _and_ the unscoped area, whatever the
route says.** A route decides where a _write_ lands; letting it decide what a _read_ can see is what
kept unscoped plans invisible from every repo on a machine whose roots are all `mode = "repo"`
(confirmed 2026-08-29) — the plans with no other route back to attention were the ones nothing
surfaced.

`--stale` and `--since` are opposite questions and treat an unstamped plan oppositely: `--stale`
keeps it (nothing says it was touched), `--since` drops it (nothing says it moved). Neither bounds
the default output — the cap below does that, because a date window's size is not predictable.

**Output is bounded, and only the `idea` tier is capped.** `in-progress`, `blocked` and `planned`
are limited by how much work can actually be in flight; `idea` grows forever, so it is the only
group whose cost is unbounded. The cap is `[view] idea_limit` (default 10), `--limit` overrides per
call, and the footer always says how many rows were elided. **Never read a capped listing as the
whole set** — if you are about to conclude something about every plan, pass `--limit 0` first.

One thing only `--scope family` reports, because no per-repo command can see it: **`depends_on` as a
blocked-by view**, summarised as counts. The plans themselves print under `--scope repo` in the repo
being waited on, as "waiting on this repo" — that is where the wait is actionable, and printing
every edge machine-wide is a section that grows with the corpus exactly the way the idea tier does
(measured 2026-08-29: 22 of 81 lines).

**Status drift prints at every scope, and a drifted status is not what it looks like.** A status
outside the vocabulary — `done` where `landed` is defined, or a free-form paragraph where an enum
belongs — renders as its own group heading, so at repo scope it reads as a deliberate `blocked on …`
rather than as a mistake. Family scope is still the only view that catches drift in a repo nobody is
working in, and it found the first two instances (2026-08-29) and two more (2026-09-02) — but it is
the wrong _only_ place to report it, because writing into another repo is out, so every finding had
to be filed as a plan and wait for the one session that would never be shown it. Nothing about the
check needs the family: the vocabulary is a fixed enum, so one repo has everything required.

[PITFALL: **a drift that reads as a synonym hides more than one that reads as prose.** A paragraph
where an enum belongs is obviously wrong to any reader. `done` is a single plausible word that
renders as a tidy heading — and it is the more consequential of the two, because it quietly asserts
the plan is finished while `landed`, the vocabulary's real terminal status, is **gated**:
`set-status landed` refused that same plan on an open `UNVERIFIED` tag the moment it was asked. The
synonym did not merely mislabel the state, it routed around the check. Drift is therefore read off
the _unfiltered_ set — a `landed by hand` is grouped as terminal and would otherwise be dropped from
the rows before the check ever saw it.]

**A terminal-status plan is hidden from the rows but never silently.** `plans/` is a working set
that empties out, so a `landed` plan still sitting in one is a retirement owed; the footer counts
them and `--all` shows them. That count is often the most useful line in the output.

Like `repos`, family output names work repos: use it to decide what to work on, never paste it into
a repo you publish.

## Which repo does a plan belong to?

When content could plausibly belong to more than one repo, don't grep repos to decide, and don't
guess:

```shell
python3 <path> repos --search "<the words the plan is about>"
```

It prints every repo under the projects root with its route and a one-line description — the
config's `[about]` entry, else that repo's README first line — ranked by the search words. Take the
top two or three and put them to the user as `AskUserQuestion` options with those descriptions as
the option text: an informed guess to confirm, not an open question. Record a better description
with `python3 <path> describe <repo> "<what belongs there>"` whenever a README's own line turns out
to be a poor answer. That listing names work repos, so it is for choosing a destination — never
paste it into a repo you publish.

## Creating a plan

`python3 <path> new <topic>` — kebab-case topic, one file per topic. It writes `YYYY-MM-DD-topic.md`
in the route's write directory with the frontmatter already correct:

```yaml
---
status: idea
updated: YYYY-MM-DD
repo: <origin URL> # store-held plans only — location no longer names the repo
---
```

**Write it in one call when you know what it says**: `--body` takes everything below the
frontmatter. In PowerShell a single-quoted here-string keeps backticks, `$` and quotes as typed; in
a POSIX shell, `--body "$(cat <<'EOF' … EOF)"` does.

```powershell
python <path> new retry-on-timeout --status in-progress --body @'
# Retry on a timeout

## Context

The client gives up at the first timeout, and the job starts over.
'@
```

Without `--body` you get the skeleton to fill in, which has to be read before it can be written
over.

Body: `## Context` → `## Open questions` (each unresolved point marked with an inline
`[NEEDS CLARIFICATION: ...]` tag) → `## Recommended direction` (rough, non-prescriptive).

**The first sentence under `## Context` says what the plan is for**, in words somebody would search
for: `list --gist`, `search --gist` and `about` show it, and an agent choosing a plan for a piece of
work chose right from it as often as from a summary written for the purpose (2026-12-23). Dates, a
status, or whom it came from go after it.

**This applies to anything turned up incidentally, not only to deliberate design requests.** A bug
worth fixing later, an idea worth brainstorming, a risk worth mitigating — each gets its own file.
Never leave it as future-work prose in `README.md`, `AGENTS.md`, a docs page, or a code comment:
those describe current state, and prose has no status field, so nothing ever prompts anyone back.
(Confirmed live 2026-08-23: a known test-coverage gap sat in a `README.md` as "a real gap… not yet
fixed" instead of a plan file, invisible to anything scanning `plans/` for open work.)

## Attaching evidence to a plan

A plan citing a log in Downloads, a scratch directory, or the transcript its own `source_session`
names is citing something that stops existing — the transcript on a timer, the others the next time
anyone tidies up. `attach` copies the file somewhere stable and writes a row into the plan saying
what it took:

```shell
python3 <path> attach <plan> <file>...           # size decides where each one goes
python3 <path> attach <plan> <file>... --commit  # evidence someone will read
python3 <path> attach <plan> <file>... --local   # bulk output, or something that must stay exact
```

**Two destinations, and only you can judge the axis that matters.** A file at or under
`[attachments] commit_limit_kb` (1024 by default) is copied into a directory beside the plan, named
for it, and committed with it; anything larger goes to the store's `_attachments/` area, which git
never sees. Size is the half a script can judge, so it picks the default — the flags are for the
other half:

| the file                                    | where it belongs |
| ------------------------------------------- | ---------------- |
| another agent's investigation, a screenshot | committed        |
| a multi-megabyte log, a data dump           | local            |
| anything that has to stay byte-exact        | local            |

[PITFALL: **a committed attachment is an ordinary file in that repository and goes through its
gate.** `dprint` reflows markdown, so an investigation report committed as `.md` stops being
byte-exact the first time the gate runs — silently, because the gate rewrites it and passes. Use
`--local` when the exact wording is the evidence.]

**A local attachment is the only copy of that file**, and `attach` says so every time it writes one.
It is in no git history, so `archive` cannot bring it back, and on a contractor device it sits in
the tier that deliberately has no remote. The plan's row carries a sha256 so a later reader can tell
it from a different file of the same name; whether to keep the original as well is your call.

**A row never names where the file came from.** Independence from an ephemeral path is the whole
point of copying it, and a source path can carry a client directory or an account name into a repo
you publish. Say in prose what the file is and what it shows; the row carries name, size and digest.

`scan` sees a committed attachment like any tracked file and cannot see a local one. That asymmetry
is deliberate rather than a gap — the local half never leaves the machine.

**Attachments travel with their plan.** `absorb`, `move` and `graduate` carry the directory, and
`commit <plan>` takes the plan and its attachments as one commit. A directory already sitting where
they would land blocks the move exactly as a name collision does: two things claiming one name is a
merge, not a rename.

At retirement the committed half is deleted with the plan and stays reachable in the history
`archive` reads. The local half is **named by `refs` and left alone** — deleting it is the one
irreversible step in a procedure built to be reversible, so it is a decision to put to the user.

## Don't stash future work in prose docs

Applies to any narrative doc — `README.md` and docs pages included, not only `AGENTS.md`. Each
should describe the repo as it is right now. A known bug, an unfinished feature or an open risk
belongs in its own plan file, linked from the doc if it is worth a pointer, never spelled out there:
prose future-work rots into a permanently-true-sounding sentence, or worse, an already-fixed problem
still calling itself "not yet fixed".

`AGENTS.md` (or any equivalent instructions file) gets the strictest version: instructions for
developing and deploying the repo only — never planning, ideation, or a status report. Three drifts
worth auditing for:

- **Dated status narrative.** "Status: implemented and exercised live 2026-08-14" is a changelog
  entry, not an instruction — true today, stale tomorrow. Trim to an undated statement of what is
  architecturally true now, and drop the "as of `<date>`, confirmed working, tests pass" framing
  entirely; that belongs in a commit message.
- **Stale implementation claims.** "These functions are stubs", "not yet confirmed" — silently rots
  once the work lands. Don't prose-review these: grep the code for the thing described (e.g.
  `rg NotImplementedError` before trusting a docstring that claims it) before deciding whether a
  passage is accurate, superseded, or safe to cut.
- **Speculative asides.** "This might be cheaper a different way once X is understood" is a musing,
  not an instruction. Either it is a real open question deserving its own plan file, or it is colour
  already captured in the rationale home and can just be dropped.
