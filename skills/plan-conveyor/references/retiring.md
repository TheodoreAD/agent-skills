# Retiring a plan, and getting one back

Read when the moment in the title arrives; SKILL.md keeps the rules for every turn.

## Contents

- [Where retired content goes](#where-retired-content-goes)
- [Retire early, and carve the tail out](#retire-early-and-carve-the-tail-out)
- [Retiring a plan](#retiring-a-plan)
- [Getting a retired plan back](#getting-a-retired-plan-back)

## Where retired content goes

Three destinations, named by **role** rather than by path, because every repo lays them out
differently — and a repo may have no separate directory for the middle two at all:

| role                 | what belongs there                                              |
| -------------------- | --------------------------------------------------------------- |
| **the code itself**  | changes needing no explanation beyond the code and its comments |
| **usage docs**       | anything about how a person or agent uses the result            |
| **design rationale** | settled decisions, rejected alternatives, confirmed pitfalls    |

Map these onto whatever the repo has — a `docs/` tree, a `contributing/` tree, a package's own
`references/`, a section of `AGENTS.md`, a code comment. The requirement is _somewhere durable and
findable_, never a specific directory name. If a repo has no obvious home for design rationale,
picking one is part of the first retirement, not a reason to skip it.

## Retire early, and carve the tail out

A plan that stays open costs every session that lists, searches or reads it, whether or not anyone
works on it, and a long plan costs the most. So the default is to retire, and a plan stays open only
for what is still unbuilt or undecided. Measured on one repo after a day of merging many branches:
181 plans and none retired, the largest a roadmap of about 13,800 tokens that every fresh session
read first.

- **Retire at the main objective, not at the last bullet.** A plan is done when the goal stated in
  its Context has landed and been pushed, however many ideas it grew on the way. Do not hold it open
  for a tail.
- **Carve the tail out first.** What is not key to that objective (a later idea, a nice-to-have, a
  side finding, a "next steps" list, a question that gates nothing) moves into a plan of its own,
  one per theme, or into the existing plan that already owns the theme. Move it with its quoted user
  words and its tags intact, so an open `[NEEDS CLARIFICATION: …]` is not lost, then retire the
  parent. A large plan is split by objective and each part retired as it lands, never kept whole
  until the last part does.
- **A log or snapshot that no longer drives work** (anything older than the live state) goes with
  the plan or is deleted from it. Git history is the archive, and a roadmap is rewritten to its live
  state, never appended to.
- **Sweep at every batch boundary:** `list`, then for each open plan ask whether its goal landed. If
  so, carve out the tail and retire it. Ten minutes of sweeping is paid back in every later session.

The steps below do not change: references are checked, `## Migrated to` is written, the deletion is
its own commit. What changes is the threshold for starting them.

## Retiring a plan

On reaching `landed`, `abandoned`, or an old `superseded by ...`: `plans/` is a working set that
empties out — but nothing genuinely costly to work out gets silently dropped. Deleting the file
takes it off the working set, not out of the repository: the drafting commits, its final state and
the `## Migrated to` commit all stay reachable through git, and `python3 <path> archive` is how they
are read back — see "Getting a retired plan back" below. That is what makes the deletion cheap, and
it is why a plan is only ever kept in version control.

**The session that lands a plan retires it, in the same session, once the change is pushed.** Not
after a wait, and not left for whoever comes next: that session has already read the code and the
destination doc, which are the two expensive halves of a retirement, and a session three days later
re-derives both from nothing. **The gate is `pushed`, not `landed`** — retirement deletes the file,
so retiring an unpushed change deletes the reason for something that is not in the product (see the
`PITFALL` at step 3 below). Everything `absorb`'s prompt does is therefore an exception handler for
plans that slipped past this rule, rather than the normal path.

Settled 2026-09-06 against a measured backlog: sixteen terminal plans had accumulated in
`agent-skills`, fifteen of them landed on one day, and draining them took four batches in one
session. What that pass established, and what makes the same-day rule worth stating as a rule:

- **A plan whose rules already shipped still owes its rejected alternatives.** Almost every
  conclusion had already become a sentence in a `SKILL.md`, often better worded than the plan. What
  had no home was uniformly the option _not_ taken and the measurement that killed it. So retirement
  is mostly a search for what was decided against, and the landing session is the one that still
  remembers.
- **Batch by destination, not by age**, when a backlog does form: the expensive half is establishing
  what the destination file already covers, and one read serves four to six plans. Confirm the
  destination by reading rather than by what the plan talks about — a plan discusses the tool it
  found the problem in while concluding about the tool that has to change.
- **The most valuable rationale section is usually the one that existed in no single plan.** Four
  plans retired together turned out to be one finding wearing four faces, which is only visible when
  they are read as a set.

**A repo that keeps its own plans retires them in its own history — absorb first, then retire.**
`set-status` refuses a terminal status on a plan still sitting in the store mirror of a repo-routed
repo, and names `absorb`. The reason is that retirement deletes the file and `archive` reads it back
out of the deletion commit: retiring from the store would put the drafting, the landing and the
deletion in the store's history while the repo's history has nothing, so `archive` run inside that
repo would find the plan missing. One plan, one history. Non-terminal statuses are unaffected —
nothing has been deleted, so nothing is split.

**A store-held plan retires exactly like a repo-held one, and is deleted the same way.** This is
about a repo whose plans live in the store permanently, not one whose plan is merely in transit. The
usage docs and design rationale still go into the repo the plan is _about_ — updating a repo's own
docs is an ordinary contribution, available even where adding a `plans/` directory is not, and it
would be owed just the same if the planning had happened in a tracker instead. What is left after
that migration is reasoning that belongs to nobody but you, and it stays in the store's git history,
which is why the store is a git repository at all.

**Triage the file's content by lifecycle first.** Split by what each passage _is_, never by how long
the file is: a long file that is all one lifecycle stays one file, while a short one mixing several
gets split.

| kind               | example                                   | destination                         |
| ------------------ | ----------------------------------------- | ----------------------------------- |
| settled decision   | why tool X beat tool Y, with the evidence | design rationale                    |
| pitfall            | a trap confirmed by hitting it            | design rationale                    |
| code contract      | signatures, flags, behavior               | already in code/tests/README — drop |
| verification log   | "ran it, it worked", dry-run transcripts  | drop, except the unverified residue |
| **live open work** | anything still wanted but not done        | **an open plan — see step 2**       |

Code contracts and verification logs are usually the bulk of the deletable volume.

1. **Default: preserve.** Assume debugging, investigation and rejected-alternative reasoning has
   future value unless it is already written down elsewhere. Often it is — check the existing docs
   before assuming new rationale content is needed.
   - **In a repo family, check the sibling repo that owns the concern**, not just this one. A plan
     that designed something later extracted elsewhere describes a decision that repo now owns and
     keeps current; migrating it here ships a second, diverging copy that reads as authoritative.
     Point at the owning repo instead, and migrate only what it genuinely doesn't cover.
2. **A plan carrying live unfinished work is not deletable.** Run the deletion gate and move
   everything it finds into a plan that stays, before going further:
   ```shell
   python3 <path> tags --file <file>.md --tag DEFERRED
   python3 <path> tags --file <file>.md --tag UNVERIFIED
   ```
   Prefer appending to an existing open plan that already owns the concern over spawning a new file.
   On an untagged legacy plan, grep prose instead
   (`deferred|not yet|follow-up|TODO|known
   limitation`) and read what it finds.

   **A loose end gets an owner or a no.** Don't only move a `[DEFERRED:]` line along. List those you
   moved by the file or tool each one names, and give that list to whoever drives the work, or to
   the user where nobody does: each line is given to somebody or struck.
3. **Find inbound references before starting, not after** — `python3 <path> refs <file>.md`, which
   also warns if the repo has **unpushed commits**, and names the attachments the plan holds. The
   count decides whether this is one commit or several. The committed attachments go with the plan;
   the local ones are the one thing here that deletion cannot undo, so they are the user's call, not
   a step in the procedure.

   [PITFALL: **`landed` does not mean published, and retirement deletes the file.** `set-status`
   gates `landed` on open tags and on nothing about whether the work reached the remote — so a plan
   can be landed and retired while the change it explains sits in a local commit. The change is then
   not in the product and the reason for it has been deleted. Push first, or keep the plan until you
   have. This is reported at retirement rather than gated at `landed` on purpose: a gate would be
   unpassable for a repo with no remote — the sensitive store is deliberately one, permanently — so
   it would only teach people to force past it, and a repo with no upstream is therefore not warned
   about at all.] It searches the **whole repo** (code comments and docstrings cite plan paths too)
   plus the store, on the bare filename rather than the full `plans/` path, since short-form
   references are the easy miss, and **including files you have not committed yet** — the successor
   plan written during a retirement is untracked at the moment `refs` runs, which is the normal
   shape of a retirement rather than an edge case. Confirmed 2026-09-02: before that, `refs`
   reported zero while two files written the same hour named the plan.

   **Then grep for section-shaped citations, which `refs` cannot see** — `rg -n '§'` over `plans/`
   and whatever docs directories the repo has. A sentence citing "that plan's §9 decision" names no
   filename, so nothing in the deletion gate reaches it, and a link checker does not either: a bare
   `§11` is not a link. Confirmed 2026-08-30 retiring two plans: `refs` found 9 real hits across
   seven files and missed two more, both written by earlier sessions that had the plan open and
   cited its sections the way a reader in context would. Both dangled at deletion, and both were
   found only because that session ran the grep on a hunch. A plan organised into numbered sections
   is precisely the one whose citations will be section-shaped.

   **Expect most of the output to be noise, and expect the ratio to get worse as a repo grows.**
   Measured twice: 17 lines of which 2 were real on one repo, 2026-08-30; **45 lines of which 0 were
   real** on a second repo, 2026-09-02, retiring six plans across two runs. The difference is not
   luck — on the second repo 24 of the 45 were one reference document's own internal `§N` numbering,
   which is a permanent noise floor that grows with the corpus and never contains a finding. So read
   the output, but read it expecting nothing; the grep earns its place because a real hit is silent
   and unrecoverable, not because it is often right. **That is also why this stays a documented grep
   rather than a `refs` flag** — at 0 real hits in 45, a flag would be reporting its own noise, and
   `refs` answers "who links to this file", which is well defined and is what the deletion gate
   needs.
4. **Add a `## Migrated to` section** naming each destination, and name what you deliberately did
   _not_ migrate and why. **Commit this addition on its own, before deleting the file** —
   add-and-delete in one commit means the section is never recorded in history at all, which defeats
   the point of writing it.
   - Organize the rationale home by **the question a reader arrives with**, not one file per retired
     plan — that just reproduces each plan's lifecycle mixing under a new name. Expect the most
     valuable file to be one that existed in no single plan.
   - Before dropping anything as "already in the code", check that it is. Verify what you migrate
     too: prose written months ago about a module drifts, and a plan is not evidence about current
     behavior.
5. **Fix the references from step 3, then delete the file** — only once step 4 is genuinely covered.
   If there is any doubt whether something worth keeping was captured, ask before deleting; it is a
   one-way door once the commit lands.
   - **`commit` takes the deletion too**, and is still the right way to make it: the store's index
     is shared whether the change is an addition or a removal.
     ```shell
     python3 <path> commit <the plan that is now gone>
     ```

     No message needed: step 4 put `## Migrated to` in `HEAD`, so the derived subject is
     `<repo>: retire <topic>, migrated to <where it went>`. Pass the path, not a bare filename —
     nothing can search for a file that no longer exists. It works whether the deletion is staged
     (`git rm`) or the file was simply removed, and `git rm` also prunes the directory it just
     emptied, which is ordinary for a store mirror holding one last plan. Retiring several at once
     is one call and one message, same as an absorption.
   - **`refs <file> --to <page>` redirects the plain ones**, a dry run until `--apply`: read its `+`
     lines first. It writes only this repo and its store folder, and lists what a swap would make
     wrong (a list entry about the plan, a section citation, a sentence that calls it a plan, a line
     that names the page already). Those are yours to reword. Of 100 redirected by hand on
     2026-12-23, about half were the plain swap.
   - Don't blindly swap the old path for the new one at every hit. A reference to a specific quoted
     section title needs that title updated to match where the content actually landed — a valid
     path aimed at a renamed heading still dangles. Some cited content is already duplicated at a
     third location; point at that copy rather than migrating a second one. And some references are
     better rewritten than repointed: "X landed in `<plan>`" just becomes "X landed."
   - The finishing grep should return **no live pointers**, which is not the same as zero hits.
     Provenance legitimately survives ("extracted from the now-retired `plans/X.md`") and should —
     but must say _retired_, so a reader knows not to go looking.
6. **Run the repo's gate again before committing the reference fixes.** Editing many
   comments/docstrings in one pass is exactly what quietly trips a line-length rule.

## Getting a retired plan back

Deleting a plan is only cheap because the file is still in the repository, and that is only true in
practice if getting one back is a single command rather than an archaeology session:

```shell
python3 <path> archive                      # every plan deleted from this repo's plans/, newest first
python3 <path> archive --search "<phrase>"  # only the ones whose content ever contained it
python3 <path> archive --show <file>        # print one back, as it stood the moment before deletion
python3 <path> archive --file <file>        # one plan's whole lifecycle: drafting, landing, retirement
python3 <path> archive --all                # every repo on the machine, plus both stores' histories
```

Each row carries the plan's final `status` and its `## Migrated to` destinations, which are usually
the real answer — the content is in a doc somewhere, and only the reasoning that had no home is in
the deleted file itself. Nothing is written and no file is restored: a retired plan comes back on
stdout, and if the work is live again it earns a new plan file rather than a resurrected one.

Three things worth knowing before trusting a result:

- **`--search` matches across line breaks**, so a phrase the formatter has since reflowed is still
  found. It also searches every version of every retired plan, not just the final one — so a passage
  cut two commits before the deletion still matches, and `--show` will not contain it. Use `--file`
  to find the commit that did, and read that one with `git show <sha>:<path>`.
- **A plan that moved between the repo and the store is not retired**, though its old location's
  history says it was deleted. Those rows say `still live` and name where it is; go read that file.
- **A store with no git repository archives nothing.** `archive` says so in its header when it finds
  one, per tier. Fix it with `python3 <path> install` _before_ retiring anything held there. Both
  tiers keep full history precisely so this stays true for client plans, which are the ones with no
  other copy.
