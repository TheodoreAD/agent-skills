# Design rationale: session-harvest

## The problem this solves

Claude Code's built-in auto-memory system already defines a complete taxonomy (`user`/`feedback`/
`project`/`reference`) and a save procedure. What it doesn't do is _proactively_ review a session
for what qualifies, and it has no opinion on cases where memory isn't actually the right home —
specifically, plan-specific work-in-progress (which the `plan-conveyor` skill already tracks with
its own lifecycle) and repo-specific durable knowledge (which belongs in `AGENTS.md`/`docs/` so it's
version-controlled and visible to every contributor and every agent tool, not just this one
harness's private memory store). Left alone, the natural failure mode is either nothing gets saved
(the user has to ask every time) or memory becomes a second, drifting copy of things `plans/` or
`AGENTS.md` already own.

## Prior art considered

**`dhanesh/agent-skills@context-hygiene-kit`** (found via `skills find`) — a heavy always-on system:
three lifecycle hooks (Stop/PreCompact/SessionStart) wired into `settings.json`, a Python
`ContextLedger` with token-budget eviction, marker-line capture conventions (`DECISION:`/
`CONSTRAINT:`/`QUESTION:`/...), a 27-test install gate. Automatic infrastructure installed once, not
something invoked on demand, and with no awareness of this harness's own memory taxonomy or of
`plan-conveyor`. Rejected: wrong shape for "something I can call easily," and duplicates work the
harness's memory system + `plan-conveyor` already do, via its own separate marker/ledger convention.

**`melodykoh/learning-loop-skill`** (found via web search) — the closest match in spirit: an
explicitly-invoked Claude Code skill (`/learning-loop scan` / `/learning-loop wrap up`) built around
the same "review a session, route findings to the right file, don't lose things at compaction"
problem. Its documented history is itself informative: earlier versions relied on description-based
auto-triggering and found it "asymmetrically unreliable," so it switched to explicit invocation —
directly adopted here (`/session-harvest` as the primary entry point, natural language as a
secondary match only). Also adopted its inclusion bar essentially verbatim: _"if this were lost,
would a future session go wrong?"_ — a sharper filter than a vaguer "is this worth noting."

What was **not** adopted from it, deliberately:

- **Sub-agent dispatch with hand-off files** (six separate dispatch prompts, each sub-agent
  inheriting no context, coordinating via files on disk). Built to keep a _very_ long-running
  capture process off the main session's context budget. This skill's scope is one on-demand pass
  over one conversation — not enough volume to justify the coordination overhead.
- **Watch-list clustering of recurring failures across sessions**, with a "maturation" threshold (≥5
  sub-incidents) that auto-drafts an execution plan. Solves a scale problem — patterns repeating
  across _many_ sessions — this user hasn't hit. `plan-conveyor` already gives a lighter-weight path
  for anything that turns out to need real planning.
- **Adversarial persona review** (two critique personas checking every conclusion before it's shown
  to the user) and a separate **Judgment Ledger** for worldview-level shifts. Both are real,
  validated ideas for a system capturing at much higher volume/noise than this one — but they add
  real weight for a case this harness's existing taxonomy already covers well enough.

If the lightweight version here ever proves too noisy in practice — memory or docs filling with
low-value entries, or routing decisions needing constant escalation — `learning-loop-skill`'s
heavier machinery (quality gates, zoned verification detail, persona review) is the documented next
step, not something to reinvent from scratch.

Other hits from the same research pass — `coleam00/claude-memory-compiler`,
`TranHoaiHung/claude-memory-hub`, a Hindsight gist, `mvara-ai/precompact-hook` — are all
`PreCompact`-hook-based auto-capture systems, same "automatic infrastructure" shape as
`context-hygiene-kit` and rejected for the same reason. There's an open Claude Code feature request
for agent-type `PreCompact` hooks (`anthropics/claude-code#36749`) that would let a hook itself
review the conversation before compaction — worth revisiting if/when that ships, since it would let
this skill's procedure run automatically instead of only on demand, but that's a future option, not
something to build around now.

## Why plan-specific content is excluded from memory

It's tempting mid-session: a plan's context and rationale feel exactly like the kind of thing worth
"remembering." But memory has no retirement mechanism — `plan-conveyor` plans move through
`idea → planned → in-progress → landed/abandoned/superseded` and get pruned once their durable
content has a permanent home (see `plan-conveyor`' own "Retiring a plan" procedure). A memory entry
covering the same ground would just be a second, unmaintained copy that goes stale the moment the
plan's status changes, since nothing prompts memory to be updated in lockstep. Keeping a hard line —
plan-shaped content never gets a memory entry, full stop — avoids that drift entirely rather than
trying to keep two systems in sync.

## Why memory is now framed as "temporary-only, expect it to be rare"

Originally this skill treated memory as a normal, if secondary, destination — routing filters carve
off plan/`AGENTS.md`-shaped content, and whatever's left still gets saved as memory via the
harness's own procedure. Confirmed directly by the user 2026-08-23 (same day as the cross-repo
routing filter above) that this framing had already been overtaken by events: an earlier session did
a full restructuring pass and moved everything durable that used to live in memory into
`AGENTS.md`/`~/.agents/AGENTS.md` instead, on purpose — not an accident to restore. Memory's own
`MEMORY.md` index was found empty on disk afterward, which read at first like data loss; it wasn't.
The corrected mental model: memory holds nothing durable at all now. Step 2's filters were always
meant to catch everything durable _before_ it reached memory — this just makes explicit that what's
left over should be rare and genuinely temporary (a deadline, a hold-off note), not a quieter
version of the same "personal preference" content the cross-repo filter already redirects to
`~/.agents/AGENTS.md`.

**Superseded 2026-08-29 — see the next section.** The "rare and temporary" framing left a door open,
and it was walked through.

## Why no memory tier at all (2026-08-29)

The user's ruling, on finding a session had written into Claude Code's per-project memory directory:
**no memories, for any harness, for any project, for any reason.** Project data and user-wide
practices must not be vendor-locked, because the work has to be portable across harnesses. The
carve-out is harness **configuration** — `settings.json`, hooks, keybindings — which is expected to
differ per harness because it describes the tool rather than the work.

What makes this worth a rationale entry is _how_ the previous framing failed, because the failure
mode generalises to any rule this skill writes.

The session had been asked to file a next-session handoff "somewhere durable". It considered the
plans store and the repo's `plans/`, rejected both on the design grounds recorded in the now-retired
`agent-skills` plan `2026-08-29-next-session-prompt.md` (a handoff is ordering and immediacy, and a
plan file would give it a status field and a retirement it should never need — the reasoning is in
the next section), and chose the memory directory because it is the one destination loaded
automatically at session start. It then read the governing rule — `~/.agents/AGENTS.md` saying that
directory "is a staging area only, never a durable store — it's siloed per project directory" — and
reasoned: the objection is about durable _knowledge_ being siloed; this content is deliberately
perishable and deliberately per-project; therefore a staging area is exactly right. It even wrote
the tension into its own report before proceeding.

Every step of that is defensible against the rule as written, and the outcome was still wrong. The
defect was that the rule explained a **mechanism** rather than stating a **prohibition** — and a
mechanism can be argued around by anyone who accepts it. The corrections were made in two places:
the ban is now absolute here, and `power-user-linux-setup` carries a filed plan
(`2026-08-29-no-harness-memory-stores.md`) to restate the `~/.agents/AGENTS.md` section the same way
and move it out of that file's "Claude Code specifics" block, since sitting there was part of why it
read as a note about one vendor's feature rather than a general rule.

The cheap sorting rule that replaces the reasoning: **configuration describes the harness; anything
describing the work is a plain file any agent can open.**

One practical finding, against the fear that a flat ban loses something: it did not. The handoff was
re-filed as an ordinary plan at `status: in-progress`, which `plans.py list` already sorts above
everything else, and the only thing genuinely lost was automatic loading at session start — which is
worth nothing anyway if only one vendor's sessions get it.

## Why the next-session prompt is printed and never stored (2026-09-01)

Step 9 is short and reads as obvious. It was asked for three times across three days and built twice
wrongly first, and the two failed attempts are why each of its constraints is absolute rather than a
preference.

**The design constraint is staleness, and on this machine it is not hypothetical.** Measured inside
the single hour that produced the second request, every row an assertion a handoff would have
carried:

| assertion, when written                   | how it went stale                                                          |
| ----------------------------------------- | -------------------------------------------------------------------------- |
| "`absorb`: silent, nothing waiting"       | a parallel session filed a plan for this repo minutes later                |
| "the plans store is clean"                | went dirty, then clean, then dirty again — twice                           |
| "6 plans await retirement"                | became 9, partly by this session's own subsequent status fix               |
| the store "has no remote, deliberately"   | a two-tier split landed mid-session; the shareable tier may have one       |
| "nothing is filed for `agent-skills` yet" | trusted from a 10-minute-old check; a duplicate plan was filed as a result |

The last row is the one that matters: a stale assertion did not merely mislead, it **caused
duplicated work**. A prompt asserting yesterday's state to a session that trusts it is that same
failure with a longer fuse.

[PITFALL: **the natural implementation — write the report's last zone into a file — produces exactly
the artefact that fails this way, and it fails silently.** A confidently-worded stale prompt and an
accurate one read identically, which is the same silent-by-construction shape the CI-poll and
stale-fetch bullets are about. That is why "printed, never a file" is stated as a constraint and not
as a default, and why each item pairs the command that re-derives its state with the action if it
still holds — the split made structural rather than hedged in a sentence.]

**Both earlier attempts were built and both were argued down by what they became.** The first
re-filed the handoff as an ordinary plan, and it worked: a session opened on it the next day, ran
each item's check, found every item either done or grown, and the plan retired itself through the
normal procedure — which a "prompt" would have had no way to do. That is the finding, not a failure:
**most of a handoff falls on the `plans/` side of the boundary**, and what is left is the part
`plans/` cannot express. The second attempt was the memory-directory filing the section above
records.

**What finally specified it was the user saying why it kept disappointing** — 2026-09-01: _"I keep
asking for this manually and I don't give all the details."_ Step 9 already existed and said only
what to leave out, so every prompt was improvised from whatever the session happened to remember,
which is precisely how it fills with marginal detail. **The feature was never a store; it was a rule
for what earns a slot** — which is why the design that shipped is a subtraction rule rather than a
format.

Three constraints, each closing one of the questions the two attempts raised:

- **Printed, never written.** The user pastes it into the next session within minutes, which is the
  only reason it may assert anything at all. This dissolves append-versus-replace, the storage
  lifecycle and most of the staleness objection in one move. An append-only file would have been a
  second lifecycle store with no retirement mechanism — the objection this skill already makes to
  parking plan content in memory — and replacing loses the trail.
- **Built by subtraction.** The next session's own opening moves — `absorb`, `list`, `git status`
  plus the ahead-count — already print the incoming plans, the open work and the dirty state, so run
  them and include only the delta. That is the mechanical test for "marginal", and it is stronger
  than the prose definition it replaced: the boundary against `plans/` is **subtraction, not a
  definition**. What survives is three kinds — ordering (nothing on the machine says what to do
  first), perishable state with a short fuse, and a decision not yet in any file, the last being a
  self-check rather than a category, since a non-empty one means the routing step failed.
- **Capped at five.** The cap is what keeps the prompt from becoming a plan with no status field.

The cross-repo line is a **test rather than a ban**: another repo earns a line only when the item is
high-risk or irreversible **and** would change what the next session in this repo does. An unpushed
commit or an open plan elsewhere fails the second half, because that repo's own session is handed
those by `absorb` — which is also why a per-machine prompt was rejected outright: it has nowhere
natural to live and reaches sessions it is irrelevant to.

## Why plan lifecycle decisions defer to `plan-conveyor` instead of a session-harvest judgment call

The plan-specific routing filter's original wording ("check whether the relevant plan file already
captures it") only covered the case of content with no plan file yet — it said nothing about a plan
file that already exists but has drifted stale (marked `planned` when the work has since landed).
Confirmed as a real gap 2026-08-23: mid-harvest, a plan for a just-landed feature was still marked
`status: planned`, and rather than invoking `plan-conveyor` to apply its own documented retirement
procedure, an ad hoc `AskUserQuestion` was raised asking whether to retire it — duplicating a
decision tree (`plan-conveyor`'s "Retiring a plan": default preserve, migrate rationale if not
already covered elsewhere, commit-then-delete) that already existed and already had a considered
default. The user's correction — "why isn't the plan docs skill kicking in?" — was exactly right:
session- harvest's job is to _notice_ the drift and route it, not to reinvent `plan-conveyor`'s own
procedure inline. Any future friction about _how_ a plan should be retired belongs in
`plan-conveyor`'s own rationale file, not here — this skill only needs to remember to hand off, not
to re-derive the answer.

## Why a mid-restructure destination routes to the plan, not the file

The routing filters answer "which file owns this?" and silently assume that file is in a steady
state. Confirmed as a gap 2026-08-23: two cross-repo rules routed cleanly to `~/.agents/AGENTS.md`
by the filters, but `power-user-linux-setup`'s leanness-pass plan (since landed and retired; its
admission criteria are now permanent in that repo's `contributing/global-agents-md.md`) was
mid-flight against that exact file — cutting it from 30 sections on the finding that oversized
instruction files degrade adherence _wholesale_, and adding admission criteria (state a trigger,
don't duplicate, evidence to a tier-3 rationale doc) precisely to control what gets in. Appending
two new sections would have been correctly routed and wrong anyway: it bypasses criteria written to
stop that, adds to a file being measured as it shrinks, and lands in a tree another session is
editing.

The resolution generalizes past `~/.agents/AGENTS.md`. Any destination can be under an open plan
reshaping it, and in that window the plan — not the file — is what owns admissions. Recording the
candidate as a `[NEEDS CLARIFICATION: ...]` with its trigger stated (the `plan-conveyor` tag
vocabulary) keeps it in the same backlog grep as everything else that plan must decide, so it is
judged in context rather than discovered later as an anomaly in the diff.

Worth noting what this does _not_ license: parking a candidate in a plan is not a way to avoid
deciding. It applies only when a plan genuinely owns the destination's shape right now. Absent that,
the ordinary filters stand and the content goes in the file.

## Why the self-update mechanism exists

A convention skill that only ever gets read, never revised by what actually happens when it's used,
drifts out of date the same way any unmaintained doc does — except worse, because nobody re-reads a
skill file the way they'd re-read `AGENTS.md`. Routing genuinely ambiguous cases to the user instead
of guessing is necessary but not sufficient: if the resolution isn't captured, the same ambiguity
resurfaces next session, and the user ends up re-explaining the same judgment call indefinitely.
Folding the resolution back into `SKILL.md` — small, additive edits, not a rewrite — is what makes
this genuinely reusable across sessions and projects rather than a one-shot script. The mandatory
step of finding and editing the _source_ repo (not the installed copy) matters because
`inv ai.install-skills`-installed copies are plain file copies, not symlinks — editing one silently
doesn't propagate anywhere and gets overwritten on the next install run.

## Why the canonical source must be read before drafting (2026-08-24)

The skill already said never to edit the deployed `~/.agents/AGENTS.md`, which handles the _write_
side. The missing half was the _read_ side: a session's context carries whatever
`~/.agents/AGENTS.md` looked like when the session started, and that file is regenerated from the
`config/agents-md/` fragments by `inv tools.install`. After the leanness pass restructured the
source from 30 flat sections to 6 clusters, a running session still held the old shape — so "extend
the existing rule's section", the admission criterion this skill routes candidates through, would
have been applied against section names that no longer existed. The failure would have been silent:
an edit landing in a plausible but wrong place, or a new heading created for a rule that already had
a home. One `grep -n '^## '` against the source avoids it.

## Why the harvest sweeps live state, not just the conversation (2026-08-28)

The skill was built on one assumption: everything worth catching is _in the conversation_, so
re-reading it is sufficient. A single run falsified that. Its most valuable findings came from
places the transcript could not describe:

- **The process table.** Four backgrounded CI-poll loops were alive 36 hours after the turn that
  spawned them, still issuing requests, having made on the order of 26,000 API calls between them.
  They could never exit — `gh run list --commit` matches only the full 40-char SHA and returns `[]`
  with exit 0 for an abbreviation, so the predicate compared `null` to `"completed"` forever.
  Nothing in the conversation could have revealed this: the transcript records the loops being
  _started_, and a loop that cannot fail produces no output to contradict that. Only `ps` shows it,
  and only if someone looks. The tell that separates hung from working is a `sleep` child a few
  seconds old.
- **Git and CI.** Cheap to check, and the failure mode is a session confidently ending with an
  unpushed commit or an unread red run.
- **Unkept promises.** The run's own last pre-compaction message said "CI is running; I'll report
  when it lands." That was already false when written. A harvest that reads only the conversation
  would have copied the claim forward as fact.

Ordering was changed at the same time and for a related reason. The report had judgment calls first,
on the theory that the user reads top-down and should hit decisions early. In practice a long report
is skimmed, and skimming retains the _end_. Urgency now ascends: settled → persisted → decisions →
risks → needs-action-now. Each risk carries its falsifier, so "this should be fine" stays a claim
that can be checked rather than a reassurance.

The step also shifted from reporting to acting. Finding four runaway processes and merely listing
them would be a worse outcome than killing them, and the same holds for a measurement that exists
nowhere but the transcript: write it into the plan that owns it. What stays reserved for the user is
what is genuinely theirs — anything outward-facing, and anything with a real trade-off.

## Why the sweep's checks name a command rather than the mistake (2026-08-30)

Three of step 5's checks now open on the exact command to type — `git fetch origin` alone in its own
call, `gh run view --json`, and an ahead-count against a resolved branch. Each began as prose
describing the mistake to avoid, and each was rewritten only after a run executed the prose version
and made the mistake anyway, with the wording in front of it.

The failure is the same in all three, which is the argument for the shape rather than for three
unrelated warnings: a pipe reports the _filter's_ exit code. `| tail` turns
`gh run watch --exit-status` — a flag whose entire purpose is converting a red run into a non-zero
exit — into a guaranteed `0`. `| wc -l` turns `git log <bad ref>..HEAD`, which exits 128 with
`fatal: ambiguous argument`, into a calm `0` that reads exactly like a clean tree. Each time, the
check meant to catch a silent failure fails silently itself, and the number it prints is
indistinguishable from the true one.

The branch case adds a second layer worth stating separately, because it is a substitution rather
than a syntax error: the bullet is written `origin/<branch>`, and every run has to put something
there. Measured 2026-08-30 across every clone under this machine's projects root — 71 repos, 22 on
`main`, 23 on `master`, the remaining 26 on a feature branch — so `main` is the wrong guess more
often than the right one. That is why the rule is unconditional rather than a caveat about the one
store where it was caught.

The counter-argument, considered and rejected: three "type this exact command" bullets make the step
read as a script rather than as guidance. It loses because the two earlier ones were themselves
rewritten into that shape after prose failed repeatedly, and the third arrived carrying the same
evidence — a session that had the prose in front of it and piped anyway.

One correction belongs here, because the plan that filed the finding stated the cause wrongly: it
recorded `git log` as treating an unknown revision on the left of `..` as empty when the output is
being counted. It does not. Unpiped, the command is loud and exits 128; only the pipe makes it
quiet. A mechanism inferred from an observed symptom is not a measured one, and this wrong mechanism
would have aimed the fix at git's ref resolution rather than at the pipeline — which is the part
that also breaks the two neighbouring checks.

## Why the mechanical half is a script and the judgement half is not (2026-09-02)

The section above is the argument's last prose-only iteration: name the exact command, because prose
describing the mistake was executed wrongly with the wording in front of it. `harvest.py` is what
happens when that argument is followed to its end — **a correction a script can simply not make does
not belong in prose at all.**

The evidence is a census of what every run had been re-deriving. Measured 2026-09-02 across this
machine's whole transcript store, **24,429 Bash calls in 1,134 transcripts**:

| hand-rolled shape                         | calls | distinct sessions |
| ----------------------------------------- | ----: | ----------------: |
| plans-store status/log                    |   568 |                39 |
| `git log origin/<branch>..HEAD`           |   498 |                78 |
| `gh run list`/`view`/`watch`              |   378 |                55 |
| python heredoc over a `.jsonl` transcript |   164 |                46 |
| `plans.py absorb`                         |   126 |                36 |
| installed-vs-checkout `diff -q`           |    94 |                34 |
| `ps -o` for live processes                |    93 |                46 |
| anchored `depends_on` grep                |    91 |                44 |
| `git rev-parse --abbrev-ref @{u}`         |    51 |                22 |
| `audit.py --session`                      |    42 |                12 |
| `docker system df` / `docker images`      |    34 |                 8 |
| `ss -ltnp`                                |    20 |                14 |
| `state.json` / `linkScanPath` resolution  |    12 |                 4 |
| `date -Is`                                |     9 |                 6 |

**The transcript reader was the worst of them** — 164 heredocs across 46 sessions, no two alike, for
a job that has to filter user entries, extract text blocks, find `AskUserQuestion` results in
tool-result blocks and resolve a background job's real transcript. Each of those had already failed
in a documented way and each failure had been fixed **in prose**, so the next run's heredoc
reintroduced it. Six such corrections existed, every one of them recurring at least once after its
warning was written. That is the signal that the fix is not wording.

The second cost was the user's own framing, 2026-09-02: _"the harvest skill uses `date` directly,
and that creates a security prompt"_. `date -Is` is step 0's first instruction and matches no
allowlist rule, so the first thing every harvest did was interrupt the user. One
`python3 <skill>/scripts/harvest.py …` prefix is one shape to approve instead of a dozen — though no
allowlist rule is assumed here, deliberately: that belongs to the machine's own repo, and the
script's value does not depend on it.

**What deliberately stayed in prose is most of the file**: the significance test, the routing
filters, "there is no memory tier", the report's four groups and their ordering, the next-session
prompt's subtraction rule. Two things stayed out of the script for their own reasons — **the gate
re-run**, because that is the repo's command and hard-coding `inv quality.precommit` would be wrong
in every repo that does not use it; and **anything that writes**, because a script that both
measures and writes is one an agent will run without reading.

[PITFALL: **the line-count target was the thing that was wrong, and is reported as missed rather
than met by deleting evidence.** The plan aimed at under 700 lines and the skill went 967 -> 848.
Every command spelling is gone — step 5 fell 270 -> 218 and step 0 127 -> 109, while step 2's 129
lines of routing filters never had a command in them to remove. Cutting the remaining 150 would mean
deleting the dated confirmations that make the rules survive review, which the same plan's own scope
note forbids. A size target set before the split is a target set in ignorance of which half is
which.]

Three things the build found that reasoning had not, all from running it against this machine:

- **The `AskUserQuestion` filter needed no third string-matching fix at all.**
  `tool_result.tool_use_id` links back to a `tool_use` block whose `name` is the tool, which asks
  the transcript what the tool _was_ rather than what its output looks like — immune to every
  failure that rule has had. Measured: 7 answers by id against 8 by anchored preamble, the extra
  being a grep's own output. The preamble count is still printed beside it as a self-check.
- **Comparing `scripts/` directories raw reported three skills as differing at once**, because the
  checkout accumulates a `__pycache__` the moment a script is imported and the installed copy does
  not — a false "the install is behind" on the exact comparison step 0 exists to get right.
- **A listening process's `/proc/<pid>/cwd` is not what it serves.** Reading it that way turned a
  browser started from a repository into a finding about that repository, so the served directory is
  now inferred only for something that looks like a file server or names `--directory` outright.

## Why step 0's own instruments kept reporting clean (2026-09-04/05)

Four defects in step 0 were found and fixed inside two days, and they are worth one section rather
than four notes because they are one failure wearing four faces: **the check that exists to catch a
silent problem was itself silent, and in three of the four the right answer was already in hand.**
The fixes are in `harvest.py`, each with its incident in a comment beside the code; what belongs
here is the shape, because it is what should be suspected first the next time an instrument reads
clean.

- **`skills-state` said "installed copy matches the checkout" while the installed script was an hour
  stale.** The verdict branched on `SKILL.md` identity alone, with `subdirs_differing` naming
  `scripts` in the same payload — computed one line above the branch and never read. Found by
  running the check immediately after fixing two bugs in that same script.
- **`--skill <name>` replaced the default set instead of extending it**, so naming any skill dropped
  `session-harvest` — the one skill step 0 exists to check. A harvest passed two names, got two
  clean rows, and only a second call naming `session-harvest` found its `SKILL.md` had moved after
  session start with two unpushed commits.
- **`transcript --expect` could not match a command containing double quotes**, because the
  transcript stores it as a JSON string and the search was a raw substring. The more specific string
  — the one a person is likelier to paste — is the one that failed.
- **The command block could not be run as written.** `transcript --expect` printed the right session
  and `turns` on the next line exited 1, because each line is a separate process. Three harvests hit
  it identically before it was fixed.

Two things generalise.

**The first two are the dangerous half, and they are the ones with the answer already computed.** A
check that fails loudly gets fixed by whoever hits it; a check that reports clean while wrong is
trusted, and it is trusted specifically at the moment step 0 exists for — a session about to execute
a stale copy of the very script it is fixing. So when an instrument's verdict is narrower than its
wording, the payload beside it is where to look first: in both cases the contradicting field was
already there, in the same output, on the same run.

**The asymmetry between the two mistakes is what settles each fix, and it points the same way every
time.** `--skill` extending the defaults costs three extra rows on a run that names a skill;
`--skill` replacing them costs the check itself. The verdict counting `scripts/` costs a re-install
nobody needed; not counting it costs a run that executes code it never looked at. Neither fix needs
a judgement about likelihood — only about which error is recoverable, which is why none of them
needed a second opinion.

`references/` is the one place the rule deliberately stops: it is read on demand and inert, so a
difference there changes no run, and letting it into the verdict would re-create a defect fixed on
2026-08-30 where a references-only commit fired the most expensive branch in the procedure.
Reporting it in its own wording, outside the verdict, is what keeps both properties.

**And the command block's fix was a third option neither of its two candidates had seen.** The
choices on the table were re-wording the block so each line carries `--session`, or a state file
carrying the resolution between invocations. Claude Code exports `CLAUDE_CODE_SESSION_ID` into every
Bash call and it is the transcript's own filename stem, so the bare lines resolve with nothing typed
and no cross-invocation state at all — the environment is per-call and per-session by construction.
It beat the wording fix because the re-type was never necessary, and it beat the state file because
a state file is a second thing that can be stale. `--session` stays for a harness that exports no
id, and the job check stays ahead of it, because a background job's environment names the parent
session while only its `state.json` knows the job's own transcript.

## What step 0 owes a reader once it has found a difference (2026-09-07)

Migrated from two plans filed the same day by two other repos' sessions —
`2026-09-07-skills-state-runs-from-the-copy-it-is-checking.md` and
`2026-09-07-diff-skill-md-instead-of-rereading.md` — and kept apart as plans on the first one's own
argument: one is about the check's blind spot, the other about how a reader consumes what the check
reports. They land in one section because a reader arrives with one question, which is what to do
with a staleness verdict once they have it.

**The check runs from the copy it is judging, and no ordering fixes that.** `boundary`, `transcript`
and `skills-state` are the three subcommands a harvest runs before it can know the install is stale,
and all three come from the same script. Taking the boundary from the checkout would mean resolving
the checkout first, which is `skills-state`'s own job — so some call always precedes the answer.
Observed 2026-09-07: a harvest correctly reported its own install stale across six commits, from
`~/.agents/skills/session-harvest/scripts/harvest.py`, one of the stale files it was reporting on.
It was benign — every change was in `sweep`, so all three pre-check answers matched what the current
code would have given — but the run could only learn that by diffing the two files by hand.

**Rejected — re-exec from the checkout.** Self-correcting, and a bigger promise than the problem
needs: a script that re-runs itself from a path it discovered, to remove an exposure that cannot be
removed. What is left is to make the exposure legible, so the verdict now names which subcommands
differ and whether the three pre-check ones are among them.

**The comparison is per definition, not per file**, and that is the difference between a useful line
and a restatement. A file-level diff answers "something changed", which the reader already knows.
Reachability from each `cmd_*` entry point — through module-level functions **and** constants, since
a changed pattern is the commonest way a subcommand moves while its own body stays byte-identical —
answers "does this affect what I have already read". On the session that filed it, that prints
`sweep` and nothing else. Two properties keep it honest: it fires only when `Path(__file__)` is
under the installed skill, because a harvest already running from the checkout has nothing to
re-run; and it is three-valued, so a file that will not parse says it could not tell rather than
reporting no difference.

**The other half: step 0 prescribed a diff for `scripts/` and a re-read for `SKILL.md`, and the
asymmetry was not deliberate.** Measured 2026-09-07 on a stale harvest that diffed instead: four
hunks, about forty lines against seven hundred, and every hunk changed what the run then did — the
docker attribution rule in particular, since that session had run no `docker` and the sweep listed
six images, which under the old wording invited a removal line. The re-read returns the same facts
inside the whole file.

[PITFALL: **a diff is only sound when the copy held in context is one side of it.** That holds
whenever the skill was loaded from the installed copy in the current turn, which is the ordinary
case, and fails for an installer that ran mid-session _after_ the load — there the held text is
neither side, and diffing the two files on disk compares two things the reader is not holding.
Diffing unconditionally was rejected for that case: silently wrong beats expensive. It is detectable
rather than assumed, from the install's mtime and from the available-skills listing changing
mid-session, which step 0 already treats as a free trigger.]

**`references/` took the same argument one clause further, rather than a fourth rule.** It stays out
of the verdict — a references-only commit must not fire the expensive branch, which is the
2026-08-30 finding that split the three subdirectories in the first place — but a page a run
actually opened was read from the stale copy like anything else, so that one file is diffed. Keeping
it as a clause on the existing sentence is deliberate: the verdict's boundary and the reader's
exposure are different questions, and a separate rule would have blurred them back together.

## Why the sweep now says who owns a process, an image and a store commit (2026-09-05/08)

Two findings a fortnight apart turned out to be one: **on a machine that runs parallel sessions, a
timestamp inside the session window is not an attribution, and the sweep was making that inference
at two sites while stating the opposite at a third.** The git bullet has warned since 2026-08-28
that an ahead-count "is not necessarily this session's work" and that recommending a push may
publish another session's history. Neither the disk check nor the process check inherited a word of
it, though both rest on exactly the same machine fact. The mental model was present in the skill and
applied at one site, which is why this is one section rather than two fixes.

**The docker case, 2026-09-06.** A sweep printed twenty images — 2.4 GB — as `new this session:` for
a session whose 183 Bash calls contained no `docker` at all; they were a parallel session's
container-testing work, registry ports and all. The mislabel is worse than a wrong row because of
what the bullet tells the reader to do next: propose a removal line. So the report proposed deleting
images the session did not create, while a live session might have been mid-run against them — and
the bullet's own stated reason for never deleting unasked is precisely that an image another session
is about to reuse costs a rebuild. It also reads as authoritative in the one direction nobody
checks: "your session left 2.4 GB" is specific and plausible, and the session reading it has no
cheap way to know it ran no docker.

The fix is a cross-check the transcript already affords — did this session invoke `docker` at all —
which is a stronger filter than any timestamp and fails safe: zero calls means zero attributable
images. **Dropping the unattributable rows was rejected.** The totals are genuinely useful (977 MB
of build cache is worth seeing whoever made it), so the answer is a second heading rather than a
narrower filter, and the heading says the rows are not this session's and why.

[PITFALL: **"at command position" is a claim about a shell, and a regex over raw command text is not
reading a shell.** The very first live run of the docker cross-check counted
`rg -n "def sweep|docker|listener" harvest.py` as an invocation — an alternation inside a quoted
search pattern is a pipe followed by the word, by every rule the regex knows. A search for the word
is the single most likely way `docker` appears in a session that never ran it, so the false positive
lands exactly on the session the check exists to protect. Quoted spans are stripped before matching
and that command line is a test case.]

**The listener case, 2026-09-05.** Step 5's rule for a returning orphan turns on whether a process
is "reparented to `systemd --user` rather than held by a live session". The sweep printed the pid,
age and command line — everything except the parent — so the one fact the rule turns on was the one
fact the harvest had to go and get, and the run that hit the rule paid two extra `ps -o pid,ppid`
calls for it. Both answers changed the report: without the parent lookup "orphaned" would have been
an assumption, and the rule exists because that assumption was wrong once already; without the start
time the harvest would have reported another session's process as its own leftover, which is the
same misattribution as the docker case arriving through a different door.

Every process and listener row now carries the parent pid and command, an `orphaned` verdict, and
whether the process started after the harvested session's last transcript entry. **`orphaned` is
three-valued on purpose.** A parent missing from the listing is not evidence of an orphan, and a
sweep that guesses there would be inventing the fact it exists to supply — the same standard as "an
absent measurement must not read as a measured zero" elsewhere in this file. The first live run
separated two otherwise identical chrome debug listeners: one held by a live shell, one reparented
to `systemd --user`.

What neither plan claimed, and this section does: **prose is where a check's operative fact goes to
be re-derived by hand.** The orphan rule was written on 2026-09-05 and the very next harvest paid
for it in two manual calls; the parallel-sessions caveat was written for git in August and never
reached the two checks that needed it. That is the same argument as "a correction a script can
simply not make does not belong in prose at all", one step further out: a rule whose evidence the
tool does not print is a rule the next run re-derives, differently.

**The store-commit case, 2026-09-07, is the same question with the sign flipped — and it is the one
that shows what the other two got away with.** `filed`'s `store_commits` asked whether a commit
touched a path the transcript shows this session _writing_, and its docstring argued that
unattributed "is the direction that cannot make a false claim". For a deletion it makes exactly that
claim: `plans.py absorb --apply` moves a plan out of the store, so no `Write` or `Edit` call ever
names the store path, so a session's own removal commit is filed under somebody else's name — and a
pure deletion is the commonest way any session commits there. The incident and the fix are in
`SKILL.md` step 8 and in `store_commits`' own docstring; what belongs here is the pattern the three
cases make together.

**Conservative is a direction, not a safety property, and each site proved it in its own currency.**
Docker and the listener over-claimed: a row inside the window was called this session's. The store
check under-claimed: this session's own work was called a stranger's. Both are false statements
about ownership, and the second is worse in the one way the first never is, because the label
carries authority over what the harvest may then do — a row it does not own is reported, never
edited — so the harvest declined to correct its own filings while following the procedure exactly. A
check that fails safe in one direction has not been shown to fail safe; it has been shown to fail in
a direction nobody measured.

**The fix at every site was a second evidence source, never a tighter filter — and every added
source arrived with a failure of its own.** Docker gained "did this session invoke `docker` at all",
and its first run counted the word inside a quoted `rg` pattern, because a regex over command text
is not reading a shell. The store check gained argv, and its first run attributed a parallel
session's 00:18 and 00:20 commits to a command this session ran at 00:45, because both sessions
legitimately name the same plan file; the repair is that a command cannot have caused a commit that
already existed when it ran. **So the evidence sources are not interchangeable: argv needs an
ordering constraint that write paths never did, and a new source is not the old one with better
coverage.** The filed plan predicted the argv route would carry "no timestamp heuristic and no new
parallel-session risk" — wrong in the direction that would have shipped it unguarded, which is why
the prediction is recorded here rather than quietly dropped.

**The fourth site is the one that shows attribution has a floor (2026-09-02/08).** The correction
check — paths both unpushed now and published earlier in the session — is where this whole defect
was first found, and it is the only one of the four that could not be finished by attributing
better. It failed in three shapes, and narrowing killed two: a parallel session's commits landing in
`published` because `--since` means "authored recently", and a repo the harvesting session had never
written to at all. Intersecting with the session's own write paths removed both, and the check kept
its finding.

The third shape survived every filter, because it satisfies them honestly. Confirmed 2026-09-04: an
`ingesta` harvest flagged `AGENTS.md`, `tasks/seed_database.py` and `tests/unit/test_store.py` —
this session's own writes, in its own repo, genuinely committed on both sides of a push it genuinely
made. Every one was an _addition_ to what was published: a new paragraph, appended incident
recording, appended assertions. The remote was serving less, never serving wrong. The overlap being
computed is "touched before a push" and "touched after it", and on a long session that set is most
of the files it worked on.

**So the last move was to stop claiming rather than to narrow again.** Correction is a property of
what changed inside the file, and no intersection of path sets reaches it; the available narrowings
from here are diff-shaped tests — a later commit that only adds lines is not correcting — which is a
second mechanism guarding a line that was always meant to be a short list a human reads. The line
now says commits on both sides of a push this session made, which is exactly what it computes, and
names the two readings so the reader knows which judgement is theirs. That matters more here than at
the other three sites because `SKILL.md` routes this one into "needs action now": a wrong row in the
disk section costs a moment, and a wrong row here costs the section's credibility.

The pattern the four make together, which no single one of them shows: **a check whose label the
evidence cannot support has two repairs, and only one of them is always available.** Three of these
found a second evidence source. The fourth had none to find, and the repair was the label.

## Why the write set is stated positively, and why narrowing it cost nothing (2026-09-03/05)

The user's specification, close to verbatim: harvest _"should exclusively edit things in the repo
where the session is happening and, via plan docs, to the plans in the current session's and the
plans in the central store repo."_ Three destinations, and everything else out.

Two things the previous text still permitted are what the rule removes. Step 6's carve-out for the
skills repo now derives from **the session's own repo** rather than naming that repo as a special
case, so it reads the same from everywhere and stops looking like a licence. And step 2's routing of
cross-repo preferences to the always-loaded instructions file is out from any session not in the
repo that holds its fragment sources — the candidate is filed as a plan instead. The deployed copies
are what the rule is about; a session in the owning repo edits the sources as ordinary work, which
is what makes an edit ordinary rather than an exception.

**The narrowing cost nothing, which is the part worth keeping.** Harvest never needed to write
outside the session's repo: `plans.py new --for <repo>` plus `absorb` gives a filed change a real
trigger in the session that can act on it, which is strictly better than a commit in a tree nobody
asked it to touch. The test applied was the user's — _"we can look into doing less intrusive things
if it helps, unless the skill needs them"_ — and this is capability reduction the skill does not
need.

It converges with an outside reading, which is why it is recorded rather than assumed. A third-party
risk rating of this skill named three components of its concern: writes to always-loaded instruction
files, some autonomous local commits, and transcript mining with multi-repo inspection. **The first
two are exactly what this rule removes**; the third is what the skill is for and stays. The two
findings arrived independently, hours apart, and the narrowing is worth doing on its own merits —
the rating is a second reason, not the reason.

The rule is about **file writes and commits**. Killing an orphaned process the sweep found is
plainly wanted and is not an edit, so the write-set statement says so explicitly rather than leaving
the carve-out to be inferred.

## A stale `scripts/` can skip a check, not only reword an output (2026-09-03)

Step 0's stale-install branch worked — it caught the staleness and correctly did not fire the
re-read branch, because the commit predated session start. The prescribed remedy for the `scripts/`
half was one step short of what the case needed.

The session had run `plans.py list` several times against the **installed** copy. Diffing the two
scripts showed the change was a status-drift check moving from family scope only to **every** scope.
So every `list` that session ran had silently omitted a check the current code performs — **not a
reworded line, an answer never computed.** Re-running from the checkout returned no drift, so
nothing was actually missed; the point is that a note would have left that unknown.

Hence the sentence step 0 now carries: **read the diff before deciding a note is enough.** A change
that reworks output is a note; a change that adds or widens a check means the earlier call answered
a question the current code would answer differently, and the remedy is to re-run that command from
the checkout. A `diff -u` on one script is cheap, and the harvest is already positioned to run it.

The distinction matters because the neighbouring "self-update mechanics" passage already said the
stronger thing — call the checkout's copy for the rest of the run, or note which results predate the
re-install — but it is scoped to **this session having edited the script itself**, and its
confirming example is a renamed output string. Step 0's branch covers _someone else's_ commit, which
is the one a harvest actually reaches on a machine running parallel sessions.

[DECISION: **prose, not a classifier.** A heuristic looking for added `_print_`-shaped checks would
have caught this one case and reported its own silence on every other, and a `diff -u` on one script
is cheaper than the false confidence. The confirming instance is deliberately the benign one — the
re-run came back clean — because an example where nothing was wrong is what stops the rule reading
as alarmism.]

## Why "the invocation asked for something the skill lacks" is a self-update trigger (2026-08-28)

The original two triggers both assumed the skill did something and it went wrong — an ambiguous
routing, or a correction. They missed the case where the skill is simply _missing a capability_ and
the user supplies it inline: "make sure you also check the running shells / git state / next steps,
not sure if the skill does that today."

That phrasing is a specification, and it is uniquely easy to drop, because following it makes the
current run go _well_. Success is exactly what suppresses the instinct to write anything down. Every
live-state check in step 5 arrived this way, produced the run's best findings, and was still nearly
lost — the fold-back happened only because the user afterwards asked whether the skill had been
updated. By then the signal had already been missed once.

Hence the ordering requirement: fold back _before_ the final report, and name the destination in it.
A skill whose entire subject is "what would be lost when this session ends" has no business losing
its own lesson.

## Why improvement is a standing step, not only a friction response (2026-08-28)

Reacting to friction is not enough while a skill is young and actively dogfooded. Friction triggers
fire only when something visibly goes _wrong_; they are silent on the more common case where the run
succeeds and the procedure is nonetheless mis-aimed — a step that produced nothing, a step skipped
as inapplicable that was merely written too narrowly, or a finding that arrived from outside any
step at all. That last one is the trap: the finding still got made, so nothing feels missed, and the
fact that no step would have produced it goes unrecorded.

The author's instruction was explicit — "it's essential we keep catching the issues and fixing them
right away as I dogfood the skill" — so the check is now unconditional and the default is to edit
the source immediately. A deferred skill fix is a skill fix that does not happen: the context that
justified it is exactly what the next compaction removes. The explicit "no skill changes needed this
run" line exists so the check leaves evidence either way; without it, silence is ambiguous between
"checked, nothing found" and "never checked".

Steps 6 and 7 sit ahead of the report for the same reason, resolving an ordering contradiction the
previous revision introduced: the friction step said "do the fold-back before the final report"
while being numbered after it.

## Why the skill commits its own edits but never pushes them (2026-08-28)

The earlier wording — "tell the user it's worth a commit, don't commit it unasked" — was written to
be cautious and had the opposite effect: it inserted an approval pause exactly where the fix is most
likely to be abandoned, mid-run, with the report still unwritten. Committing locally is reversible
(`git reset --soft HEAD~1`), reviewable as a diff, and reaches nobody, so the caution bought nothing
real.

Pushing and re-installing is where the line belongs, because that is the step that changes what
other sessions and machines load. The installer clones from the remote, so a committed-but-unpushed
edit takes effect nowhere — not even in another project on the same machine, whose
`~/.agents/skills/` copy silently goes stale against the source.

Worth recording alongside: on this machine `Bash(git commit:*)` and `Bash(git push:*)` are both
allowlisted (`~/.claude/settings.json`), so neither ever prompts, in any permission mode. When an
unasked commit happened during this session the natural hypothesis was that a complex command line
(a `cd … && git commit -F - <<'MSG'` heredoc) had slipped past the classifier; checking showed
otherwise — the chain splits per subcommand and `git commit -F -` matches the allow rule cleanly.
There was no guard to evade. That is deliberate, per `~/.agents/AGENTS.md`'s "Proposing an
enforcement mechanism for agent behavior", and it means the absence of a prompt carries no
information about whether an action was wanted.

## What the step-5 checks owed a reader, and what measuring them cost the plans (2026-09-08)

Nine plans retired together, filed over five days by six different sessions across four repos. They
read as nine defects and they are one, and the one is the step-5 counterpart of "Why step 0's own
instruments kept reporting clean" above: **a check has to say what it did not measure, and every one
of these was a check that answered instead.**

The instances, in the order a reader meets them in a sweep:

- A section that **vanished** when its input was missing, rather than saying it was skipped — not
  empty, absent, in a report whose every other section printed normally.
- A definite `0` for a set that was never established, which is a measured zero's twin.
- A repo set that silently narrowed to the working directory, so one repo was reported where the
  same session's resolved run covered three.
- A path check that read every file rather than the ones it had always said it read, producing ten
  false positives in one run.
- Three separate checks blind at the same seam — the tool call — each reporting a confident number
  about a session that had done the work inside a script.
- A green-claim count with no vocabulary for CI, reporting `0` to a session that had said CI was
  green six times.
- A status field trusted as fact about work, when the code had landed and nobody had bumped it.
- A machine-only view of what a push leaves behind, with nothing asking what it **creates**
  elsewhere.

**The fix is the same sentence in every case and it is not "be more accurate".** Each check keeps
its blind spot; what changed is that the blind spot is printed next to the number. `none` and
`skipped` are now different strings, the seam is a shared constant named on both sections that share
it, the CI count is separate from the gate count rather than folded in, and the two prompts that
cannot be verdicts say their own measured false-positive rate on the row. A reader who learns a
limit once for one row will still read the next row as complete, which is why the limit lives in the
output and not only in this file.

### The measurements overturned three of the nine plans' own recommendations

Worth recording separately, because it is a fact about the method rather than about the sweep, and
because in each case the plan's recommendation was the reasonable one to reach for.

- **Deleting the subject-free alternation from the green-claim matcher** was proposed as the cheaper
  version of narrowing it. Over 1,201 transcripts it matches 303 sentences, of which a gate-shaped
  subject keeps 158 — real claims no other alternation reaches. Deletion would have traded an
  over-count for a silent under-count.
- **A `list` hint for plans whose code has landed** was to be built if the shape proved common. It
  is common — 43% of 167 open plans name a source file that moved after them — and that is exactly
  why the hint is worthless: a signal firing on nearly half the corpus is a property, not a finding.
  It became a sweep prompt with its rate printed, which is the honest form of the same information.
- **A Bash-command scan for files written outside every repo** was the obvious coverage fix, and it
  would not have caught the instance that prompted the plan, whose destination was computed inside
  the task and appeared on no command line. Buying coverage that misses the motivating example is
  how a check comes to look more complete than it is.

**The pattern is that a plan's recommendation is written from one incident and the corpus knows
about the rest of them.** Two of the three plans had said so themselves, in an open question naming
the measurement that would settle it — and in both cases the measurement was cheap, an afternoon's
grep over transcripts already on disk. So the rule this leaves is narrow and practical: when a plan
proposes a pattern change and names the corpus that would test it, run that first, because the
result decides the design rather than confirming it.

## Why the harvest stopped carrying the deploy sequence and editing others' store plans (2026-09-13)

The same test as the write-set narrowing above — _"doing less intrusive things if it helps, unless
the skill needs them"_ — applied a second time, and prompted the same way. After a day of pushes,
the public Socket rating of this skill returned to `critical`, on one alert against `SKILL.md`,
labelled LOW at 88% confidence and 53% severity:

> SUSPICIOUS. The skill's footprint mostly matches its stated purpose, but it is unusually powerful
> for a 'harvest' helper: it reads broad local state, can influence durable files across plan
> stores, and includes transitive skill install/reinstall guidance.

Each of the three was tested against what the skill needs, and the answers differ:

- **Broad local reads are the skill** — transcripts, processes, git state across the repos a session
  touched — and they stay, disclosed where they already were.
- **Install and re-install guidance is not this skill's job.** `skill-authoring-taudelta`'s
  description names the deploy sequence as its own, and its body already carried every piece harvest
  repeated: the push being necessary but not sufficient, the default branch, the linked worktree,
  the install commands. Two skills owning one procedure is the trigger contention this repo's
  instructions tell every author to design out. Step 0 now reports which of the four install states
  applies and whose move it is; the moves themselves are `skill-authoring-taudelta`'s. The one fact
  that was only here, reloading a skill in the session that changed it, moved there as its step 8.
- **Editing a plan somebody else filed for a different repo was not needed either.** It was how step
  2 put evidence into an already-owned plan. Filing the evidence for that repo as a new plan naming
  its owner reaches the same end through `absorb`, which pairs the two for the owning repo's session
  to merge — shown the same day, when a `repo-tasks` session filed a second occurrence that way and
  it was merged into its owner in one commit. It also retires a race: an in-place edit in the shared
  store could be absorbed between the edit and the commit. Correcting a plan this session itself
  wrote stays, because nothing else can do it, and so does adding to the session repo's own plans, a
  store-routed repo's included, because that is ordinary work in the repo the session is in.

**What was not done is recorded because it would have been easy.** The description is 1021 of 1024
characters and does not name every capability, and it was not rewritten here, since a description
change moves triggering and has to be measured first. Nor was anything renamed or split to read as
less alarming: the remaining footprint is what the skill does, and the disclosure section says so.
The install guidance was 30 matching lines in the version that passed on 2026-09-07 and 34 in the
one flagged, while the file grew from 1,117 to 1,355 lines. So this is a judge reading a larger
file, not one sentence that tipped it, and whether the next scan passes is not something this change
can promise.

## Why the skill was split (2026-12-10)

`SKILL.md` had reached about 1,350 lines, some 40,000 tokens loaded at the end of a session, when
the context is already at its largest and most expensive. It did four jobs: capturing what was
learned, checking live state, auditing the session's rule adherence, and improving itself. The user:
"obviously it grew to do too many things, it's good to split and automate as much as possible".

- `SKILL.md` keeps what every run needs. Each step's text moved **unchanged** into a reference read
  at that step, the shape `plan-conveyor` measured before adopting it.
- The adherence audit and the self-improvement step run on request or on friction, not every time.
  Improving on every run was the loop that grew the file.
- Capturing is lighter because plans and notes are meant to be written while the work happens, so a
  harvest checks them rather than reconstructs them.

Not measured: whether an agent opens a reference when it needs one in this skill. `plan-conveyor`
has a behaviour tier that showed it does there; this skill has none. The first runs are the test.

## The checkpoint, and why it reads events (2026-12-23)

The user, on a day of unattended work: "we should loop session harvest into what we do here [...]
keep improving it to keep the plan conveyor well updated"; "it's important that we keep conveyor
plans constantly updated to survive auto compaction while i'm away, and to not fall behind on
related plans".

That day eight agents had checked every plan of one repo against its code: 148 of 193 needed a
correction and 69 had a wrong status, an answer key for any cheap check. Run on the plans as they
were that morning, and again on the corrected ones:

| **Check**                                    | **Of the wrong statuses it finds** | **Still fires once corrected** |
| -------------------------------------------- | ---------------------------------- | ------------------------------ |
| **`checkpoint.py`, all five reasons**        | 96% (113 plans listed, 103 right)  | 10                             |
| **`plans.py drift`** (`Plan:` trailers only) | 1% (18 listed, 11 right)           | 17                             |

**The rejected version looked at the text alone**: a named file that does not exist, a merged
branch, the words "nothing is built". It found nearly as much and went on firing on 63, 26 and 30
corrected plans, because a plan rightly mentions its own history. So every reason but the status is
an event later than the plan's last commit. That is also the difference from the earlier finding
that 43% of open plans name a file that moved: here the list is short once the plans have been
corrected, and stays so.

One repo and one day, and three plans in four were wrong, so a flag thrown at random was right 77%
of the time. What it cannot see is work that moved to another plan: 3 of the 69.

**What step 3 asks for by name** comes from eight automatic compactions read by hand the same day,
162 details in all. The summary kept every one of the user's 22 statements, but 71% of the promises,
64% of the failed attempts, 61% of the decisions and 55% of the findings. The harm seen afterwards
was small: 7 cases, each a cheap mistake made again.

**Passing mentions are shown, not hidden** (2026-12-23, evening). The first 11 plans listed in real
use only mentioned the changed file. Rules that would have hidden them (named twice, a tenth or a
quarter of the file changed, two files) were scored on the answer key: each dropped 10 to 33 plans,
and seven in ten or more of those did need a correction. So the list keeps them, apart, with the
plan's line, the commit and the number of lines changed, which is what decided each of the 11.
