# Steps 8 and 9: the report and the next-session prompt

Read when SKILL.md's steps 8 and 9 sends you here.

## Contents

-
  8. Harvest report
-
  9. The next-session prompt

### 8. Harvest report

Last. **Bullets throughout, indented into groups — never prose paragraphs.** A harvest report is
scanned, not read, and an indented list is what survives scanning.

**A second harvest in one session re-runs the whole sweep and reports only the delta.** Those pull
in opposite directions and both are right: step 5 has to run again because live state moves between
the two — confirmed 2026-08-30, twenty minutes apart, a parallel session had committed to the store
in the gap and only the re-run saw it — while re-listing the findings the user read twenty minutes
ago buries the two lines that are new. Say what changed since the last report and name the earlier
one, rather than restating it.

**And it corrects what the first one _filed_ before writing that delta, which matters more than the
delta does.** The report is the cheap half: the user has read it and it dies with the terminal. The
plans the first harvest wrote outlive the session, and nobody re-derives a number that is already in
a file. A measurement filed mid-session is a **prefix** of the session, and a prefix of a session
whose phases differ is not a smaller version of the whole. Confirmed 2026-09-07, two harvests of one
session 2h40m apart: the first filed an adherence row reading
`n=211 chain=36% head/tail=20% sed-n=0%(1)`, and the same session at the second boundary measured
`n=306 chain=44% head/tail=27% sed-n=2%(7)` — every rate moved the wrong way, because the last third
was a different kind of work (reading five sibling repos' configs) and chained and `sed -n`'d far
more than the phase before it. Ordinary, and it will recur. Nothing prompted the correction: the
second harvest happened to remember it had filed the row, and had the user asked for one harvest
instead of two, the corpus would have taken the prefix as the session's row.

**`python3 $H filed --until <the boundary>` is what replaces the remembering, and it runs on every
harvest rather than only a second one.** It counts this session's own step-0 `boundary` calls, so
"this is harvest #2" is read rather than recalled; lists the plan files this session wrote, each
with the number-bearing lines this session wrote there and any others in the file marked
`(authorship unestablished)`; and lists every plans-store commit since session start as this
session's, `(authorship unestablished)` or `(not attributed)` — the store is shared, so a commit
inside the window is not yours by virtue of being there, and a marked row is reported, never edited.
Only the newest ten `(not attributed)` rows print, the rest as a count, and `--verbose` lists them
all: on a resumed session they were ~190 rows to find this session's 3 (2026-09-27). The counts line
and every row that is this session's or `(authorship unestablished)` always print in full.

**`(not attributed)` says the check could not tie the commit to this session, and no more.** It used
to read `(another session)`, which asserted something the evidence never established and was wrong
in the one direction the conservative reading was argued to be safe in: `plans.py absorb --apply`
_moves_ a plan out of the store, so the session writes nothing at the store path and a write-path
test calls its own removal commit a stranger's. Confirmed 2026-09-07 — a session absorbed three
plans, committed each removal minutes later, and `filed` reported
`0 commit(s) this session, 20 from
elsewhere` with all three of its own among the twenty. Reading
the session's commands as well as its writes fixed that and over-claimed the other way, through both
doors: a filer was credited with the owning repo's absorption of its plan, with another session's
correction of it, and — while running this step's own confirmation — with a commit it had only read
the log of. **A commit is now this session's by its receipt**, the id its own commit command
printed. A path match without one is `(authorship unestablished)`: usually the owning repo absorbing
or correcting your filing, which means it landed and is worth saying so. **If a marked row is yours
through a door the check cannot see — a commit piped through `tail` loses its receipt — say so in
the report rather than assuming either way**, and treat a `0 this session` with the same suspicion
as any other plausible number nobody can falsify.

**On a first harvest it answers the report's opening groups instead**, which is why the command
block does not gate it on a second run. Those groups are "where did everything go", and assembling
them from the session's own memory is the mistake this step already warns about one paragraph down:
confirm the file is still there before naming it. Confirmed 2026-09-07 on the first harvest to have
the subcommand — it listed five plan files written that session, correctly marked the one that had
been retired as `MISSING`, and reported **0 store commits this session against 18 unattributed**, a
ratio no participant would have guessed and which decided whether an edit to a shared store plan was
safe to make at all. That run predates the deletion fix above, so its `0` is a floor rather than a
count; the argument it settled does not turn on which way it moves. Re-derive each unmarked
measurement it prints and **edit the file**, then write the delta. Correcting a plan in the store is
inside the write set at the top of this procedure, one filed `--for` another repo included. **A row
marked `MISSING` says only that the file is gone, and the cause decides the remedy**: a plan this
session retired needs nothing; one absorbed out of the store into the repo that owns it is corrected
there by a new filing rather than an edit; anything else, find where it went before the report names
it. The label used to read `absorbed, or moved`, and step 8 built its instruction on that. Confirmed
2026-09-20: a harvest listed four `MISSING` rows, three of them plans the same session had retired
an hour earlier, and following the old wording would have filed three corrections against plans that
were deliberately deleted. Retirement is the expected end of a plan a session lands, so a well-run
session hits this more often than a sloppy one. **So the row now names the two causes the deleting
commit can establish** — `retired by this session (<sha>)` when this session's own output shows the
commit, `absorbed (<sha>)` when its subject says so — and keeps `cause not determined` for the rest.
Added 2026-09-28, after a session that retired eight plans got nine undetermined rows to re-derive.
A third cause comes from the session's own command rather than from git: **a `plans.py rename` it
ran reads `renamed by this session to <new>`**, followed to what became of the new name, because the
old name is often never committed — renaming a merged plan on absorption is the common case. **A
path no commit on any ref ever touched reads `never committed`**, and that remedy is neither of the
others: nothing in git can bring it back, so the report says where its content went or that it is
lost. Confirmed 2026-11-25: two plans a session wrote on its first day were undetermined seventeen
days later, and their content had landed in a skill's references and a commit body. **A plan another
session's `plans.py links rename` moved reads `moved by links rename (<sha>) to <new>`**, followed
to what became of it there, usually `then absorbed`. Confirmed 2026-11-27: four undetermined rows on
one harvest, all four that move, three of them then absorbed. **A plan written in a linked worktree
the session has since removed is looked up on `main`**, at the same path under the repo's `plans/`,
with a line naming the worktree path it was written as — before 2026-09-28 it dropped out of the
list entirely, and a background session, which writes every plan through a worktree, got a count of
one for five.

**Two kinds of number are printed there, and only one of them goes stale by the session running
longer.** A measurement **of the session** — an adherence row, a call count, anything `--until`
bounded — is a prefix by construction, so a later boundary changes it and it is re-derived every
harvest. A measurement **of the world** — a corpus scanned, a spec read, a file's bytes — is not
touched by this session continuing, and re-deriving it pays for a full re-scan to confirm a number
nothing moved. Say which of the two each figure is, and re-derive the second kind only when its
subject changed. Confirmed 2026-09-22: one harvest's `filed` printed both, the session-scoped row
had moved on every rate, and the corpus row beside it — 46% of 144 READMEs — could not have.

**A published verdict is the case that looks like the world and behaves like the session**, because
the thing that re-runs is somebody else's scanner rather than your session. Re-query it every time.
Same harvest: a rating filed four days earlier had crossed two levels, on content whose only change
was a printing fix.

**Open with where everything went**, as four groups, because "did this land somewhere durable, or is
it still only in the chat?" is the question the whole report exists to answer:

- **To code** — edits to source, tests, config that are committed.
- **To a plan in this repo** — `plans/*.md` here, by filename.
- **To a plan in another repo** — filed via `plans.py new <topic> --for <repo>` and committed in the
  store, by filename and target repo. **Say only that it was filed.** Do not restate what it asks
  for; the owning repo's session gets the whole thing from `plans.py absorb`.

  **Confirm the file is still there before naming it**, and check whether your store commit was
  pushed by someone else — `ls` the store directory, and
  `git -C $PLANS_HOME branch -r --contains <sha>`. A parallel session may have absorbed it into the
  target repo, which is normal and means the work arrived; say that instead. Confirmed 2026-08-30: a
  plan filed early in a session had been absorbed, merged into an existing plan there, and its
  store-side deletion committed and pushed hours before the harvest ran. A report written from the
  session's own memory would have named a path that no longer existed and called a published commit
  unpushed — two ordinary-looking status lines, neither of which reads as a guess.
- **Only in this conversation** — everything not written to a file anywhere. This group is the point
  of the list: it is exactly what the user must either decide now or carry into the next session's
  prompt, and it disappears when the window closes. Keep it short by writing things down, not by
  leaving them out.

Then, least urgent first, because the final lines are what a skimmed report retains:

- **Settled** — verified green/clean, no action. Say what was checked, so "fine" is a measurement
  and not an impression.
- **Skill and instruction misuse found** — see the routing filter in step 2; each one is already
  filed by the time the report is written, so this section names the finding, the repo it was filed
  against, and the plan filename. Never a list of things to file later.
- **Skill changes** — what step 6 changed to this skill, when it ran at all.
- **Decisions waiting** — documented, not urgent. Name plans that must be decided _together_.
- **Risks carried** — known and written down. For each, the falsifier: what observation would show
  the reasoning was wrong.
- **Needs action now** — dangling state, and anything the user alone can decide (a push, a
  re-install, a destructive cleanup). Last, and specific.
- Ends with a one-line verdict: "safe to compact" or "not yet — needs a decision on X."

**The verdict is not the end of the run — step 9 is, and it runs every time.** The report is what
this session leaves behind; the prompt is what the next one starts from, and a harvest that stops at
the verdict has done the expensive half and withheld the cheap one.

Fix what is cheap and unambiguous rather than only reporting it — kill the orphaned loops, write the
lost measurement into the plan that owns it — and report it as done. Reserve the report's last zone
for what genuinely needs the user. Anything outward-facing (a push) still gets asked.

### 9. The next-session prompt

**Print it on every harvest, asked for or not.** The heading said "if one is asked for" until
2026-09-04, which was a leftover from when this step was only a list of what to leave out — and it
worked exactly as written: harvests ended at step 8, and the user asked _"why doesn't
session-harvest produce a prompt for the next session as the last item? i thought we did that"_. The
feature had been built on 2026-09-01 precisely because they kept asking for it by hand.

**It is never empty**, so there is no silent case to design. The subtraction below removes most
candidates on a well-harvested session, but ordering — what to do first, and why this rather than
that — is not something any opening command prints, and there is always something to do next. A
prompt that comes out with nothing but its opening line means the subtraction was done badly, not
that the session had nothing to carry.

**It is the next session's first move, not a summary of this one.** Print it as a paste-ready block
at the very end — never a file. The user pastes it into the next session within minutes, which is
the only reason it may assert anything at all; a prompt written to a file rots on a shelf and reads
identically when it does.

**Build it by subtraction, and the subtraction is the whole design.** The next session's own opening
moves already print most of what a prompt is tempted to carry:

| it already runs                               | so it already knows                                     |
| --------------------------------------------- | ------------------------------------------------------- |
| `plans.py absorb`                             | every plan filed for this repo, incoming from elsewhere |
| `plans.py list`                               | what is open here, grouped by status, retirements owed  |
| `git status`, `git log origin/<branch>..HEAD` | dirty tree, unpushed commits                            |

**Run those three, and include only the delta.** Anything they print is not prompt content — it is
noise that costs the reader attention and buys nothing. This is the mechanical test for "is this a
marginal detail", and it is why the prompt is short: on a session that harvested properly, most
candidates fail it.

What survives is three kinds, and only three:

- **Ordering.** `list` says what is open; nothing on the machine says what to do first, or why this
  rather than that. Usually one sentence, and usually the most valuable line in the prompt.
- **Perishable state with a short fuse** — a background process still running, a CI run in flight, a
  skill edited but not re-installed so the next session would run the old copy. Things that will be
  false in an hour and that no opening command reveals.
- **A decision made in this session that is not yet in any file.** This one is a self-check: if it
  is not empty, step 2's routing failed and the fix is to write the thing down, not to carry it in a
  prompt.

**Every item is verify-then-act, never an assertion**: the command that re-derives the state, then
what to do if it still holds. "Push `103b0b6`" is a claim that may be false by morning;
"`git log origin/main..HEAD` — if it still shows one commit, push it" cannot be. Stamp the block
with the time it was written and say in it that anything older than a few hours should be re-derived
rather than trusted.

**Cap it at five items and one opening line.** The opening line names the single next action and the
file that carries its detail — a good prompt hands the next session one file to open, not a
briefing. Past five it has become a plan without a status field, which is the shape this convention
exists to prevent.

**Never in the prompt**, however tempting: anything the three commands print; anything already
written into a plan (name the plan, never restate it); the reasoning behind a decision (that is plan
content by step 2's routing); a narrative of what this session did (the report above already did
that, and the next session does not need it).

**It covers this repo only.** Work filed for another repo is already routed — it sits in the store
and `plans.py absorb` hands it to the session that can act on it, which is the first call that
session makes. Repeating it here creates a second copy that goes stale independently and aims a
reminder at the one session that cannot act on it. Confirmed 2026-08-30: a prompt carried two
cross-repo items that were already filed and absorbable, which is duplication rather than a handoff.
Same rule for a working-list plan in this repo — record that cross-repo work was filed, not what it
says.

[PITFALL: **the one carve-out, and it is narrow enough to state as a test.** Another repo earns a
line only when both hold: it is **high-risk or irreversible** (a history rewrite, a force-push, a
destructive cleanup, a published credential), **and** it would change what the next session in
_this_ repo does. A pending history rewrite in a repo whose plans this repo's store mirrors is the
shape that passes. An unpushed commit, an open plan, a failing test in another repo all fail the
second half — that repo's own next session is handed those, and this one cannot act on them. When
something does pass, one line: the risk, and the check that says whether it still stands.]

Everything this harvest writes into a repo — a `plans/*.md` entry, an `AGENTS.md` addition, a
`docs/`/`contributing/` page, a skill's own source — goes through that repo's quality gate
(`inv quality.precommit`, or the repo's equivalent) before committing, same as code. Markdown is not
exempt: dprint reformats prose line-wrapping, and doc-only commits that skipped the gate were the
one recurring CI-failure cause across these repos (confirmed 2026-08-23).
