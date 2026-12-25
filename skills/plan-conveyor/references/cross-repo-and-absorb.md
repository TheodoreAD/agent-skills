# Work for another repo, and absorbing what was filed here

Read when the moment in the title arrives; SKILL.md keeps the rules for every turn.

## Contents

- [Something that belongs to a repo you are not in](#something-that-belongs-to-a-repo-you-are-not-in)
- [Plans that arrive from another repo](#plans-that-arrive-from-another-repo)

## Something that belongs to a repo you are not in

**Work that belongs to another repo is filed as a plan for that repo, not performed** — a plan file
least of all, but the rule is about the work, not about the file type. Parallel sessions on one
machine share that tree, so anything appearing there under a session already working in it is the
failure this rule exists to prevent, and a commit across repos is one nobody in that repo asked for.

**The rule being stated about plan files is how sessions walk past it.** A session reads it, uses
`--for` correctly, concludes it has complied, and then edits that repo's source anyway — because the
thing being written was not a plan. Confirmed live 2026-08-29: a session did exactly that within the
hour, proposing as its recommended option to edit two files in another repo and run that repo's
deploy task. An edit is arguably the worse case: a stray plan file is inert and obvious, while an
edit to a file that repo's session is holding is a real conflict.

The escape hatch is narrow, and worth quoting rather than paraphrasing — it is "unless it's a very
complex process that requires a lot of back and forth to fix". That is **not** "unless it is small":
a one-line fragment edit is exactly the case that feels too small to file and is not. It is about a
change that cannot be described faster than it can be done jointly, and that one wants its own
session in the owning repo rather than a relay.

**What happens next depends on whether your own work needs the change.** If it does, or the user
asked for it, get a session in that repo to take the plan up now: reuse or start one, where the
machine has a way to (the `parallel-agents-taudelta` skill for Claude Code), and go on with what
does not wait. "I filed a plan for `<repo>` and started a session there with it" is the report; "I
filed a plan for a repo I can't touch" and stopping is the one the user asked to be rid of on
2026-12-25. An idea or a bug found in passing stays filed. Where no session can be started, say what
waits and for whom.

**The user can still ask for an edit in another repo**, and then it is made, by that repo's rules.
It takes their own request; an agent does not propose it.

Reading another repo stays fine, and is how a filed plan gets written accurately enough to act on.
The prohibition is on writing.

For plan files the script enforces it rather than trusting anyone to remember: `new` **refuses** to
create a plan in a repo other than the one the session is in, and names `--for` in the error.
Commands that act on files which already exist — `graduate`, and anything reached by `--path` —
**warn** instead, because those have legitimate uses; when you see that warning, prefer doing the
work from a session inside that repo, and if you continue, tell the user exactly what landed where.

**The guard is anchored to the repo the session started in, not to the working directory**, because
cwd is unreliable in both directions — a reset and a persisted `cd` were both observed inside one
session, 2026-08-29. A guard comparing cwd against cwd cannot fire when cwd drifts, since both sides
move together; an anchor gives the comparison two independent sides.

Three tiers, most trustworthy first. **Nothing here is Claude-only except tier 2**, and no tier is
required for the skill to work:

| tier | signal                                                    | when it applies                   |
| ---- | --------------------------------------------------------- | --------------------------------- |
| 1    | `$PLAN_CONVEYOR_SESSION_REPO`                             | **any harness**, if it exports it |
| 2    | `$CLAUDE_CODE_SESSION_ID` → the session's transcript path | Claude Code, no setup needed      |
| 3    | cwd                                                       | fallback; cannot detect drift     |

**On a harness that is not Claude Code, export `PLAN_CONVEYOR_SESSION_REPO` at session start** —
`export PLAN_CONVEYOR_SESSION_REPO="$(git rev-parse --show-toplevel)"` — and the guard is exactly as
strong as it is under Claude Code. Without it everything still works; the guard just degrades to
tier 3 and stops catching a drifted directory. `doctor` reports which tier is in use and lists the
fallback as a problem, so nobody is in the weak tier without being told.

Two habits that hold at every tier:

- **Read the `repo:` line every create prints.** It names the repo the plan just became the property
  of, derived from where the file was written rather than from any comparison, so it is true
  regardless of what cwd or the anchor did.
- **Never `cd` into another repo without asking the user first**, and after any cross-repo command
  treat cwd as unknown until a call re-establishes it. The anchor makes a stray `cd` survivable, not
  free — everything else in a session still runs relative to cwd.

```shell
python3 <path> new <topic> --for github.com-personal/<repo>   # or an absolute path
```

It writes into that repo's store mirror, outside every working tree, whatever that repo's route
says. Nothing in the target changes. The session working there sees it — `list` at repo scope reads
the store mirror regardless of route — and absorbs it on its own schedule with
`move <file> --to repo`, committing only to its own repo.

**The same mirror serves this repo when its own tree is busy.** When a plan belongs to the repo you
are in but another session is writing that working tree, `new <topic> --to store` puts it in this
repo's store mirror instead, and `absorb` offers it here later. `--for` on your own repo is refused,
and `--unscoped` is the wrong fallback: the unscoped area is where `absorb` never looks. Confirmed
2026-09-13: a plan filed unscoped for that reason sat unoffered for three hours, until a harvest
noticed `new` takes `--to` and moved it.

No frontmatter marks these. For a repo that keeps its own plans, a file in its store mirror is **in
transit** by definition; for a repo routed to the store, the same file is at its permanent home.
Route plus location already says it, so there is nothing to set and nothing to drift.

**If the store has uncommitted changes, add a new plan rather than editing an existing one**, and
reference the plan it relates to. Another session may be holding that file; a new file cannot
conflict, while an edit to a held file is the one loss that is not recoverable. Check with
`git -C <store> status --porcelain` — **against the store this write targets**, which the create
command names for you. Checking the other tier answers a question about a different repository.

The check works because both tiers are real git repositories. That is why the sensitive roots are a
second repository rather than entries in the shareable one's `.gitignore`: verified 2026-08-29, a
write to a gitignored path does not appear in `git status --porcelain` at all, so this check would
report clean about the tier it cannot see — worse than having no check, because the answer is
trusted.

**Commit a store plan the moment it is written, never at the end of a session.** Every minute the
store is dirty is a minute another session must fall back to adding a file it would rather have
edited, so the rule above and this one are the same rule from two ends: the fallback is cheap
because dirty windows are short, and dirty windows are short because nobody sits on an uncommitted
plan. `new` produces an empty skeleton, so the moment to commit is after the content is written, not
at creation.

```shell
python3 <path> commit <the plan> -m "<repo>: <what it is>"
```

**Use the command rather than `git add && git commit`, because the store is one working tree with
one index and every session on the machine writes to it.** `commit` builds the commit from `HEAD`
plus the files you name, through a private index, so a parallel session's staged work can neither
ride along under your message nor be disturbed by your commit. Measured 2026-08-29, before it
existed: a `git add` was swept into another session's commit twice in one sitting, each time
reporting `nothing added to commit` — which reads exactly like the add failed, when in fact it had
succeeded and someone else's commit had already taken it. The content was never wrong; the message
described a different change than the diff it carried, and `git log -- <path>` was the only way to
find out where the file actually landed.

Doing it by hand was the single most repeated shape on this machine — **142 calls across 23
sessions**, measured 2026-09-01 — which is what earned it a command rather than a longer sentence.

**Name every file of one logical change in one call; an absorption is one commit, not N.** The
command took a single file until 2026-09-09, and four sessions met the cost: two reasoned their way
to `git -C <store> commit -- <dir>` — correctly, since a pathspec commit does not ship the index —
one paid it as two commits with two messages for one absorption, and one hit the plural at seven,
after five sessions in three repos had filed into the same queue. Each deviation was stated in full
in its own commit message, so this is evidence about the wording rather than about those sessions: a
rule that gives a **mechanism** can be argued around by anyone who accepts the mechanism. Naming
several paths is that same private index with a loop, so there is nothing left to argue with.

`-m` is required once you name more than one, because the generated message names a single plan's
topic and no default describes a set. There is deliberately **no whole-directory form**: a directory
argument makes it easy to sweep a file this session never touched, and the store has held another
session's staged deletions in a second mirror at exactly the moment one of these commits was made —
a `<dir>` argument was correct there by one directory level, and nothing in the command would have
said so.

**If a path you name has vanished, the command says whether `absorb` took it.** A store plan you
edited can be absorbed by another session between your edit and your commit, and the commit then
carries a pure deletion under a message announcing an addition. Confirmed 2026-09-04, following the
already-owned rule in `session-harvest` step 2: 76 deletions, 0 insertions, and eight minutes of
reading the target repo to establish the content had survived — which it had, absorbed whole. The
note names the destination and the commit that added it, and it prints only when a destination
actually resolves, so an ordinary retirement is not told its plan was absorbed.

[PITFALL: **`Edit` catches this a step earlier and `Write` does not, which is the tool rather than
the convention.** An `Edit` against an absorbed path fails loudly with `File does not exist`; a
`Write` to that same path recreates the file, and the commit then records a **resurrection** under a
message written for an append — a plan back in the store that a session already took, which `absorb`
will offer again. Confirmed 2026-09-05, from the harmless side: a session extending a plan it had
filed earlier in the run found the store path gone and learned it from `Edit`. So reach for `Edit`
when adding to a store plan somebody else may be absorbing, and read a failure as news rather than
as something to route around with `Write`.]

**Pushing is a separate, gated step, and only the shareable tier has anywhere to push to.** Scan
before pushing and push only on a clean result — `--mode outgoing` on what the push would publish,
which `push` and `sync` run themselves, and `--mode history` before the store's very first push,
since that is what a push actually ships and the last moment a hit is an edit rather than a purge
decision. The tier boundary keeps whole client roots off the remote, but a client's name inside a
personal repo's plan or an unscoped idea is exactly what it cannot catch. The sensitive tier has no
remote, so there is nothing to push.

### Absorbing what was filed for this repo

**On your first plan-conveyor call in a session, run `absorb` before anything else:**

```shell
python3 <path> absorb            # report only — silent when nothing is waiting and nothing is owed
python3 <path> absorb --apply    # move them into this repo's plans/
```

[PITFALL: **in a repo whose plans live in the store, there is nothing for `absorb` to absorb, and
the call is still the right first one.** The mirror _is_ that repo's permanent home, so nothing is
ever in transit — but this is the one command that carries the retirement prompt, and a store-held
plan goes terminal like any other. On a machine where every repo is store-routed, which is the
normal shape of a corporate one, that prompt and the arrivals below are all it ever prints. The
command is named for the other case; read a silent run as "nothing is owed here", not as a command
that did not apply.]

**A filing still uncommitted in the store is not offered**: its author may still be writing it. It
is listed as "not offered", and the next `absorb` takes it once it is committed. Added 2026-11-29,
after `--apply` took a parallel session's empty skeleton and that session then committed the real
plan to the store path.

**In a store-routed repo, `absorb` also announces what other repos' sessions filed for it**: store
plans whose `source_repo` names another repo, and which only their filing commit has touched. They
are already where they belong, so there is nothing to move. Read each one, and the first committed
edit to it (a `set-status`, a note, a fold-in) stops it being reported. Added 2026-11-29, after a
correction filed for a store-routed repo sat unread through two `absorb` runs 17 days apart.

It is silent when the store holds nothing for this repo and nothing is owed retirement, so it costs
nothing on the sessions where it does not apply.

**What it prints is taken in at the end of a batch, by the session that merges and pushes, without
asking.** It runs `absorb --apply` in the main checkout, and its report names the plans it took.
Then the repo's quality gate, and **two** commits: this repo for the additions, the store for the
removals. `--apply` prints the store's commit with its paths filled in; run it with your message
rather than assembling the paths, and note that `commit` resolves a path where it points and never
by basename — a store-relative path committed an absorption's removal as an empty commit in the
wrong repo until 2026-09-13. Then carry on with whatever the session was for.

**A session in a worktree takes only the plan it was started for**: `absorb --apply --only <file>`,
then the gate and the two commits as above. What it takes leaves the store at once and reaches the
default branch only with its merge, so anything else it took would be out of sight until then. Nor
does it raise the retirement prompt below: nobody is there to answer.

Until 2026-12-25 the set was put to the user first. In 23 such offers no refusal is on record, and
since most sessions are started by another one, and could not ask, 45 of the 75 plans filed after
2026-12-09 still lay in the store.

Once per session, not once per command. The script is stateless and cannot tell a first call from a
fifth; you can, so the rule lives here. `list` also prints a one-line footer when plans are waiting,
for a session that skipped it.

**Committing to both repositories here is not the cross-repo commit this section forbids.** You are
the session working in this repo: the additions go to your own tree, and the store only loses the
file you just took. What is forbidden is writing into a tree that is not yours — and
`absorb --apply` enforces exactly that, refusing when the target is not the repo your session
belongs to. Reporting for another repo (`absorb --path <other>`, no `--apply`) is a harmless
question and stays allowed.

**A name collision is a merge, not a rename.** `absorb` refuses when a filed plan's name already
exists in `plans/`, exits non-zero, and destroys neither copy — two plans sharing a name means both
cover the topic, and that is the moment to combine them by hand.

**Absorption is where a dirty-store split gets reconciled — and `absorb` can only tell you a
reference exists, never why.** When a harvest found the store dirty it added a new plan referencing
an existing one rather than editing a file another session might have been holding; those two halves
want merging. But **the common case for one plan citing another is simply that they are related**,
and several say so outright — "filed alongside it", "this is a new concern rather than an addition
to that one", "not re-raised here". So `absorb` prints `references …` beside each pair and the
judgement is yours: read both, then merge only when they are two halves of one topic.

Measured across two absorptions, 2026-08-29 and 2026-08-30: seven of twelve pairings were deliberate
separations. The failure is asymmetric, which is why the report states no cause — a missed genuine
split costs one duplicated topic that someone notices later, while a wrongly-merged pair destroys a
separation someone reasoned about in writing, and the reasoning goes with it. **Nothing re-surfaces
a genuine pair after absorption**, because the pairing lives in prose, so a real split skipped here
is one nobody is reminded of again.

**Read the incoming titles as a set, and ask whether any two are one subject** — because name
equality is the only collision anything detects, and two plans on the same subject with different
names are invisible to all of it. That is the shape that actually occurs here: parallel sessions
pick their own descriptive filenames, so the ordinary act of naming a plan well defeats the check.

Confirmed 2026-09-03, and the pair is a good one because neither plan was wrong. One was filed into
the store about what a skill declares regarding its config and mutations; the other was committed in
the target repo within hours, by a parallel session, about where a skill may put things at all — XDG
config versus data versus state, and the two store env vars. They compose rather than duplicate, and
the dependency runs one way: **a disclosure names locations, so its format cannot be settled before
the locations are.** A session absorbing the first without the second would have designed the
disclosure format against locations that were about to change. `absorb` reported neither fact,
because the two did not cite each other — neither author knew the other existed.

[PITFALL: **the collision is least visible exactly when it is most likely.** Two sessions converge
on one subject because the user raised it with both, in the same period — which is also when neither
can see the other's filename, since the other plan may not exist yet at filing time. The mechanism
that would catch it (citation) needs knowledge the authors cannot have, and the mechanism that does
run (name equality) is defeated by choosing a descriptive filename.]

[DECISION: **a prompt to think, not a detector.** Settled 2026-09-09, after weighing both. Filename
word overlap is crude — the 2026-09-03 pair shares only "skills". Frontmatter is no help: neither
carried a topic field, and adding one is a new thing to maintain and get wrong. **A weak detector
that is trusted is worse than a prompt to think**, because it converts "I should look" into "the
tool would have told me" — and this section's whole argument is already that a wrongly-merged pair
destroys a separation someone reasoned about in writing. The same reasoning refuses putting the
check on the _filing_ session instead: it only helps when the other plan already exists, and these
two were hours apart, so it would have caught one direction and not the other.]

**The same gap exists inside one repo's own `plans/`** — nothing stops two sessions opening two
plans on one subject there either, and `list` groups by status rather than by topic, so a reader
scanning it sees them apart. Only the store case has been observed; the in-repo case is the same
mechanism with no store involved, and the same prompt covers it whenever you are reading the list as
a list.

When it _is_ a merge, four rules, each derived at the point of needing it:

- **Keep the name that describes the merged subject**, not one case of it. "The earlier filename" is
  undefined when both plans share a date, which is the common case.
- **A correction is merged in place, not appended** — otherwise the wrong argument stands above the
  right one and the reader has to arbitrate.
- **Name the merged-away file** in the surviving plan, or `archive` cannot find it: the deleted plan
  is in git, and that line is the only thing pointing at the name to search for.
- **A cluster member already implemented is marked done, not carried**, so the merge does not queue
  edits that already exist.

A cited filename that resolves to no actual file is not a pair — plans legitimately reference
retired and foreign plans in prose, and only a name matching a real file on either side counts.

Absorption applies only to a repo that keeps its own plans. For a repo routed to the store, the
mirror **is** the permanent home and nothing is ever in transit.

### The retirement prompt `absorb` also carries

`plans/` is defined as a working set that empties out, and until 2026-09-02 **nothing ever asked
anyone to empty it**. The convention was never missing the mechanism — a five-step procedure, a
deletion gate, an inbound-reference check, `archive` to read a retired plan back — it was missing a
trigger. Measured 2026-08-29, machine-wide: **nine terminal plans across five repos**, two of them
reaching that status the same day, so the backlog grew faster than it drained while `list`'s footer
printed throughout. One of the nine was not merely unretired but stalled mid-procedure.

So `absorb` says it, in two groups that are two different requests:

- **`STALLED mid-retirement`** — the plan carries a `## Migrated to` section, so step 4 is done and
  steps 5–6 never ran. Cheapest to finish and likeliest to be lost, since nothing else distinguishes
  it from a plan nobody has started. Raised **whatever its age**. Finish these first.
- **awaiting retirement** — terminal for `RETIREMENT_PROMPT_AFTER_DAYS` (3) or more, oldest first,
  at most five rows before the rest collapse to a count.

**Put it to the user as one question, with the cost in it, and make "not now" a real answer.**
Retirement is a judgement procedure, not a command: triage the content by lifecycle, find a home for
the rationale, write `## Migrated to`, fix inbound references, delete. So the prompt is an offer to
spend a chunk of the current session on something the user did not come here for. "Retiring these
two will take most of a session" is a different question from "shall I tidy up?", and only the first
one can be answered honestly. A stalled plan is minutes, and asking about it in the same breath as
an unstarted one loses that.

Three settled choices, each of which was an open question:

- **The throttle is age, and age is chosen because it needs no state.** A marker file recording what
  was asked and when would be a second lifecycle store with no retirement of its own — the objection
  this convention already makes to parking anything outside `plans/`. Three days rather than one so
  a plan landed on a Friday does not nag on the Saturday. **The throttle is about nagging, not
  readiness** — it governs when a plan is raised for _somebody else_ to pick up, and says nothing
  about the session that landed it, which retires it the same day per the rule above.
- **Three surfaces, three distinct triggers, no split ownership.** `absorb` speaks for the _aged_
  backlog at the top of a session. `session-harvest` already reports plans _this session_ made
  terminal, under "decisions waiting" — and it has to, because `absorb` runs before this session has
  landed anything. `list` keeps its passive one-line footer for a session already reading plan
  state. Each answers a question the other two cannot see.
- **The prompt trusts nothing but the status field it reads, and that is a known limit.** A plan
  whose status was hand-edited past the gate looks identical here — which is why "`status:` and
  `updated:` are `set-status`' output" is a rule at the top of this file rather than a note.

**This does not propose retiring a backlog that already exists.** That is real work needing real
sessions and should be scheduled deliberately; folding it into the change that adds the prompt would
make the prompt's first run its worst.

## Plans that arrive from another repo

`new --for` writes four more fields and an `## Evidence` section — the inbound mirror of
`depends_on`, for the case where the plan is read in one repo and the thing that produced it
happened in another:

```yaml
source_repo: <the repo you were in> # filled in for you, from where the session was
source_session: 8f3c….jsonl # filled in under Claude Code; elsewhere, the transcript's filename
source_moment: 2026-08-22T16:50:15Z # plus a distinctive quoted phrase in the body
source_plan: plans/2026-08-22-why-this.md # the filing repo's plan that owns this decision
```

**The point is that a triage session can re-read the original turns instead of trusting a summary.**
Record a timestamp **and** a quoted phrase — either alone can miss in a multi-megabyte transcript —
and note that a cited transcript only survives while the harness keeps it (30 days by default), so a
capture worth acting on is worth acting on soon.

**`source_plan` answers a different question from the other three: they point at the evidence, it
points at whoever still owns the decision.** Fill it in when the plan **proposes** something, and
leave it blank when the plan **reports a fact** — a blank is a real answer and means there is nobody
to check with. A filed plan is a snapshot, and the filing repo can change its mind after it has been
absorbed. Confirmed 2026-09-04: a repo filed a placement decision on its own reasoning, the user
overturned it there the same day, and the absorbing session implemented the superseded version
faithfully, wrote the beaten argument into a shipped docstring and a `contributing/` page, retired
the plan and pushed. Nobody made a mistake — the filing session recorded the correction where it
belonged and could not write into the other repo, and the absorbing session implemented exactly what
it was handed. What was missing was a named place to look.

So: **when a plan you are absorbing proposes rather than reports, read its `source_plan` before
implementing.** `absorb` prints these under `decision owned elsewhere` so the prompt arrives at the
moment of use. A named plan that no longer exists is not a dead end — the filing repo retires plans
by deleting them, and `plans.py archive --file <name>` reads one back out of its own retirement
commit.

[DECISION: **one field and one prompt, deliberately, with no watcher and no staleness scan.**
Settled 2026-09-09. The corpus of filed plans is small and this failure needed a same-day reversal
by the user of a decision the filing session had itself proposed — rare, and it cost about an hour
to recover, so a mechanism firing on every filed plan would be a poor trade. What was missing was
never that looking is expensive, only that nobody knew there was somewhere to look. It fails safe in
both directions: an absent field, an unfilled one and a retired target all read as "no further
information", which is exactly the state before this existed.]

**A plan carrying `source_repo` is not done until its `## Verification` names the original repro**,
checked in the repo where it happened and after the fix is installed there. A fix verified only
where it was written has not been tested against the case that produced it.

[PITFALL: **the template asks because judgement does not.** Filling these in is the whole value and
it is exactly what gets skipped. Measured twice: 2026-08-23, a session captured this kind of
friction unprompted and correctly, then paraphrased the incident instead of citing it — by an agent
that had every reason to do better. 2026-09-01, the session _reading the plan that describes that
failure_ filed a cross-repo plan and paraphrased it too. Two for two, which is why the fields are
emitted as blanks in the file rather than described in a skill someone might not open.]

[PITFALL: **in a background job the job id is not the session id, and only the transcript's id is a
`source_session`.** Confirmed 2026-09-27: a job session typed the id from its task-output paths into
two plans, and it named no transcript. So `new --for` now fills the field itself when Claude Code
exports `$CLAUDE_CODE_SESSION_ID` and a transcript by that name exists; on any other harness it is
still yours to type, and the filename under the harness's transcript directory is the value.]
