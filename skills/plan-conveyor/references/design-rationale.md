# Design rationale for the `plan-conveyor` convention

This is the deep version of [`SKILL.md`](../SKILL.md) — why the convention looks the way it does,
what it borrows from established prior art, and what it deliberately rejects. It lives inside the
skill directory, not in a `contributing/`-style doc in whichever repo authored the skill, so it
travels with every copy the skill's distribution mechanism produces — a reader in any repo that has
this skill installed gets the same reasoning a reader of the source repo would.

## Why frontmatter, not filename/prose parsing

A plan's lifecycle state needs to be visible without opening the file (skimming a directory listing,
running a status report across many plans) and without re-deriving it from prose that might say
"landed" in one sentence and mean something looser than the formal sense. A small, closed-vocabulary
YAML frontmatter block is the cheapest mechanism that's both human-editable and machine-greppable —
no parser beyond a YAML frontmatter reader, no ambiguity about what a given value means.

## Status vocabulary, in full

```yaml
status: idea | planned | in-progress | blocked on <reason> | landed | abandoned | superseded by plans/<file>.md
updated: YYYY-MM-DD
depends_on: [<repo-name>, ...] # optional
```

- **`idea`** — exploratory only: open questions, no committed build order. Use inline
  `[NEEDS CLARIFICATION: ...]` markers (borrowed verbatim from GitHub Spec Kit's `spec.md` template)
  for each unresolved point instead of a loose prose list — it's greppable
  (`rg "NEEDS CLARIFICATION" plans/`) across every idea-stage plan in the repo at once, so nothing
  requires opening every file to find what's still unresolved. Resolve every marker before promoting
  to `planned`.
- **`planned`** — full design written (Context/Design/Files touched/Verification), not yet started.
  Named to match Spec Kit's and Rust RFC's own vocabulary for the same stage, rather than inventing
  a new word for something that already has a common name.
- **`in-progress`** — actively being implemented, not yet landed. The single most valuable addition
  over a smaller status set: without it, "fully designed, not started" and "half-built, then went
  quiet" are indistinguishable months later, which defeats the entire point of tracking status at
  all.
- **`blocked on <reason>`** — started (or planned), then stalled on something external: an upstream
  fix, a decision, hardware, another repo's change (see `depends_on` below). The reason lives inline
  in the status string — same string-folding pattern as `superseded by`, no separate field to
  maintain. Mirrors Rust RFC's `postponed` and PEP's `Deferred`, without either's multi-year
  governance weight.
- **`landed`** — implemented and verified. **Transient, not a resting state** — see "Retirement, not
  archiving" below. This is the one place this design deliberately parts ways with ADR/PEP
  convention, where the equivalent status (`accepted`/`Final`) is permanent.
- **`abandoned`** — explicitly killed before landing. Also transient.
- **`superseded by plans/<file>.md`** — a `landed` plan whose decision was later reversed by another
  plan; the replacement's path is folded directly into the status string rather than living in a
  separate field. Also transient, once the successor itself lands.

No `created:` field: the filename's date already is the creation date, and repeating it violates the
general principle of not adding a field "just in case" it's useful. `updated:` is the one genuinely
new fact frontmatter adds — freshness at a glance, without `git log` or parsing the filename.

### Why the "never hand-edit these two lines" rule sits where it does

`SKILL.md` states, in its **command surface** section rather than under **Promoting a plan**, that
`status:` and `updated:` are `set-status`' output. Both halves of that placement are a decision
taken against measured evidence, and they are the kind that reads as arbitrary once the evidence is
deleted.

**Wording first, and the cheapest of three options.** Settled 2026-09-02 against four measured
hand-edits across two repos and two sessions. The two rejected options were both more expensive than
four occurrences justify: folding the transition into a normal editing flow means `set-status` grows
a mode that edits the body, and after-the-fact detection is a separate open question that this
decision does not foreclose. The ordering argument is the durable half — **the sentence has to be
tried first anyway, or a detector's hit rate is measured against a rule nobody was told.**

**Not aimed at "promotion", because none of the measured cases was one.** Two of the four were
`idea -> in-progress`, one was `idea -> landed`, one was a bare `updated:` restamp. A rule living
under **Promoting a plan** reads as being about `idea -> planned` specifically and would have been
invisible to every case actually observed. So it is stated as a rule about **two lines** rather than
about a transition, which is what makes it reachable by a session that has not classified what kind
of transition it is making.

**And the argument the rule makes is deliberately not "the gate matters".** A session that never
consulted the rule is not persuaded by a stronger claim about the gate; what reaches it is that
these two lines are a command's output rather than something to type. The `updated:` half is the
tell: a session that hand-edits `status:` also hand-stamps `updated:`, and gets it right only
because it happens to know today's date.

The bypass itself is recorded as a `[PITFALL:]` in `SKILL.md` alongside the measurement, because the
thing worth knowing is that it **leaves no trace** — well-formed frontmatter, `list` renders the new
status, and nothing distinguishes a gate that passed from one that was never consulted. In all four
measured cases the gate would have passed; that was sequencing, not process.

### `depends_on`: cross-repo dependencies

A single-machine, poly-repo setup (a shared tooling repo, several small standalone-tool repos, and
whatever else this skill gets installed into) means a plan in one repo can genuinely require a
change in another repo first. `depends_on: [<repo-name>, ...]` — a flat list of bare repo names —
records that fact structurally instead of only in prose. It complements rather than duplicates
`blocked on <reason>`: `depends_on` is the structural, greppable fact of _which_ repos a plan
touches (usable across an entire multi-repo tree, e.g. `rg "^depends_on:" */plans/*.md` from the
parent directory that holds every repo as a sibling), while `blocked on <reason>` is the lifecycle
statement of _why work is currently stalled_, which may or may not be about a cross-repo dependency
at all. Optional, omitted by default — most plans are single-repo and gain nothing from it.

## Tag vocabulary

The `status` field describes a whole file. The five inline tags describe individual _claims_ inside
it, and they exist for one concrete reason: without them, retiring a plan means re-reading it and
judging every passage, and the thing that gets missed is unfinished work. Discovered by measuring
rather than by reasoning — auditing one real repo's five `landed` plans found **three** carrying
live unfinished work inside files the retirement procedure ends by deleting. `[DEFERRED:]` and
`[UNVERIFIED:]` turn that from a reading task into a gate that blocks.

`[NEEDS CLARIFICATION: ...]` came from GitHub Spec Kit and predates the rest. The other four extend
its shape rather than introducing a second one — Spec Kit has no other inline semantic marker, so
there was no upstream vocabulary to adopt wholesale.

**Naming.** `PITFALL` over `GOTCHA`, which is too informal for a doc that outlives the session, and
over `WARNING`/`CAUTION`, since GitHub markdown alerts already own `[!WARNING]`/`[!CAUTION]` and
would muddy both the semantics and the grep. `CAVEAT` was the runner-up, rejected because a caveat
_qualifies a claim_ whereas these entries are traps someone actually fell into. `FOOTGUN` was
considered and rejected as too casual.

**Why line-anchored.** Found by piloting: a bare `rg '\[DEFERRED:'` also matches prose _mentions_ of
a tag, so the document defining the convention reports the largest backlog in the repo. Requiring
tags to open their own line, and anchoring the pattern, took false positives to zero on the pilot
repo. This is the cost of choosing a bracketed marker over something syntactically rarer — worth
paying for consistency with the existing Spec Kit marker.

**Why not more tags.** Vocabulary size trades against consistency of use, and inconsistent tags are
strictly worse than no tags: the greps still return results, so they get trusted while being
incomplete. Related, `[VERIFIED:]` is deliberately absent — it is a landed plan's default state, so
it would tag nearly every paragraph. Its absence is the signal instead, which costs nothing to
check.

## Retirement, not archiving

Architecture Decision Records, Python PEPs, and Rust RFCs all use an explicit status field — and all
three keep every record forever, because their job is durable institutional memory: "can this
decision still be trusted?", asked years later, by people who weren't there when it was made. That
permanence is a deliberate, reasonable choice for those formats, and a deliberate **non-goal** here.
`plans/` is meant to be a working set that empties out over time, not an ever-growing archive that
has to be read cover-to-cover to know what's still true.

That doesn't mean discarding freely, though. A plan file itself is disposable once its content is
safely elsewhere — but anything that was genuinely costly to work out (debugging that took more than
a couple of tries, an investigation with a non-obvious conclusion, rejected alternatives and why) is
presumed to have future value until proven otherwise, never dropped just because the code shipped. A
plan's durable content has exactly three legitimate final homes:

1. **The executed code itself** — for changes that need no further explanation beyond what the code
   and its own comments already carry.
2. **Usage docs** — anything about how a person or agent uses the result. A `docs/` tree in repos
   that have one.
3. **Design rationale** — settled decisions, rejected alternatives and hard-won gotchas. Some repos
   have exactly this bucket as a `contributing/` tree (e.g. `contributing/verify.md`,
   `contributing/cli-allowlist.md` in the repo this skill was authored in — "every gotcha the first
   implementation pass hit," read before re-deriving or "simplifying" something that was already a
   deliberate tradeoff). Others put it in a package's own `references/`, a `docs/` section, or a
   code comment.

**`SKILL.md` names these three by role rather than by path, and that wording is load-bearing.** It
said `docs/` and `contributing/` literally until 2026-08-28, in eleven places including its own
`description` frontmatter — which meant the convention silently assumed one repo's layout. The
failure showed up the moment the skill was published from a repo that has neither directory, by a
deliberate decision to keep rationale in each skill's own `references/`: the retirement procedure
named two destinations that did not exist, and retiring anything there would have had to either
invent them or ignore the instruction. Naming roles costs nothing and travels; naming paths
described one family's directory names to every consumer.

Once a plan's content is genuinely in one of those three homes, the plan file has no remaining job.
Git history is the fallback permanent record for the _file_ itself, if anyone ever needs to dig up
exactly how it was worded — but that fallback exists for recovering an old plan file, not as a
substitute for actually migrating content someone would otherwise have to dig through git log to
rediscover. The retirement procedure in `SKILL.md` operationalizes this: preserve by default, name
the destination explicitly, fix any references that would otherwise dangle, and only delete once
that's genuinely done — asking first whenever there's real doubt, since deletion is a one-way door
that git history only partially undoes (it recovers the file, not the judgment call that nothing in
it still mattered).

### Why retrieval is a command, not a directory of retired plans

Backlog.md keeps completed work in a `completed/` directory, and the opposite rule was settled with
the user on 2026-08-29: a retired plan is deleted, everywhere, and git history is the archive. What
the user named as the thing that makes that comfortable is retrieval — "deleted" and "unfindable"
are the same state until one command separates them — so `plans.py archive` was built the same day.
Four choices in it are load-bearing:

- **The deletion commits are the index** (`git log --diff-filter=D --name-only -- plans/`). Nothing
  is maintained, nothing can drift out of date, and a plan deleted by a session that never heard of
  this skill is still found. A `completed/` directory is a second working set that has to be curated
  forever; this is a query over what git already recorded.
- **The content search is git's pickaxe over every version, not a grep of final states.** The
  passage someone comes back for is often the one edited _out_ of a plan before it landed, which no
  search of the deletion blob would ever return.
- **Nothing is restored to the working tree.** The content comes back on stdout. A resurrected file
  carrying a stale `status` is precisely the permanent archive this convention rejects; if the work
  is live again it earns a new plan file, dated today.
- **Each row leads with the plan's `## Migrated to` destinations.** The honest answer to "where did
  that go" is usually a docs page, not the deleted file — the retrieval command and the migration
  section are one mechanism seen from either end, which is also why the section is committed
  separately (above).

Two traps hit while building it, both silent:

- **A phrase in a plan has been reflowed by the repo's formatter**, so a literal pickaxe search for
  anything longer than two words misses a file that plainly contains it. The words are joined with
  `[[:space:]]+` under `--pickaxe-regex` instead.
- **Python counts `\x1c`–`\x1f` as whitespace.** A record separator leading `git log --format`
  output is eaten by an ordinary `.strip()`, after which the first commit header parses as a
  filename and the newest retirement in every repo goes missing. The separator has to be detected
  _inside_ the line, not at its start.

And one case that looks identical to a retirement and is not: a plan **moved** from a repo to the
store leaves a deletion commit behind exactly like a retired one. `archive` cross-checks every hit
against the plans that exist now and marks those rows `still live`, because handing back a stale
copy of a file that is live elsewhere is worse than returning nothing.

### Why the landing session retires its own plan (2026-09-06)

The rule was settled against the one backlog this convention has produced, and the backlog is the
argument. Sixteen terminal plans stood in one repo; **fifteen of them reached `landed` on a single
day**, verified from git rather than from the `updated:` stamps by finding the first commit in which
each file's frontmatter carried a terminal status.

**That distribution is what exposed the throttle's real meaning.** `absorb`'s aged prompt fires at
`updated + 3 days`, so on the morning after that day it printed nothing at all: the entire backlog
was invisible to the one mechanism built to raise it, and would have arrived three days later as
fifteen rows in a prompt that shows five. The first substantive run of the prompt would have been
its worst — precisely the outcome the prompt's own scope note had tried to avoid by declining to
fold an existing backlog into the change that added it.

So the throttle is about **nagging**, not readiness. It answers "when should this be put in front of
somebody who did not write it", and a session holding the context is not that somebody. Reading it
as a readiness bar is what produced the pile: every productive session left its landings for later,
and later was three days away and belonged to nobody.

The competing argument — that a plan is easier to retire once its change has survived a few days —
did not survive contact with the work. **The expensive half of a retirement is establishing what the
destination already covers**, and that is exactly what the landing session has just done. Nothing
about a few days' soak makes it cheaper; it only makes the reading happen twice.

Four batches drained the sixteen in one session, and three findings from that pass are worth keeping
because they are the shape of the work rather than its outcome:

- **The conclusions had almost all shipped; the rejected alternatives had not.** Rules were in skill
  bodies, frequently better worded than the plan that produced them, and code contracts were in
  comments and tests. What was homeless every single time was the option not taken and the
  measurement that killed it. One plan even recorded the objection that would have blocked its own
  fix, together with the measurement retiring it — an objection stated in a plan is a claim, and
  claims in plans are measurable.
- **Batching by destination beats batching by age**, and the destination has to be confirmed by
  reading. A count of which skill each plan mentions mis-assigned a plan in three of the four
  batches, always the same way: a plan discusses the tool it found the problem in while concluding
  about the tool that has to change.
- **The best rationale section usually existed in no single plan.** Four of the sixteen turned out
  to be one finding wearing four faces, visible only because they were read as a set — which is the
  reason the retirement procedure says to organise a rationale home by the question a reader arrives
  with rather than one file per retired plan.

### Why the sibling-repo check is a step and not a nicety

Confirmed 2026-08-26, retiring a scaffolding plan: its tuned basedpyright profile had since moved to
a sibling repo's own rationale page, which had **reversed two of the plan's conclusions** on better
evidence. Migrating the plan's version verbatim would have restated both as current, in a second
location, reading as authoritative. The general shape — a plan that designed something later
extracted elsewhere is describing a decision another repo now owns and keeps current — is why step 1
of the retirement procedure says to check the owning repo before writing anything.

### Why `## Migrated to` is committed before the deletion

Because git records it nowhere otherwise. A commit that both adds the section and deletes the file
shows, in its own diff, only the removal; the added text is never part of any tree that survives.
Anyone later asking "where did this plan's content go?" reads the deletion commit and finds nothing
— which is precisely the question the section exists to answer. Two commits, in order, and the
answer is permanently in history.

### Why the quality gate applies to markdown

Recurring CI failures in the repos using this convention were audited on 2026-08-23. After one-off
causes were fixed, **every remaining recurring failure was a doc-only commit that skipped the gate**
— a `plans/*.md`, `AGENTS.md` or `SKILL.md` line-wrap reflow a formatter would have fixed locally.
Agent sessions treat "just markdown" as exempt; formatters do not. The rule in `SKILL.md` is stated
as an imperative with no exception clause for that reason.

### Worked example: retiring this repo's own first three landed plans

The first real dogfood of this procedure (`power-user-linux-setup`, 2026-08-14) retired
`2026-08-08-devcontainer-pipeline.md`, `2026-08-10-corporate-proxy-daemon.md`, and
`2026-08-13-devcontainer-mounts.md`, plus the tracking plan that scheduled the work. Two things from
that pass are worth carrying forward as the procedure's own lessons, not just its outcome:

- **"Default: preserve" is a check, not a guarantee of new writing.** Two of the three plans needed
  **zero** new `contributing/*.md` content — their design rationale (a devcontainer.json-vs-baked-
  image tradeoff, a `stable`-tag pin/float decision, an SSH-agent-forwarding default) turned out to
  already be fully present in `docs/dev-container.md`'s prose, written at landing time. Only the
  third plan's content — rejected alternatives (`cntlm`, a hand-rolled NTLM/Kerberos
  implementation), the reasoning behind a three-task `check`/`fix`/`install` split, and one
  narrowly-scoped bugfix (a restart/verify race condition) — wasn't captured anywhere else, and got
  a genuinely new `contributing/corporate-proxy.md`. The lesson: always check whether `docs/*.md`
  already covers the rationale before writing something new — duplicating it wastes the retirement
  pass' effort and leaves two copies to drift apart later.
- **The "commit the `## Migrated to` addition before deleting" rule (`SKILL.md`, step 2) is not
  optional busywork — it's the only way the section is ever recorded at all.** If a plan file is
  edited to add the section and then deleted in the _same_ commit, `git log -p -- plans/<file>.md`
  never shows the addition: a deletion commit's diff is computed against its parent's last
  _committed_ state, and if the addition was never committed on its own, the parent's state never
  had it either — the file just vanishes as if the section had never been written. Two small commits
  (add the section; separately, delete the file plus fix dangling references) is what actually makes
  the destination discoverable later via `git log -p` on the dead path.
- **Dangling references aren't confined to `AGENTS.md`/`docs/`/`contributing/`.** This pass found
  citations to a plan's own path inside `tasks/proxy.py`'s module docstring and a function docstring
  — code commentary explaining _why_ a design choice was made will naturally cite the plan that made
  it, the same way narrative docs do. A scoped grep of only the "obvious" narrative locations misses
  these; grep the whole repo for the filename instead.

### Worked example: migrating a legacy `PLAN.md` (2026-08-14)

This repo predated the convention entirely: one `PLAN.md` accumulated remote-research notes, a
live-spike log, several fully-landed design decisions, and one genuinely still-open thread (whether
to build support for a second site, blocked on an unresolved ToS question), all in one file, cited
by name from ten other files (`AGENTS.md`, `README.md`, and docstrings/comments across most of the
package). Two follow-on lessons, beyond confirming "Migrating a legacy single plan file"
(`SKILL.md`) works as described:

- **A quoted section title is part of the reference, not decoration on it.** The mechanical part of
  this migration (`sed 's/PLAN\.md/contributing\/design-notes.md/g'`) was necessary but not
  sufficient — dozens of hits looked like `PLAN.md "Proposed architecture"`, and the new document
  didn't use that heading (it became "Why CDP-attach and real DOM interaction, not a hand-crafted
  API client" once organized under its own topic). Anyone following the reference would land in the
  right file but have to search for the claimed section and not find it. Fixing the path and leaving
  the stale quoted title is only a half-fix.
- **Not every citation should point at the new design-rationale doc.** A few references cited
  `PLAN.md "Setup: the dedicated Chrome instance"` — but that recipe was always usage-facing and had
  already been duplicated verbatim in `AGENTS.md`'s own "Operational dependency" section since it
  was written. Migrating that content into `contributing/design-notes.md` too would have created a
  third copy of the same paragraph. The fix was to repoint those specific references at the
  `AGENTS.md` section that already existed, not to migrate more content.

## Relationship to a repo's own `AGENTS.md`

`status:` frontmatter is a plan's own machine-greppable lifecycle marker, updated the moment its
state changes. A repo's `AGENTS.md` (or equivalent) typically stays a separate, curated narrative
index of what's currently true about the repo, written at landing time. The two are decoupled
day-to-day — don't strip "landed"-style language out of `AGENTS.md` just because a plan's
frontmatter also says so, since it serves a different reader (someone skimming for context, not
auditing plan state) — but retirement is the one moment they must be kept in sync: once a plan file
is actually deleted, any `AGENTS.md` prose citing that exact path needs to be repointed (to wherever
the content actually migrated) or have the dead reference dropped.

`AGENTS.md` also accumulates drift independent of any single plan's retirement, and periodically
deserves the same scrutiny on its own. Worked example: the same session above continued with a
second `/plan-conveyor` pass, this time auditing `AGENTS.md` itself per an explicit ask to leave it
clean of "any planning or ideation." That surfaced the two patterns "Keeping AGENTS.md itself clean"
(`SKILL.md`) now names concretely — a "Status: ... exercised live 2026-08-14" heading that was pure
changelog framing wrapped around otherwise-fine architecture facts, and a "Parsing" section still
describing three functions as raising `NotImplementedError`, a claim `rg
NotImplementedError` showed
was no longer true anywhere in the file: the functions had been fully implemented in an earlier,
unrelated session, and nobody had gone back to update the prose that said otherwise. Neither was a
`plans/*.md` retirement in the formal sense — no frontmatter, no file to delete — but both are the
same underlying failure mode as a stale plan reference: prose asserting something about the repo's
state that stopped being true, with nothing forcing a revisit.

## Where a plan lives: the repo, or the store outside it

The convention's original assumption — a plan can be committed to the repo it describes — holds for
repos you own and fails for everything else. Measured 2026-08-28 across one working machine: of
eight project roots, seven were employer or client work, and **no repo outside the personal root had
a `plans/` directory at all**. Those sessions still planned; the planning just evaporated, because
adding a `plans/` directory to a large repo under review pressure is not available.

The store (`$PLANS_HOME`, default `~/plans`) is the parallel path for exactly those repos. It is not
a migration: repos that can hold their own plans keep holding them, and nothing moves.

### Why the route is configuration, not a heuristic

The tempting rule — "if the repo already has `plans/`, write there; otherwise use the store" — is
wrong on the case that matters most: a **new** repo you own has no `plans/` yet and would route its
first plan out of the repo forever. Keying off a root prefix (`github.com-personal/*` → repo) is
right for the common case but has to be overridable per repo, in both directions: a personal repo
that shouldn't carry plans, a client repo that welcomes them. That is a config file, and the
resulting shape — exact repo entry, then longest root prefix, then a default — is the smallest thing
that expresses all four cases.

`both` exists because switching is a state, not an instant. A repo that stops storing plans inside
itself still has committed plans to read (`{ mode = "both", write = "store" }`), and one adopting
in-repo plans still has store-held ones (`{ mode = "both", write = "repo" }`). Without it, a switch
silently orphans half the corpus.

`[roots]` keys are path **prefixes** and `[repos]` keys are whole paths, and the distinction is
load-bearing in two places. The first is that only a directory _holding_ repos is a root at all, so
neither `doctor` nor the install walkthrough ever asks about a repo cloned straight into
`projects_root` — reported by the user 2026-09-07, because on the flat `~/projects/<repo>` layout
every clone on the machine would otherwise be listed as an undecided root. One warning per repo is a
problems list nobody reads, `default` already answers every one of them, and the per-repo answer is
made once when a plan is first written there. The second is the sharp edge below.

A repo cloned straight into `projects_root` has no prefix, so a `[roots]` entry naming it is never
consulted and the repo falls through to `default`. Reproduced 2026-08-29 against a scratch root —
`where` reported `(default)` while an entry naming that exact repo sat in the config, unread. The
entry is left inert rather than made to match, because letting `[roots]` match a whole path
collapses "a directory containing repos" into "a repo" and that distinction is the only thing the
two sections are for; what changed is that `where` and `doctor` now name the mistake and print the
`[repos]` spelling that works. Worth knowing because the flat `~/projects/<repo>` layout is the more
common one in the wild — the `<host>-<org>/<repo>` shape this skill was written against is the
unusual one, so this was a portability defect in a published skill rather than a local quirk.

### Why ownership is read from the remote, and where `[orgs]` sits (2026-09-07)

Asked for by the user: _"a repo in an org that is not the user should be confirmed whether to have a
plans/ directory, since orgs almost always have their own work trackers"_ — with the evaluations in
the script and deterministic, and config keyed on organisations so a mistake is caught early and put
to the user as a decision rather than inferred.

Four choices were settled in building it.

**The remote, not the directory.** Everything else in this convention keys off the path under
`projects_root`, which is a filing convention: one person's `github.com-acme` is another's `work/`.
A remote is the repository's own answer, and it is the only one that survives a clone being moved.
The two disagree exactly where it matters — one fork from somebody else's organisation filed under a
root routed `repo` — and that clone is invisible to every path-based rule the machine has.

**`[orgs]` beats `[roots]` and loses to `[repos]`.** The precedence question is "which of these is
about the repository", and only two of them are: `[repos]` names one, `[orgs]` names who owns it,
while `[roots]` names a directory it happens to sit in. Putting the org layer below the root layer
would have left the disagreement above unresolvable except per repo, which is the entry the user
would have to write once per clone rather than once per organisation.

**The refusal is silent until `own_accounts` is set, and that is the design rather than a gap.**
With nothing to compare against, every owner reads as foreign — so the check would fire on every
`repo`-routed repository on the machine the moment it shipped, which is how a check gets configured
away instead of answered. A repo with **no remote** does not trigger it either: it is local, nobody
could have agreed or objected, and absence of evidence is not evidence.

**And `own_accounts` is never derived.** `install --explain` suggests the commonest remote owner
under a public root, because turning an open question into one to confirm is most of the value — but
recording that answer automatically would be wrong precisely on the machine this feature is for. On
a corporate box the commonest owner is the employer, and marking their organisation as the user's
own makes every check downstream pass silently, which is worse than having no check.

### Why a work device defaults to the store, and a contractor device still asks (2026-09-07)

The same request continued: _"for corporate contexts where everything is owned by a corp, the
default should be all plans go to the central store except for the ones that belong to the user's
personal repos on the GitHub Enterprise instance, if not using github.com."_

The device axis already existed for the store split, and it carries this cleanly: on a `work` device
"everything belongs to one organisation" is true by construction, that organisation has a tracker,
and so the answer for an unmatched repo is the store. The carve-out cannot be a host or a directory
— on an enterprise instance the user's repos and the employer's share a hostname — so it is
`own_accounts`, matched on the bare account name, which is the one thing that differs.

Scoping it to `work` is deliberate and is the reason this is not a change to the documented default.
A contractor device keeps "no rule matched means ask": it is the answer that cannot write a `plans/`
directory into somebody else's repository, and on a machine holding several parties' work there is
no single organisation for a fallback to be about. `where` prints which fallback it used
(`work device default`, `work device, your own account`) so a routed-without-a-rule answer is never
silent, and `doctor` lists a root reaching either of them as still awaiting a decision.

### Why a work device names no tier, and what its remote check asks instead (2026-09-12)

Stated by the user 2026-09-03: on an employer device nothing in `~/plans/` is sensitive, because
**the corporate context is the entire context** — the company's GitHub sits inside the corporate
boundary and the store belongs in a private repo there, exactly as personal work goes to a private
repo on a personal machine. Raised again 2026-09-12 as _"doctor reports some weird stuff related to
work vs contractor machine and sensitive vs non sensitive"_.

The correction is about the vocabulary, not about a flag. **"Sensitive" is a relative
classification**: it means "must not go where the other tier goes". On a contractor device the
relation is real — one client's work must not reach another's remote or a personal one. On a work
device there is nothing for it to be relative to, so the word stated an absolute property of the
material, and it surfaced in five places: `doctor`'s store line and its tier column against
**every** root including the user's own, the store README (keyed on the tier, so the single store
was handed the text about several clients and a remote it must never have), `install --explain`'s
`(no remote)` note — inferred from the tier rather than read, so false on a store that had one — and
the `shareable_roots` question the walkthrough kept asking while the skill said it had stopped
applying.

**A third tier value rather than hiding the old one or removing tiers entirely.** Keeping
`sensitive` internally and suppressing it at the print sites leaves the field saying something
false, and the next reader re-derives the claim from it. Making `tier` meaningless and having every
reader ask `split_by_sensitivity` first touches routing, `where`, `new --for`, `archive` and
`uninstall` for no gain, because each of those needs _a_ key whatever it is called. `single` keys
the README and the store lookup honestly; no human output prints it, and `--json` reports `null`
rather than a word a consumer would have to know is not a claim.

**The remote check asks which, not whether.** The old check fired on any remote at all, which on a
work device meant firing forever on the documented workflow — and a check trained away is worse than
no check, because the day a genuinely personal remote appears its message is the one that has been
ignored for months. `sanctioned_remotes` records destinations; a match is silent and marked
`(sanctioned)` where the store is printed, anything else is reported against the list. Four choices
inside that:

- **The guarded store only** — the sensitive tier, or the one store on a work device. The shareable
  tier is _meant_ to have a remote and is gated on content by `scan`, which is a different question;
  checking its destination too would change behaviour on a machine that works today. It also makes
  this key the hook the sensitive tier's durability plan already wanted for an external drive.
- **Host-qualified entries, and a bare account name refused in code.** `own_accounts` matches a bare
  name on **any** host deliberately — that is what covers github.com and an enterprise instance in
  one entry — and reusing that shape here is exactly the hole: a bare name cannot tell
  `<corp-host>/<you>` from `github.com/<you>`, and only one of those is inside the boundary. The
  refusal is code rather than documentation because the config would otherwise be well-formed and
  the check would pass.
- **Unset keeps the old behaviour.** A machine nobody has configured must keep the protection it
  has; what changes is that the message carries the `config set` line that answers it.
- **It matches a URL and says so.** Whether the destination repository is private needs a network
  call this script does not make, so the skill states that keeping it private is the user's step
  rather than letting a quiet `doctor` imply more than it checked.

**And the question underneath it: organisations versus your own namespace is ownership, not
visibility.** Asked 2026-09-12, whether the separation between repos in the corporation's
organisations and repos in the user's own account on the corporate instance is modelled anywhere. It
already is, twice over: an organisation's repos route to the store because organisations keep their
own trackers, and the user's own namespace is where the store's own remote belongs — pushing it into
an organisation's repository would show every plan on the machine to that organisation. Repository
visibility itself (private, internal, public) is modelled nowhere and deliberately stays that way:
it is unobservable offline, so it could only be a field nobody maintains, which is the bar "a field
is a contract every future plan pays for" already sets.

### Why an unmatched repo asks instead of defaulting

Decided with the user 2026-08-28: with no matching rule and no `default`, `plans.py where` exits 3
and the agent asks. Both silent answers are bad in a way the user cannot see — guessing `repo`
creates a directory inside someone else's repository (turning up in their `git status`, possibly in
a PR), and guessing `store` files the plan somewhere the user never named and will not think to
look. A one-question round trip on the first plan in a new repo is cheaper than either, and the
answer is written to config, so it is asked exactly once per repo.

### Why a store folder is linked, and only named after the clone path

A store folder is still **named** `<store>/<repo's path under the projects root>`, at whatever depth
the repo sits. The existing root directory names already encode host and organisation, so the name
reads like `~/projects` and two clients' `api` repos never collide. Depth matters — three of the
eight measured roots hold repos at depth 2 (Bitbucket's project/repo hierarchy, a grouping
directory), so any fixed `<root>/<repo>` rule is wrong for them. The path is computed from
`git rev-parse --show-toplevel`, never from the working directory, so working in a subdirectory
lands in the same place as working at the root.

**But since 2026-09-28 the name is only the default, and the answer is a recorded link.** Keying on
the clone path assumed one clone per repository. Measured that day: one work root held three clones
of one repository, each in a wrapper directory named for its purpose
(`<root>/<repo>-<purpose>/<repo>`), and another held a main checkout and a `_tests/` copy — five
folders for two repositories, each blind to its siblings' plans. The 2026-09-04 worktree fix could
not reach them, because a clone has its own `.git`. So each store keeps a `repos.toml` mapping a
repository's identity to its folder. Resolution reads the tables first and falls back to the clone
path only for a repository with no link, which is exactly the old behaviour, so an unlinked machine
routes as it always did. A repository's first store write records its link. The user set the
direction: the link is configuration, recorded and unambiguous, never inferred from a path.

The details, each chosen over a named alternative:

- **Identity is the `origin` remote normalised to `<host>/<owner>/<repo>`**, falling back to the one
  hosted remote when there is no `origin`, then `local:<first commit>`, then the clone's `file://`
  path. The first commit, not a `file://` path, names a repository with no remote, because every
  clone shares it and no move changes it — a path has neither property, and that is the exact
  failure being removed. With several remotes and no `origin`, the clone does not answer and the
  user is asked once (`link --remote`), since picking by spelling is a silent split.
- **Letter case is kept as spelled and ignored when comparing** hosted identities; `file://`
  compares exactly. Lowercasing everything was the first decision and was reversed the same day for
  readability, and because it could not be uniform anyway (a Linux path is case-sensitive). Exact
  comparison everywhere was rejected because GitHub serves any capitalisation, so a clone typed from
  memory would split the repository again. Measured: 68 remote URLs, 63 identities, no case-only
  collision.
- **The table lives in the store, not in the config**, because it describes the store and has to
  travel with it to a second machine, while the config is a statement about one machine's clones.
  **One table per store**, so a private repository's name never enters the store with a remote.
- **A repository linked in one store and cloned under a root of the other tier** gets opposite
  answers by direction. Linked private, cloned under a shareable root: the private folder, silently,
  since it is the stricter store. Linked shareable, cloned under a private root: store writes stop,
  because a plan written there could carry private context into a pushed store. An earlier lean,
  "the existing link wins with a warning", would have allowed the leaking direction.
- **A refusal stops store writes only**, carried on an ok route rather than as a needs-decision
  verdict. The first cut made it a verdict and that blocked `list` too, while a reader deciding what
  to do about a message needs to see the plans it is about.
- **Every stopping message has one shape** — what was found in the reader's terms, why it matters,
  each choice as a pasteable command, and "Nothing was written" with a pointer into `store-links.md`
  — required by the user because nobody will remember the mechanism months later. Tests hold every
  named command to the real parser and every cited section to the doc.
- **Moving an existing store onto links is one repeatable command, `links fix`**, not a one-off
  script. It is a dry run by default, automatic only where the store's own records agree, and never
  moves a folder by itself. That last rule is what keeps an older installed `plans.py`, which
  ignores the table, writing to the same places during the rollout.

A store-held plan carries `repo:` frontmatter holding that **identity**. Until 2026-09-28 it held
the raw origin URL, which records how one clone was made rather than which repository it is: an ssh
and an https clone of one repository wrote two different strings. `links fix` rewrites the old
values.

### Why the stores stay visible in `$HOME`, and what mode they are created with

Settled with the user 2026-09-03, when the corpus's on-disk locations were reviewed against XDG
orthodoxy: **`~/plans`, `~/plans-sensitive` and `~/research` stay exactly where they are**, for
parity with `~/projects`. The general rule that puts them there is `skill-authoring-taudelta`'s —
the axis is whether something is the user's material or the tool's bookkeeping, and the concrete
test is whether a human would ever `cd` here. A store is a git working tree that gets `git log` run
on it and, for the shareable tier, pushed; XDG's base directories are for what an application
manages on the user's behalf. Moving them would touch git remotes and config for an aesthetic gain.

Two store-specific consequences of that decision, both of which read as arbitrary without it:

- **The sensitive tier keeps its own variable rather than becoming a subdirectory of one root.** A
  single root makes it easy to sync or back up both tiers with one gesture — and the entire purpose
  of that tier is that it must never leave the machine, so the convenient gesture is the accident to
  design against. Two variables is the cheaper mistake. There is a second, quieter reason to leave
  it where it is: part of why the sensitive store has never been synced by accident is that it is
  **conspicuous**. If it ever does move somewhere it sits among ordinary application data, it stops
  being obvious, and the `0700` below matters more rather than less.
- **`$PLAN_CONVEYOR_CONFIG` is not an exception to "an XDG destination needs no new variable".** It
  names a **file**, and `$XDG_CONFIG_HOME` can only redirect a **directory** — `test_plan_store.py`
  depends on exactly that, pointing the whole config at one path under `tmp_path` rather than
  building an XDG tree. So it is not a second way to do one thing; it expresses something XDG
  cannot. The rule is therefore stated as no new variable for a location XDG **already addresses**,
  which puts this outside its scope rather than against it.

**Both tiers are created `0700`; `$RESEARCH_HOME` is not.** The mode follows the content rather than
a list of directories, which is why the answer differs per store without the rule differing. The
sensitive tier is obvious. The shareable tier gets it too because "shareable" means shareable with
the people you choose, not readable by any local uid, and it costs nothing. The research library
holds clones of public third-party repos, so `0700` there would protect nothing — and **a rule that
does visibly meaningless things is a rule that gets copied without thought.** Why nothing checks the
mode afterwards is `skill-authoring-taudelta`'s to explain; it is the same decision seen from the
corpus level.

### Why the store is two git repositories split by sensitivity

A single personal remote accumulating several employers' internal architecture, ticket references
and code excerpts is the specific outcome to design against, and it is what happens by default if a
remote is ever added casually to one undivided store. But refusing every remote also breaks a
promise the convention makes elsewhere: retirement deletes a plan file _because_ `archive` reads it
back out of git history, and for a store-held plan that history exists on exactly one disk.
"Deletion is safe, history survives" and "treat the store as unbacked-up" cannot both be true.

The split resolves it by root. The **shareable** tier — `_unscoped/` and the mirrors of the roots
named in `shareable_roots` — is its own repository and may have a remote. The **sensitive** tier is
every other root, its own repository, local-only, **with full history**. Pushing the sensitive tier
stays a per-root decision against that employer's actual policy.

Three reasons it is two repositories rather than one with the sensitive roots in `.gitignore`, two
of them silent failures rather than inconveniences:

- **Gitignore destroys the store's reason to be a git repository, for exactly the repos it exists to
  serve.** The retirement rule says what survives a store-held plan's migration "stays in the
  store's git history, which is why the store is a git repository at all". Gitignore those roots and
  there is no history for them: `archive` retrieves nothing, retirement stops being reversible, and
  the justification for deleting the file collapses. That is durability for the tier with another
  copy and none for the tier that has no other copy — exactly backwards.
- **The dirty-store check goes silently blind.** Verified 2026-08-29: a write to a gitignored path
  does not appear in `git status --porcelain` at all. Writing a client plan would never mark the
  store dirty, so the "add a new file rather than edit one another session may hold" fallback would
  never fire for sensitive plans, and two sessions could edit one client plan with no signal. A
  check that reports clean about a tier it cannot see is worse than no check, because the answer is
  trusted.
- **Path-based exclusion protects the wrong thing.** The risk is not "a file inside a client
  directory", it is "a client's name inside any file" — and an unscoped idea or a plan for a
  personal repo can easily name client work, because that is work the user thinks about. `scan` is
  the content-shaped answer and already derives the right terms from the machine itself, so the tier
  split is structure and `scan` inside the shareable store is the actual push gate.

[PITFALL: **the push gate is `--mode history`, not `--mode tree`** — and this section, the skill
body and the store README all said `tree` when the split was first written, 2026-08-29. A push ships
history; the working tree is a proxy that stops being accurate the moment a plan naming a client is
reworded and committed again, leaving a clean tree behind a dirty history that the push then
publishes. Caught the same day by wiring this store's first real remote and noticing the two modes
answer different questions. The first push is the one time history mode is cheap to act on: nothing
is published yet, so a hit is an edit rather than the purge decision it becomes afterwards.
Thereafter `--mode staged` per commit is what keeps history clean, and `--mode history` reverts to
being the audit it already was for repo-held plans.]

**Before a commit, though, `--mode tree` is not the weaker check, and a plan proposing to count it
as a miss was closed on that ground (2026-09-28).** `tree` reads every tracked and
untracked-not-ignored file as it stands on disk, which contains what is staged unless a file was
edited again after `git add`, so as a commit gate it is the broader one. It is also the common one:
over 60 days of this machine's transcripts, 243 commits in 64 sessions followed a tree scan and no
staged one, against 1,236 after a staged scan. Neither an audit row nor a nudge in `scan` was added,
since both would flag a safe habit. The miss in the incident that prompted it was the push without a
history scan, which is the pitfall above; the number that is a real gap is the 1,201 commits in the
same data that followed no scan at all.

[PITFALL: **after a `git filter-branch`, `--mode history` reports the same hit count as before, and
it is not because the rewrite failed.** The scan reads `git log --all -p`; filter-branch saves the
pre-rewrite refs under `refs/original/`, and `--all` walks those too. Measured 2026-08-29 on this
store's first push: 6 hits before the rewrite and 6 after, while the branch itself was already clean
— `git log <branch> -p` is the question that separates them. Dropping `refs/original/`, expiring the
reflog and pruning took it to 0. The push was never actually at risk, since a push sends only
objects reachable from the pushed ref, but a gate that appears not to work is how someone concludes
the term cannot be removed and pushes anyway.]

The rejected alternative to two directories was one tree with the sensitive root as a nested
repository named in the outer `.gitignore`. It keeps one browsable directory but reintroduces the
status blindness above for any command targeting the outer repo, and nested repositories are a
standing source of confusion.

Either tier is never symlinked into a work repo, for the same reason `research-library` forbids it:
that would put the content back inside the tree that repo-scoped agent reads walk.

### Why the tier boundary is its own key defaulting to `public_roots`

`public_roots` already partitions roots into "names may be disclosed" versus confidential, which is
almost exactly this axis — so reuse was the tempting answer, and it is what `shareable_roots` does
by default when unset. What stopped outright reuse is that they are not the same question: a root
could have a public name and sensitive content, or the reverse, and overloading one key for two
purposes is cheap now and expensive at the moment they first disagree. A key that defaults to the
other costs one accessor, keeps the config exactly as short as reuse would have, and leaves the
disagreement expressible.

Evidence weighed 2026-08-29, before the key existed: for a repo cloned directly into
`projects_root`, one `public_roots` entry already has to do two jobs — keeping the repo's name out
of the derived private-term list, and deciding the tier. Having those disagree would mean a repo
whose name may be published but whose plans may not, which is possible but was the case in no layout
examined.

### Why binary tiers rather than a destination per root

A remote for one root, aimed at that employer's actual sanctioned destination and policy, still
needs a real per-employer answer that does not exist. A binary shareable/local-only split is
buildable today and generalises later, since the tier lookup is the same hook a per-root destination
would use.

Two things deliberately left out. An **encrypted remote** for the sensitive tier
(`git-remote-gcrypt`, restic to any host) would give it durability with no vendor holding anything
readable, but it does not answer a contract forbidding third-party storage at all, and it adds a key
whose loss is worse than no backup because it looks like one. A **non-vendor destination** —
external drive, NAS, second machine — closes the durability gap with no disclosure question, and is
the one to build the moment the sensitive tier has content: leaving it unbacked then would reproduce
exactly the failure gitignore was rejected for, which is durability everywhere except where it
matters.

### Why the mechanics are a script rather than instructions

Everything routing touches is deterministic — a path computation, a frontmatter rewrite, an anchored
grep, two gates that are a grep returning empty. Written as prose for an agent to carry out, each
costs file reads and gets the anchoring subtly wrong; written as `scripts/plans.py`, each is one
command whose output is the answer. The gates in particular are worth having in code:
`set-status …
planned` refusing while a `[NEEDS CLARIFICATION:` remains is the convention enforcing
itself, rather than depending on the agent remembering to run the grep it was told about.

`beads` reached the same shape independently and is the closest precedent found:
`bd init
--contributor` routes planning issues to a store outside the repo (`~/.beads-planning`)
specifically so experimental work never appears in a PR to a repo you don't own, and `BEADS_DIR`
overrides repo discovery entirely. Its own guidance — issues belong in the project's git history
when the project is yours — is the argument for keeping this a parallel path rather than a
replacement.

### Why committing one plan is a command rather than a git incantation

The store is **one working tree with one index**, shared by every session on the machine, and the
convention's own commit-immediately rule puts several of them inside that window at once. Staging by
explicit path — which the skill said for months — closes one direction only: it stops _your_ commit
carrying someone else's staged work, and does nothing about someone else's commit carrying yours.

Both directions were measured in one sitting, 2026-08-29, in `~/plans`: a `git add -- README.md` was
swept into another session's `efba4db`, and a `git add` of a plan filed for another repo into their
`0c069fb`. Each time the follow-up `git commit` reported
`nothing added to commit but untracked
files present`, which reads exactly like the `add` failed —
when in fact it had succeeded and someone else's commit had already taken it. Nothing is lost and no
content is wrong; the message describes a different change than the diff it carries, and
`git log -- <path>` is the only way to find where the file actually went.

[PITFALL: **`git commit -- <path>` is not the fix on its own — it refuses an untracked file**, which
is what every newly written plan is. Tried 2026-08-29: `git commit -m … -- plans/<new file>.md` →
`error: pathspec … did not match any file(s) known to git`. It commits named paths from the working
tree, but only paths git already tracks, so the trailing pathspec closes the race for an _edit_ and
not for the create the commit-immediately rule is mostly about. That is why `commit` stages the one
path first and cannot be a pure pathspec commit.]

So the cheap fix — one more clause in a printed command — was rejected for the mechanism that closes
both directions: `commit` builds a tree from `HEAD` plus that one file through a private index
(`GIT_INDEX_FILE`), so a parallel session's staged work can neither ride along nor be disturbed. It
still adds the path to the shared index first, deliberately: without it, HEAD would carry a file the
index does not, and `git status` would show a staged deletion to every other session in that tree.

What made it worth a command rather than a longer sentence is how often it was being done by hand —
**142 calls across 23 sessions**, measured 2026-09-01 across the transcript store, the densest
single-shape repetition on this machine.

[DECISION: **no lock and no retry.** The failure is benign — a correct diff under a wrong message —
and a locking scheme around a directory several independent agent sessions write to is far more
machinery than the problem justifies.]

[DECISION: **the instruction stays scoped to the store, on a measurement rather than on principle.**
In principle the hazard is general — parallel sessions on this machine share every working tree, not
only the store's — so the obvious move is to make `commit` the advice everywhere. Measured
2026-09-02 across the whole transcript store, 23,045 Bash calls: of **1,783 commit calls, 1,514
targeted an ordinary repo tree and 269 the store**, and the symptom appears **once, in the store**.
Zero in fifteen hundred repo commits. The asymmetry is the store's alone because it is the one
repository every session writes to, while two sessions rarely commit to the same repo within
seconds. `~/.agents/AGENTS.md`'s "stage by path, never `git add -A`" already carries the general
form of the concern for every repo, which is the right level for a hazard that is real in principle
and unobserved in practice.

**What that measurement cannot see, stated so nobody reads it as stronger than it is:** it counts
the _loud_ failure, where the sweep took everything staged and the follow-up `git commit` had
nothing left to commit. A sweep that took only part of it produces a successful commit carrying an
extra file and says nothing at all. So the finding is "the loud case is store-only", not "the silent
case does not happen" — and the silent case is exactly the one `git log -- <path>` was needed to
find the first time.]

### Why filing carries no provenance and no `kind:` field

The external-contributions design (2026-08-29) began from lived pain — _"I need to stop sessions and
always worry about who committed what when and who is about to commit cross-repo"_ — and the obvious
first move was frontmatter: an `origin:` marking a plan as raised elsewhere and needing triage, and
a `kind:` separating a bug from a feature request. Both were refused, and `origin:` was settled one
way and reversed a few hours later on the same evidence.

**`origin:` was designed for a multi-contributor future rather than the single-user present.** On
this machine one person files every plan, there is no external tracker and no mirroring, so every
plan is validated by construction; the field would be written by convention and read by nothing —
the "half-tagged is worse than untagged" failure this convention already warns about, imported
straight into frontmatter. It is deferred rather than rejected: when mirroring or a tracker arrives,
the real question comes back with an actual inbound shape in hand.

**`kind:` fails a simpler test — it changes nothing anyone does.** A bug and a feature request have
the same lifecycle, the same gates and the same retirement. The distinction stays evident from the
title and `## Context`, where it costs nothing to maintain.

The general lesson from the same-day reversal, and the reason it is worth recording rather than
quietly correcting: **a field is a contract every future plan pays for, so the bar is a reader that
exists now, not a reader that might.**

What makes the refusal free is that **route plus location already says everything the marker would
have.** A plan in `<store>/<repo>/` where that repo is routed `repo` is in transit by definition —
that repo's own route says its plans belong in its tree. The identical file under a store-routed
repo is at its permanent home. Two facts that already exist, cannot drift, and need no migration.

### Why the cross-repo guard is anchored to the session's start, not to cwd

The guard was built against cwd and challenged by the user the same day, correctly. Whether cwd
survives between an agent's Bash calls is unreliable **in both directions** — a reset and a
persisted `cd` were both observed inside the one session that built it — and that produces two
failures, not one:

- **Blind.** With no `--path`, the target repo and "this session's repo" are both derived from cwd.
  They drift together, compare equal, and the guard cannot fire — the plan lands in whatever repo
  cwd wandered into. This is the case that matters most, and it is the one a cwd-versus-cwd
  comparison can never catch: both sides move together, so the comparison has only one independent
  side.
- **Misfires.** With an explicit `--path` naming the session's real repo while cwd has drifted, a
  correct action is refused, and the suggested `--for` would file to the store rather than the repo.

**The first answer to "can a session be tied to the repo it started in" was that no such signal
exists, and it was wrong** — reached by checking only for `CLAUDE_PROJECT_DIR`.
`CLAUDE_CODE_SESSION_ID` is exported, and Claude Code writes each session's transcript to
`<config>/projects/<encoded project path>/<session id>.jsonl`, so the directory holding this
session's file names the repo the session belongs to, fixed when the session began and unaffected by
any later `cd`. The encoding is lossy, so candidates are encoded and compared rather than the
directory name being decoded, with cwd's repo tried first so the projects-root walk happens only in
the drifted case.

The tiering that followed came from the user asking whether a non-Claude harness had a fallback. It
did — cwd — but that is precisely the tier that cannot detect drift, so "works" and "works as well"
were not the same claim. `$PLAN_CONVEYOR_SESSION_REPO` (`$PLAN_DOCS_SESSION_REPO` before the rename,
still read) closes it for any harness. Two details are deliberate: an explicit value beats an
inferred one, so the variable wins over the transcript; and a variable pointing outside a git
repository **raises** rather than falling back, because silently degrading a guard somebody just
tried to strengthen is the worst of the three outcomes. `doctor` reports the tier in use and lists
the cwd fallback as a problem, on the same argument as the store's git-identity check — a condition
that silently disables a safety property has to be visible from the command whose job is saying what
is broken.

### Why a dirty store means "add a file", not "wait" or "lock"

The rule trades a tidy tree for a safe one. **Two sessions writing distinct new files to one git
repository do not contend in any way that matters** — the cost is duplication, and duplication is
recoverable later by a pass with both halves in front of it. Editing a file another session is
holding is the loss that is not recoverable. So the fallback is deliberately the wasteful-looking
option, and absorption buys the tidiness back.

That is also why the check is against **the store's** tree rather than the target repo's: a filing
session never writes to the target at all, which is the point of the design, so the store is where
contention can actually happen — and it makes the check one cheap call regardless of how many repos
a harvest files for.

### Why the projects tree has invariants, and why only one of them hard-fails (2026-08-29)

Migrated from `plans/2026-08-29-collection-dir-invariants.md` on retirement. The invariants
themselves are in `SKILL.md` under "What the projects tree has to look like"; what has no other home
is why each was drawn where it was, and the two rounds of over-reporting that came before the
version anyone would keep reading.

**Collection-ness is derived, never configured and never asked.** A directory is a collection if and
only if it is not a repo and has at least one repo beneath it. That falls out of the walk that
already exists, so there is nothing to declare, nothing to keep in sync, and no registry to go stale
— the same reason discovery itself stays implicit.

**One invariant was refined against the machine rather than accepted as stated.** The rule offered
was "any directory inside a collection MUST be a repo", which outlaws the interior level of a
`<root>/<project>/<repo>` hierarchy — a shape this machine actually uses. It became repo **or**
collection: leaf or interior node. A directory that is neither, with no `.git` and no repo anywhere
beneath it, is the genuinely reportable case.

**Only `projects_root` being a git repository hard-fails, and it fails everywhere rather than in
`doctor` alone.** Verified 2026-08-29: with a `.git` at the root, `repo_paths` returns `["."]` — the
whole tree collapses to one repo named `.`, every real repo becomes invisible to every command, and
`private_terms` derives almost nothing, so **the confidentiality gate silently empties while still
reporting success.** A gate reporting "0 hits" because it can no longer see anything is the worst
failure available in this tool, and every answer downstream of the walk is wrong, so continuing is
worse than stopping.

Three quieter failures were found by testing rather than by reading, and each is reported rather
than fatal:

- **A bare repository is neither a repo nor a collection, and was being mistaken for the latter.**
  It has no `.git` child, so the walker descends into `objects/`, `refs/` and `hooks/` looking for
  repos. Nothing bogus enrolls — but the directory name still reaches the private-term list through
  the `iterdir` pass, split into two terms, and the walk is wasted.
- **The depth limit failed silently.** A repo below `MAX_REPO_DEPTH` was never found by anything —
  not `list`, not `doctor`, and critically not `scan`, whose whole job is to know every name under
  the root. Given that collections nest, such a repo is invisible rather than excluded.
- **An unreadable directory crashed the command.** `iterdir()` raised uncaught, so one permissions
  problem anywhere under the root took down whichever command was running. It is caught per
  directory now: the subtree is skipped with a note and everything readable still answers.

[DECISION: **symlinked directories are never followed** — tested 2026-08-29, and the risk is worse
than duplication. Git resolves symlinks, so `rev-parse --show-toplevel` from inside a linked
directory returns the real path: **routing is always correct while discovery is not, and the two
disagree.** A link to a repo _inside_ the root enrolls it a second time under the link's path — one
plan file listed as two plans in two locations, and the link name entering the term list as though
it were a distinct repo. A link to a repo _outside_ the root is worse: discovery accepts it and its
name reaches the term list, while `where` inside it refuses, because its store path cannot be
mirrored. Discovered but unusable. Skipping makes discovery and routing agree, and costs nothing
that ever worked — deliberately symlinking an external repo into the tree never enrolled it usably,
per that second case. `doctor` reports the skip, so someone who intended enrolment learns why it is
not happening.]

[PITFALL: **the first version reported 24 problems on a healthy machine, which is a failed gate by
this codebase's own standard — and only running it against the real tree showed it.** Two categories
were over-reporting. `too deep` fired for every directory sitting at the depth limit, ordinary
source and docs folders included, burying the real findings; it now peeks one level for a `.git` and
reports only when a repo is genuinely being excluded, which took that category from 8 entries to
zero. `no repos` fired for every playground and scratch directory — correct by the letter of the
invariant and useless in practice, since acting on none of them is the right answer — so it moved
behind `--strict`, with a count in the enrolled block so it stays discoverable. **A permanent entry
inside `problems (N)` is how a problems list stops being read.** 24 down to 8, then to 0 once the
roots were categorised.]

[PITFALL: **a `default` route turns every later collection into a silent decision.** With
`default = "store"` set, a newly cloned root never triggers a question: `where` returns `ok` and the
plans go to the store. For a client root that is exactly right. For a **personal** root it is
quietly wrong in a way nothing surfaces — a store-routed repo's mirror _is_ its permanent home, so
`absorb` correctly does nothing, and the plans accumulate in the store forever without ever reaching
the repo they belong to. The safe default is right for the common case and wrong for the rare one,
which is precisely why it goes unnoticed.]

So **every root is categorised explicitly and `doctor` flags any that is not** (settled with the
user 2026-08-29). Each employer and client root got a `[roots]` entry that changes no behaviour —
they already reached the same answer through `default` — but converts the config into a record of
what has been decided. `default` returns to being a safety net, so a root reaching it now means
exactly "this appeared since you last decided anything": no seen-markers, no registry, no second
source of truth, the signal being the absence of a config entry.

### Why a linked worktree is skipped rather than folded, and why detecting one is free

The walk enrolls a directory as a repo on `(path / ".git").exists()`, and a linked worktree's `.git`
is a plain **file**, so it passed. Measured 2026-09-04 against a throwaway root holding one repo
plus both sibling layouts: `repos` listed **three repos where there was one**, `where` returned `ok`
from all three with **three different store mirrors**, and the derived private-term list came back
`abc-hotfix, abc.worktrees, feat, root` — a **branch name** in the confidentiality gate, and branch
names are ordinary words.

**The question was skip or fold**, and skipping won on cost rather than on behaviour: folding a
worktree onto its main checkout is the nicer behaviour, since routing from inside it would still
work, but it depends on the identity question and is strictly more code, while skipping is already
correct for `repos`, `doctor` and the term list. The worktree is then unreachable as a plan
destination, which is exactly what `doctor`'s note says — "a linked worktree of `<checkout>`; plan
in that checkout instead". Skipping silently was rejected on the symlink precedent: a directory that
vanishes from a listing with no explanation reads as a bug.

**The objection this retired was that detection costs a `git` call per candidate.** It does not. In
a linked worktree `.git` is a file whose whole content is `gitdir: <main>/.git/worktrees/<name>`,
and the walker already stats that exact path — so reading it when it is not a directory is one small
read and no subprocess, and the line hands back the main checkout directly. `--git-common-dir`
agrees and remains the right call anywhere a subprocess is already being spent.

[PITFALL: **a submodule is also `.git`-as-a-file, so "file means worktree" is wrong.** The
discriminator is inside the line — `…/.git/worktrees/<name>` for a worktree, `…/.git/modules/<path>`
for a submodule, which is also relative where a worktree's is absolute. A skip rule without that
check would drop every submodule from the walk.]

The store mirror keying off the **repository** while `mode = "repo"` keeps writing into the
worktree's own `plans/` needed no second code path: `rel` is derived from the identity while
`repo_root` stays the checkout, and `repo_dir` was always `repo_root / "plans"`, so the asymmetry
falls out of one line. That asymmetry is deliberate rather than incidental — a committed plan
travels with the branch it was written on, which is already the right answer, while a store mirror
per worktree would split one repo's queue.

### Why the confidentiality gate derives its terms instead of listing them

The rule is easy to state — a published repo must not name a client — and useless without a check,
because the agent writing the plan is the one that does not know it is doing something wrong.
Measured 2026-08-28: this skill's own plan file, written by an agent, tabulated six employer/client
root directory names and one client's internal `<project>/<repo>` path, and was committed and pushed
to a repo whose README advertises it as public.

A checked-in list of forbidden names cannot be the answer: the only places to put it are the public
repo being protected — where the list is itself the disclosure — or a file somewhere that nobody
updates when a new client arrives. Deriving the terms from the machine's directory layout solves
both. Every root, project and repo name under `projects_root` that is not under a `public_roots`
entry is a name that identifies work that is not the author's to disclose, a fresh clone is covered
the moment it lands, and there is nothing to maintain.

Two details are what make it usable rather than ignored:

- **The walk stops at the first `.git`.** The first implementation collected three levels of
  directory names blindly and swept up `src`, `tests`, `dist`, `.venv` from inside work repos —
  producing 81 hits on a clean tree, all noise. A repo's internal structure identifies nobody.
- **Generic repo names get an ignore list, not a wider `public_roots`.** A work repo called `tools`
  or `settings` matches ordinary English. Ignoring that one name costs almost nothing; adding its
  root to `public_roots` would silence every other name in that organisation at the same time.
- **Root names are split into their organisation; repo names are not.** An organisation appears in
  more forms than its directory name. Confirmed 2026-08-28 by running the finished scanner against a
  sibling repo whose committed plan file lists four work email addresses: it reported that repo
  **clean**, because its term list held `<org>.com-bitbucket-<team>` and the document said
  `@<org>.com`. Splitting a root on `.`/`-`/`_` and dropping the hosting words (`github`, `com`,
  `bitbucket`, …) closes that. Repo names are deliberately left whole — splitting a repo called
  `<team>-telemetry` would gate on `telemetry`, an ordinary word, and noise is how a gate stops
  being run.
- **"Root" means collection, not "top-level directory".** The distinction only shows up in a layout
  this machine does not use. A repo cloned straight into `projects_root` is a top-level entry _and_
  a repo, so the split branch caught it: measured 2026-08-29 against a scratch root,
  `~/projects/loose-repo` contributed `loose`, `loose-repo` and **`repo`** — the gate would then
  flag the word "repo" in every document it scanned, which is the noise-then-ignored failure the
  don't-split-repo-names rule exists to prevent. The derivation now asks the same question the walk
  does (is this itself a repository?) and skips the split for one.

Caught by the gate itself, minutes later: the first draft of this very paragraph used a real client
repo name as the example, and `scan --mode staged` refused the commit. Commit messages are covered
too, but only after the fact — `git log -p` carries them, so `--mode history` sees them while
`--mode staged` cannot.

An organisation with no clone on this machine has no directory to derive from and is invisible to
the derivation entirely — that is what `[private] extra` is for, and it has to be filled in by hand
once, per employer.

`--mode history` exists because the working tree is the wrong place to look once something has been
pushed: a redaction commit fixes the file and changes nothing about what is published. The scanner
reports; whether to rewrite published history is a force-push and a support request, and that is the
user's decision, not an edit an agent should make quietly.

Two things about that rewrite, both measured 2026-08-28/29 while purging this repo's own history,
because a scan that comes back clean too early is worse than one that never ran. **A range rewrite
does not remove the text from `git log -p`.** The commits above the range keep the private strings
as `-` lines, because their parents still contain them — 33 history hits remained after a clean
range rewrite, every one traceable to the pushed commit or to a removal line deleting it. Only
rewriting the commit that _introduced_ the text clears both, which in practice means the full
history. And **`--prune-empty` does not always drop the redaction commit**: a formatter reflow had
left it a two-line diff, so it survived with a message describing a redaction its diff no longer
contained.

### Why repo-less plans live in the store, under one reserved directory

An idea that has not earned a repo is exactly the thing this convention used to lose: `plans/`
belongs to a repo, so an exploration with no repo had nowhere to go but a chat scratchpad. It goes
in the store, in `_unscoped/`. Underscore-prefixed because every other directory in the store is a
mirrored project root, and a reserved name that cannot collide with one is worth more than a
prettier one. `--unscoped` deliberately needs no git repo at all — the idea may well be had
somewhere that isn't a checkout.

Always in the **shareable** tier, never routed by content. A repo-less idea is the thing most likely
to become public work, so it belongs where a remote can back it up; that one might still name client
work is a content question, and `scan` is what answers content questions.

`graduate` is the other half, and the reason the unscoped area does not become a graveyard: when the
repo finally exists, one command routes the file through that repo's own rule and stamps its
provenance. Without it, the plan stays in the repo-less pile while the work moves into a repo, and
nobody finds it again.

### Why a plan's evidence has two homes, and the split is size (2026-09-12)

Asked for by the user on a corporate machine: a way to say _"here are a bunch of outputs, copy them
somewhere stable so we don't depend on the original ones that might be in downloads or other
ephemeral locations"_, with the observation that committing should depend on size and use — another
agent's investigation is worth committing, a large log or data dump is not.

The convention already had the failure in miniature and had not noticed: `new --for`'s
`source_session` field points at a harness transcript that survives about 30 days, so the one
evidence pointer the design shipped with was itself ephemeral. A plan citing `~/Downloads` is worse
only in that nothing states the expiry.

**The committed half is a directory beside the plan, named for its stem.** Plan discovery globs
`*.md` non-recursively, so such a directory is invisible to `list`, `absorb` and family scope for
free — which is what made "next to the plan" affordable at all. Five other behaviours did assume one
plan is one file, and each was fixed rather than worked around: `archive` counted any `.md` under a
plans directory as a plan, so a deleted attachment would have been offered back as a plan that never
existed; `absorb`, `move` and `graduate` moved only the markdown, leaving the evidence behind with
nothing saying where it went; `commit` had to take the pair as one change.

**The local half is in the store, not beside the plan and not under an XDG data directory.** Inside
the store it is outside every working tree, so `git clean -X`, a removed worktree or a branch switch
cannot take it; it is keyed on the repo path and the plan stem, neither of which changes when the
plan moves between the repo and the store, so absorption moves markdown and never bytes; and the
tier lookup already answers which store, so a sensitive root's evidence cannot land in the half that
may have a remote. The exclusion lives in the store's `.git/info/exclude` rather than a committed
`.gitignore`, because it describes a machine-local directory and a committed rule would name a path
no clone of that store will ever have.

**Size picks the default, and the number is configurable rather than derived.** Deriving it from
whether the store has a sanctioned remote is more accurate — committing is only more durable than
local when something receives the push — and it makes the threshold move when an unrelated key
changes, which is the sort of coupling nobody remembers. One number,
`[attachments]
commit_limit_kb`, raised on a machine whose store pushes somewhere you trust. What
the script cannot see is _use_, so `--commit` and `--local` exist for exactly that, and the skill
states the rule in one line: evidence someone will read goes committed, bulk output and anything
that must stay byte-exact goes local.

**Durability of the local half is stated, not solved.** The alternatives were copying to a second
destination — which invents the destination the sensitive tier's own durability plan has
deliberately not chosen, and every copy made for durability is one to find and destroy if an
engagement ends — or refusing local attachments until a durable destination exists, which blocks the
feature on the machine that asked for it. So `attach` says the copy is the only one, the row says
`local only`, and `refs` names them at retirement, where deletion is a decision for the user rather
than a step in the procedure.

Prior art, at knowledge depth rather than from a clone: Obsidian's "subfolder under current folder"
setting and Hugo's page bundles are the same sibling-directory shape; `git-annex`, `git-lfs` and DVC
each solve the large-file half properly and each add an install this skill's stdlib-only constraint
forbids — and LFS would still push the bytes it exists to keep out of the history.

### Why repo descriptions are metadata, not a search

Deciding which repo a piece of content belongs to by grepping candidate repos is the expensive,
unreliable way: it costs a lot of reads and answers "where is this word mentioned", which is not the
question. One line per repo — its README's first real line, overridable by an `[about]` entry — is
enough to rank candidates, and cheap enough to compute for every repo on the machine at once.

The output is deliberately not a decision. It is the input to an `AskUserQuestion` with two or three
concrete options, so the user confirms an informed guess instead of answering an open question. The
listing itself names work repos, which makes it exactly the kind of content the confidentiality rule
above is about — for choosing a destination, never for pasting into a repo.

### Why `uninstall` will not delete the store

`install` and `uninstall` are asymmetric on purpose. The config is derived, cheap, and rewritable,
so `uninstall` removes it. The store holds the only copy of every plan for every repo that could not
keep its own — and for the sensitive tier that is still literally true, since it has no remote by
design — so deleting it is not the inverse of creating it. It takes `--purge-store`, and a store
that still holds plan files takes `--force` on top of that. The held-file count is taken across
**both** tiers before either is touched: purging one and refusing at the other would be a half-done
irreversible action, which is worse than refusing the whole thing. An uninstall that silently
emptied the store would be the single most destructive thing this skill could do.

### Why stores sync with plain git, inside the commands (2026-11-25)

The user began working on several machines, each running whichever vendor's agent CLI was at hand,
and ruled out vendor lock-in. So "several machines" means **machines the user controls**, and
vendor-hosted sandboxes (Claude Code on the web, Codex cloud, Copilot's coding agent, Cursor
background agents, Jules) are out of scope: reaching the store from one means a setup in that
vendor's own environment format. A sandbox still sees the plans inside the repo it cloned, and
nothing is built for it.

**The gap was a pushing side with no pulling side.** `push` scanned `@{upstream}..<tip>` and never
fetched, so a second machine's push was refused as non-fast-forward and nothing resolved it; the
next session reached for a bare `git pull`. `absorb` read the local store only, and since it is
silent when nothing waits, "nothing waiting" and "never fetched" printed the same nothing. Measured
the same day, 221 of 229 plans lived in a repo's own `plans/` and already travelled with it; the
store held 25 files, and those were the ones at risk.

- **Automated, because conflicts come from one file changing on two machines between syncs**, not
  from how many commits pile up — and this store has exactly those files. In its last 200 commits
  three store-held design plans for one repo were edited 16, 15 and 9 times, several `_unscoped/`
  plans 6–7 times each. Syncing on every write narrows the window; nothing closes it.
- **Inside the commands, never a timer or a git hook.** A background merge could land while a
  session is midway through committing into the shared index, and an agent should see what ran.
- **Default `off`, per machine, and `install --explain` asks.** In the user's words: "the default
  should be no remote, but the skill should ask the user their preference. the goal is to allow new
  users to set this up without requiring them to set up the remote." One key with three modes, read
  on every command, because a remote's presence was the wrong signal: it says a remote exists, not
  that this machine should talk to it.
- **The skill adds a remote only on a URL the user confirmed, and never creates the repository on a
  host.** That reversed an earlier "never adds a remote" for this one case. Leaving creation to the
  user keeps the skill host-neutral: no host API, no token, any git remote works.
- **Joining never loses a plan**, in the user's words "bring in the remote repo and add the extra
  local contents to that". Adoption merges with `--allow-unrelated-histories` so every local commit
  survives un-reauthored, which makes the first push publish the machine's whole local history;
  `push`'s range scan covers it, and the dry run counts the commits going out. A store holding only
  generated files is adopted the same way rather than replaced: same result, no special case that
  deletes anything.

**What can conflict outside one plan was read from the store's tracked files before any code was
written**, and each answer is in `SKILL.md`'s "Several machines". The two that are easy to miss:
`repos.toml` merges _cleanly_ when two machines spell one owner in different letter case, which git
sees as two keys and `identity_key` as one, so it is resolved by identity in code and never by line;
and the `updated:` line makes any two edits to one plan conflict on line 3, which is why that line
is settled to the later date before `git merge-file` runs on the rest. The config file, the state
ledgers and `.git/info/exclude` are machine-local and cannot conflict.

**Verified on a second machine, 2026-11-25 22:15**: the Windows machine's store, holding one
Windows-only plan, joined the shared remote by adoption (store merge `9dd4292`, unrelated histories)
and has synced since. Two days later `join` was found to raise a KeyError on a `personal` device, a
kind added after `join` was written. Why the Windows join did not hit it is not established. Fixed
with a test in `3106b68`.

### Why a machine is classified by activity and ownership (2026-11-25)

Setting up a second machine exposed four problems at once. **Nothing was asked**: an earlier session
had run `install` on the defaults, so the machine looked set up while the user had decided nothing.
**The classification was too coarse**: the only question was which roots were public or shareable,
and nothing asked what a root _is_. **Nothing recorded that onboarding finished**, so every later
command read the skeleton as a decision. **The shared store carried one machine's layout**: folders
were named after the projects root of whichever machine filed first, so two machines were in effect
forced to share directory names. The user's words: "we can't be forced to have the same directory
names in both places", and the user should "be asked what is personal, sensitive, work, etc on each
machine setup rather than assume".

**The user's classification is two independent axes plus one universal rule.** Activity is per
machine, one or several: `public` (redact only secrets), `private` (names may appear in other plans,
contents may not leave the repo), `contractor` (each client's root insulated from every other, its
own repos not insulated from each other) and `corporate` (one organisation owns everything, so it
must stand alone). Ownership is per root and is read from the remote: `own` (an account you own,
whose repos may keep plans in-repo by explicit per-repo choice) or `shared` (an organisation you
contribute to, whose plans go to the store). Secrets are never published from any activity, so
detecting them belongs to no activity: it runs on every scan, with no ignore list.

The flow rules reduce to compartments, which is the unit every check reasons about:

| from             | names may reach              | contents may reach           |
| ---------------- | ---------------------------- | ---------------------------- |
| **public**       | anywhere                     | anywhere                     |
| **private**      | any `own` or `public` plan   | only the repo it belongs to  |
| **contractor R** | only repos and plans under R | only repos and plans under R |
| **corporate**    | anywhere on the machine      | anywhere on the machine      |

Decisions the user made while this was being built, each of which an implementation could plausibly
have guessed the other way:

- **The two combinations the classification does not name.** `own` + `contractor`, an account made
  for one client, behaves as `contractor` for that root. `shared` + `private`, someone else's
  private repo you collaborate on personally, behaves as `private`, with its plans in the store.
- **Private repo names do not flow into a client's compartment**, although `private` allows names
  "in other plans": a client repo is read by the client.
- **Each client keeps its own term list** (`[private_terms]`) rather than one machine-wide list, so
  a check inside one root can allow that client's ticket prefix between its own repos while refusing
  it everywhere else.
- **An `own` root is not asked its activity.** The user's question while onboarding was "i have a
  root with mixed public and private stuff, but do we have to separate by root?" No: one account
  holds both, so the root implies `private`, the cautious one. It is still asked where `contractor`
  is an activity, because an account made for one client is then possible. Per-repo visibility
  inside such a root was designed and not built. It is open in
  `plans/2026-11-27-private-content-flow-detection.md`.
- **No `contractor` and no `corporate` derives a third device, `personal`**: one store that may have
  a remote and no `sanctioned_remotes` question. The user asked what `~/plans-sensitive` was for on
  a machine with no client work, and the answer was nothing, so it was deleted.
- **On an onboarded machine, an empty term list is an answer, not a gap**, so `scan` passes and
  `sync` publishes. Before this, the onboarded personal machine could not publish at all.
- **Per-repo `plans = repo | store` is asked lazily**, the first time an `own` repo gets a plan,
  never at setup. Asking for every clone up front is one question per repo, which the 2026-09-07
  report against the flat layout had already rejected. A committed `plans/`, or plans already in the
  store, counts as the earlier choice in either direction, so only repos with no plans anywhere are
  asked.
- **A flat layout's repos are classified at setup anyway, one by one** (`66532e6`, 2026-11-27).
  Classification decides where a repo's plans and words may go, not only its route, so a client repo
  cloned straight into `~/projects` would otherwise have no compartment at all. One answer for the
  whole flat tree was rejected because it cannot tell your repo from a client's beside it. `doctor`
  counts the open questions rather than listing them, which keeps the 2026-09-07 rule against a
  per-clone roster.
- **The per-client term question is shown in the same pass as the root's classification.** Asked
  only after `contractor` was recorded, it reopened onboarding the moment one pass finished, which
  the test that walks the walkthrough caught 2026-11-26. "strong onboarding and very few questions
  afterwards" was the user's stated priority, and that is what this protects.
- **research-library needs no restriction.** It holds public information by definition.
- **The transcript readers count everything and quote only what may reach the destination.** A rate
  carries no content, so session-bash-audit and skill-fitness read every transcript for their
  numbers. An example line is a quote and goes through the filter. The filter is duplicated in each
  skill rather than shared, because skills install individually, and
  `tests/unit/test_compartments.py` runs one flow table against all three copies so they cannot
  drift. A transcript exported to a path outside `~/.claude/projects` is not filtered, because no
  project owns it and naming it is the caller's explicit choice. Claude Code's own transcript tree
  is not compartmented at all, and the control available there is an agent rule in the home
  `AGENTS.md`.

**What the first sketch got wrong, and what was kept instead.** The sketch nested everything under
`[machine]` and `[roots.<name>]` tables and retired `device`, `public_roots`, `shareable_roots` and
`[tiers]`. What shipped is flat top-level tables (`activities`, `[ownership]`, `[activity]`,
`[answered]`, `[private_terms]`, `onboarded`) beside the old keys. `device` is derived from
`activities`, and the classification answers `public_roots` and `shareable_roots` wherever a root is
classified. The old keys stay readable, so an unclassified config keeps its meaning and nothing
needs migrating the day the code lands. The sketch also replaced the tier split with one store per
compartment group. What shipped keeps the split on a contractor device and adds one store per client
under `~/plans-clients/<root>`, so the isolation between clients is physical: a session in one
client's root has no store path that reaches another's.

**The shared store's folders were moved onto identities once, from one machine.** `links rename`
moved the 8 folders the first machine had named after its own root to `<host>/<owner>/<repo>` on
2026-11-26. The other machine read them through `repos.toml` when it pulled. It was deferred until
both machines ran the new code, because the old version names every new link's folder after the
clone path.

## What it costs to ask what is open

Every command here is read by an agent that pays for the output in context, so the shape of the
output is a design constraint rather than a presentation choice. The corpus that forced the
question, measured on one machine 2026-08-29: 68 open plans across 8 repos plus the unscoped area,
49 of them `idea`, and the cross-repo listing printing 117 lines to answer "what is open".

### Why the listing reports status drift, and nothing enforces it

The origin measurement, 2026-08-28, before any aggregator existed: six repos under one root carried
a `plans/` directory, **56 plan files, all with `status:` frontmatter, none visible from any repo
but their own** — 44 `idea`, 7 `in-progress`, 3 `blocked on`, one `landed`, one `abandoned`, and one
`done`.

`done` is not in the vocabulary. A second status line was a free-form paragraph where an enum
belongs. **Neither was caught by any repo's quality gate, because each gate only ever sees its own
repo** — which is the whole argument for a family-wide view in one sentence, and it is evidence
rather than reasoning: the first run of the aggregator surfaced both.

It reports and does not enforce, deliberately. A gate that refused an unknown status would have to
live in every repo's own gate to catch anything, which is the arrangement that missed these in the
first place; and a free-form status is sometimes the honest answer while a plan is genuinely between
states. Nobody has to remember to look, because the listing is already the command being run.

**It was family-scope-only until 2026-09-02, and that was an accident of where the code sat rather
than a design constraint.** The asymmetry it produced is what forced the change: the session that
_sees_ a drift from family scope is standing in another repo and may not write to the one that owns
it, so the finding gets filed as a plan and waits for a session that — at repo scope, where the
drifted string renders as an ordinary group heading — would never be shown it. Two more instances
were found that way on 2026-09-02, both in another repo, both filed rather than fixed. Unlike the
`depends_on` view, which genuinely needs the whole corpus because an edge points at another repo,
drift needs nothing a single repo lacks: the vocabulary is a fixed enum. Family scope keeps the
check for the case only it can serve — a repo nobody is currently working in.

The unfiltered set is what the check reads, which matters for one shape: a drift beginning with a
terminal status (`landed by hand`) groups as terminal, so the default open-work filter drops it
before the rows are printed. Reading drift off the displayed rows would hide exactly the drift that
claims a plan is finished.

### Why one command with a scope axis, and not two commands

`list` and `backlog` differed only in breadth — one repo against every repo — which is one axis, not
two commands. The general rule they were violating is the one against a top-level enum branching
into near-duplicate trees: scope is an axis, the filters (`--status`, `--tag`, `--stale`, `--since`,
`--all`) are others, and they combine. Merged, every filter works at either breadth, which neither
command managed before.

`list` kept the name because it is the one an agent guesses cold, and `backlog` was removed outright
rather than kept as an alias: an alias pair is exactly the surface bloat the merge existed to
remove. The default scope is `auto` — `repo` inside a routed repo, `family` outside any repo or
inside the store — which absorbs "am I in a project" as detection rather than as a rule anyone has
to remember.

### Why the per-repo view ignores the route

Repo scope reads the repo's `plans/`, its store mirror **and** `_unscoped/`, whatever the route
says. Routing decides where a _write_ lands; letting it decide what a _read_ can see is what kept
unscoped plans invisible from every repo on a machine whose roots are all `mode = "repo"` — and the
unscoped area is where ideas with no home go, so the set most in need of resurfacing was the set
nothing surfaced. Rows stay labelled `repo` / `store` / `unscoped` so the origin is never ambiguous.

This is the same argument the cross-repo view had always made for itself — discovery must not depend
on the routing config being complete — never applied to the per-repo one.

### Why only the `idea` tier is capped, and by count rather than by date

`in-progress`, `blocked` and `planned` are bounded by how much work can actually be in flight: 19
rows machine-wide against 49 `idea`, measured 2026-08-29. Only `idea` grows without bound, so it is
the only tier whose cost is worth bounding. A cap that can hide in-progress work makes the command
unsafe to trust, and a truncated answer to "what's next" is worse than an untruncated long one.

By count, not by time: a `--since 30d` window returns nothing in a quiet month and forty rows in a
busy week, so the token cost stops being predictable — and predictable token cost was the entire
motivation. The default is 10, measured rather than guessed (the whole-machine listing goes from 117
lines to 64), configurable as `[view] idea_limit`, overridable with `--limit`, and the footer always
says how many rows were elided. `--stale` and `--since` exist as independent filters; neither bounds
default output.

**Capping one tier only moves an unbounded cost unless every unbounded section is bounded.** With
the ideas capped, `depends_on` became the largest section in the family listing — 22 of 81 lines,
and growing with the corpus exactly as the ideas had. Fixed by summarising the edges as per-repo
counts at family scope and printing the actionable half, "waiting on this repo", at repo scope,
where it is bounded by definition. The general lesson: after capping the obvious tier, re-measure
and look for what is now largest, rather than assuming the cap solved the problem.

**Hiding terminal-status plans silently would have broken the convention the listing serves.** The
merge gave repo scope the cross-repo view's "hide landed/abandoned" default, which the per-repo
listing never had. But `plans/` is a working set that empties out, so a `landed` plan still sitting
in one is a retirement owed, and hiding it with no trace removes the only thing that ever prompts
that retirement. Resolved with a footer counting them — the same information in one line instead of
N. Caught by an existing test failing, not by review.

### Why the setup walkthrough is a flag, and why the script never prompts

`install --explain` prints the setup decisions as data — for each: what it is, what is currently
set, what it would suggest, and what it costs to get wrong — and `SKILL.md` instructs the agent to
walk them with `AskUserQuestion`. The script stays non-interactive because a prompt inside an
agent's Bash call hangs the session with nothing to type into, and because the script has to keep
working when a human runs it by hand. So the agent is the interactive surface, and a dry run of the
verb that does the work is the natural place to hang it: a top-level `init` would have been the
third thing in this tool called some form of "init", since `config init` already means "write the
skeleton".

The piece that did not exist was the write-back. The skill said "record the answer in the config"
and left the agent hand-editing TOML — the most error-prone step in the whole convention and the
only one with no gate behind it. `config set <key> <value>` closes it, editing lines surgically the
way `describe` already did: find the table header, drop any existing line for the key, insert. The
key's table is whatever precedes its first dot, and only when that is a known table name, since a
`[repos]` key is a path full of dots. Values are encoded by handing the argument to `tomllib` and
seeing whether it already parses, so `10` stays an integer and a bare `store` becomes a string with
no second encoder able to disagree with the reader. A vendored TOML writer was never needed, and
would have broken the stdlib-only constraint.

[PITFALL: **validate-after-write leaves a broken config behind.** The first version wrote the value
and then re-loaded to check it, so a rejected value stayed on disk and every subsequent command
failed on it — a worse failure than the one being reported. The write is rolled back before the
error is raised. Found by writing the test for the rejection path, not by using it.]

The walkthrough asks one question per unrouted root **only when no `default` covers them**. With a
default set, every such root already has the same answer, and asking anyway turned a five-question
walkthrough into a twelve-question one on the first real machine — questions the user pays for whose
answers were never in doubt. It also does not ask about the display cap: nobody has an opinion on a
row limit before they have used the tool, and every question added to setup is paid by everyone who
just wants the defaults. It ships with a default, `doctor` prints it, and `config set` changes it.

### Why the inspection command is `doctor` and reports by root

Not `status`: `set-status` already exists and `status:` is a plan's frontmatter field, so
`plans.py status` would read as "the status of a plan" to every future session. Pick the unambiguous
name rather than a near-miss.

It answers enrollment, locations, tally and problems in one call, because two calls cost more than
one output. The problems list is what `install` used to report only at setup time — a store that
lost its git identity afterwards went unnoticed until `archive` returned nothing and looked like an
empty history.

[PITFALL: **a per-repo enrollment listing is a roster of every employer and client on the machine.**
The first version printed one row per clone: 80 lines, 71 of them naming a work repo — the exact
artefact this skill's confidentiality rule exists to keep from being produced casually, and the
opposite of the token goal that motivated the command. Routing is a per-root decision, so the root
is the right unit, and an individual repo is named only when it actually holds plans. 80 lines to
25. The general lesson: when a command enumerates repos, ask what the row unit discloses before
asking whether the output is too long — the two problems had the same fix here, but only by luck.]

### Why a new command is not finished until the description mentions it

Found while finishing this work, 2026-08-29: the skill's `description` listed capturing, drafting,
retiring, migrating and auditing — and never "what plans do we have" or "what should I work on",
which is the request the whole consolidation existed to answer. Every command could have been
perfect and the skill would still not have loaded on the asking. **A change that adds a new reason
to invoke a skill is not done until the description says so**, and the cost is real: the description
has a 1024-character cap, so naming the new reason cost a trim elsewhere.

### Small uniformity rules that each cost a retry

- **`--json` is on every reading command.** A flag available on some commands and not others costs a
  retry each time an agent assumes uniformity, which is cheaper to finish than to document.
- **The file argument is positional where a command requires one, `--file` where it narrows a
  default of every plan.** The split is principled, and a session still ran `refs --file <name>`
  seven times in one loop after using `tags --file … --tag DEFERRED` a minute earlier (2026-08-30) —
  because the surrounding usage is what an agent pattern-matches off, and it does not run `--help`
  on a command it has just seen a sibling of. Stated once in the command block; changing signatures
  for uniformity would cost more than it buys.
- **A `P=…` shell variable in documented examples is a fiction.** Shell environment does not persist
  between an agent's Bash calls — only the working directory does — so every documented invocation
  is the whole path.
- **The command list is grouped by the moment each command is needed**, behind a "start here" of
  three, rather than one flat list at equal weight. Lifecycle order was the wrong axis: an agent
  does not read the file front to back, it arrives already knowing which moment it is in.

## Why this is a skill and not an MCP server

Settled 2026-08-29. The worth of it is judgement, not mechanism: what may not stand in a published
repo, when a plan may be deleted, how content is sorted at retirement. An MCP tool carries no text
that a model reads before it decides, so the skill would stay, and two things would have to be kept
in step. The structured interface is there already, as `--json`. A third reason has grown weak
since: that a server's tool descriptions load into every session. Claude Code holds them back until
they are searched for.

Any one of these reopens it: an agent without a shell; requests that keep missing the skill after
its description was worked on (measured 2026-09-01, it was chosen 70 times by itself against 15
typed); a second program that needs the state of plans. It would then be a thin wrapper around
`plans.py` in a repo of its own.

## Prior art

Checked how established communities solve "dated proposal document with a lifecycle" before settling
on this design — mechanics were borrowed where they were good and cheap, ceremony and permanence
were rejected where they didn't fit a personal/small-team, poly-repo, single-machine context:

- **MADR (Markdown Architectural Decision Records)** —
  [adr.github.io/madr](https://adr.github.io/madr/), the de facto standard ADR format. Its
  [template](https://raw.githubusercontent.com/adr/madr/main/template/adr-template.md) uses flat
  YAML frontmatter with
  `status: "{proposed | rejected | accepted | deprecated | … | superseded by
  ADR-0123}"` and
  `date: {when the decision was last updated}` — the direct source for this design's
  minimal-frontmatter approach, `date`/`updated` meaning _last touched_ rather than _created_, and
  folding a supersession pointer straight into the status string instead of a separate field. ADRs
  are immutable once `accepted` — "corrections to typos and link rot are fine, but conclusions are
  not edited; write a new ADR that supersedes this one" — which is exactly the permanence this
  design rejects for `landed`.
- **Python PEPs** — [peps.python.org/pep-0001](https://peps.python.org/pep-0001/) — a richer status
  vocabulary
  (`Draft, Active, Accepted, Provisional, Deferred, Rejected, Withdrawn, Final,
  Superseded`) for a
  much bigger, multi-year governance process. Confirms the general pattern (single closed-vocabulary
  status field on a dated proposal doc) but is overkill here — states like `Provisional`/`Deferred`
  weren't worth importing.
- **Rust RFCs** — [rust-lang.github.io/rfcs](https://rust-lang.github.io/rfcs/) —
  `draft → active
  (accepted, not yet implemented) → complete/inactive`, plus a `postponed` state
  for stalled RFCs. The same core progression this design lands on (idea/planned/landed, plus
  `blocked on ...` mirroring `postponed`), arrived at independently before the comparison was made.
- **GitHub Spec Kit** — [github.com/github/spec-kit](https://github.com/github/spec-kit),
  `spec-driven.md` — the most directly comparable AI-agent-era prior art. Uses `spec.md` → `plan.md`
  → `tasks.md` per feature, but deliberately carries **no status frontmatter at all**: these are
  living documents "edited in place... when requirements change, you update the specification," with
  freshness implicit rather than explicit. It also keeps a separate `memory/constitution.md` holding
  immutable, repo-wide governing principles checked against every spec — the same shape as a repo's
  own `AGENTS.md` staying a separate narrative/governance layer, independent validation of keeping
  plan frontmatter decoupled from it day-to-day. Spec Kit was also checked specifically for how it
  handles pre-spec ideation: it deliberately ships no `/brainstorm` command (community consensus: AI
  is capable enough without one, and a formal brainstorming step risks bloated, overengineered
  pre-specs), and real-world adopters keep ideation in a wholly separate system (a ticket tracker, a
  chat scratchpad) rather than inside Spec Kit's own tracked files at all — a gap this design closes
  by giving `idea` its own status and section template inside the same file, rather than punting
  ideation to a second system.
- **Conventional Comments** — [conventionalcomments.org](https://conventionalcomments.org/) — a
  closed label set plus free text (`<label> [decorations]: <subject>`) for code-review comments,
  with machine-parseability as an explicit goal. The direct precedent for this design's inline tag
  vocabulary: a small fixed set of labels, each signalling intent, prefixed so both a human skimming
  and a grep can pick them out. Its labels themselves (`praise`, `nitpick`, `suggestion`, `issue`,
  `question`, `thought`, `chore`) are review-flow concepts and don't transfer — a plan file needs
  lifecycle concepts instead — but the shape and the "seven, not twenty" restraint both do.
- **Claude Code's own plan mode** — no persistent status convention of its own; a plan is transient
  until approved, then the plan file's job is done. Confirms there's no existing
  Anthropic-sanctioned answer to "how do I track a plan after approval" — this convention fills a
  real gap rather than duplicating a built-in mechanism.

**Takeaway:** the decision-record camp (ADR/PEP/RFC) uses explicit status _and_ keeps every record
forever, because their job is permanent institutional memory. GitHub Spec Kit skips status entirely
because its documents are continuously rewritten and never really "finish," and punts pre-spec
ideation to a different, disconnected system. This design borrows the decision-record camp's cheap,
greppable status mechanics and the living-document camp's in-place-editing spirit, but rejects both
camps' actual endpoints: not permanent archiving, and not open-ended living documents either — every
plan is meant to terminate in a deliberate migrate-then-delete step.

## How a form on Crowley ends

2027-01-01, decision 22. The person: "if a form has multiple options, and i make choices on each,
then the way i make a decision at the end of the form should be clear about what's happening". Some
presses sent at once and others only marked, with the same look; they pressed a button on a card and
did not know afterwards what they had sent.

The rules in `decisions.md`, "On the page", are taken from what is published and not invented:

- one way of saving in one form, and one button that saves
  ([Primer](https://primer.style/ui-patterns/saving);
  [Nielsen Norman on switches](https://www.nngroup.com/articles/toggle-switch-guidelines/));
- one main button ([GOV.UK](https://design-system.service.gov.uk/components/button/),
  [Apple](https://developer.apple.com/design/human-interface-guidelines/buttons));
- say it back before it goes
  ([check answers](https://design-system.service.gov.uk/patterns/check-answers/),
  [W3C, undo](https://www.w3.org/WAI/WCAG2/supplemental/patterns/o4p05-form-undo/));
- pick nothing for them ([GOV.UK](https://design-system.service.gov.uk/components/radios/)); similar
  questions are the exception they asked for, to save presses;
- ask twice only for what is grave, and say what will happen
  ([Nielsen Norman](https://www.nngroup.com/articles/confirmation-dialog/)).

**Rejected:** saying only afterwards what went out (no new press, but nothing is seen before it is
sent), and leaving it as it was.

**Why no statechart library.** The two charts are flat, with no timers and no nesting, and a skill
is installed by copying files. XState 5.33.5 is 2.2 MB unpacked and would be the page's one
dependency. Plain data in `desk_logic.js` gives the same three checks (every state reached, no press
that leads nowhere, no send without undo) and one browser test for each press.

## Pictures that are compared, and records that are answered

- **Options' pictures are large, and a round shows them with their buttons** (2027-01-01: as stamps,
  colour themes and fonts could only be compared by opening each one, and a round hid them behind a
  press). Landscape pictures take the card's width one under another, upright ones stand two
  abreast, and `###` parts follow the choices where options are pictured, so that extras are not
  read first. Rejected for rounds: a note in `check` saying that a round hides pictures. It is a few
  lines, but the person chooses by eye, and the note would only have moved the question off the
  round.
- **`decisions.py` keeps what it did not change as the file has it**, and writes new text as a
  markdown formatter would. Rewriting the whole record left every answered one failing the
  repository's format gate.
