# Step 0: the installed copy

Read when SKILL.md's step 0 sends you here.

**`python3 $H boundary` is the harvest's first command, before anything else this run does.** Keep
the value; step 5 passes it to `--until` so the adherence figure describes the session's work rather
than this harvest's own sweep. Every step below adds Bash calls of a different character to the
transcript, so a boundary taken later has already lost some of them.

The running skill is a file copy dropped at install time, so a harvest can silently execute a
version older than the source — skipping exactly the checks most recently added, and reporting a
clean run because it never looked. `python3 $H skills-state` compares the installed copy against the
checkout for this skill and the others a harvest leans on, **plus every skill this session wrote
to** (printed as `changed this session:`), since changing a source is exactly what puts its install
behind; add `--skill <name>` for one it used without writing, or changed through a shell command,
which the transcript's edit-tool writes cannot show. **In a checkout holding none of those three —
any skills repo but this one's — it reports that checkout's own skills instead, and prints a
`scope:` line saying so**, because the default's whole purpose is that naming another skill cannot
drop this one, and where this one is absent there is nothing to protect. If they differ, say so; a
stale harvest is worse than no harvest, because its report reads identical. Added 2026-08-29 after
the user asked for a harvest "with the latest versions" — behaviour the skill did not have, and
could not have confirmed if asked.

**A difference has four causes, and only one of them is a stale install.** The subcommand prints the
verdict; report the row it names. **A harvest reports install state and never deploys** — pushing,
installing and reloading a skill are `skill-authoring-taudelta`'s sequence, including why each row
below needs a different move — so the report says which row applies and whose move it is:

| the checkout is              | what it means        | what the report says                               |
| ---------------------------- | -------------------- | -------------------------------------------------- |
| clean, level with the remote | the install is stale | the installed copy is behind a published fix       |
| clean, ahead by commits      | unpushed skill work  | the fix is unpublished, and whose commits it is    |
| **dirty**                    | work in progress     | nothing to deploy; another session may be mid-edit |
| **a linked worktree**        | edits on a branch    | the fix is on a branch no install reads from       |

The last row reads as the first: `skills-state` prints a `worktree:` line naming the checkout it
belongs to, because nothing else in its output distinguishes them. **Say plainly that the last three
are not install problems.** A dirty checkout in particular is far more often another session's live
restructure than install hygiene, and describing it as the second invites exactly the cross-repo
interference the global rules forbid. Confirmed 2026-08-29 on `plan-conveyor`, mid
two-tier-store-split: 672 uncommitted insertions, nothing ahead of the remote — `git log` showed a
settled history, and only `status --short` saw it. Confirmed in the other direction 2026-08-30: same
non-empty diff, clean checkout level with the remote, two commits pushed minutes earlier — row one
exactly as written. The same diff meant opposite things a day apart.

**The verdict is a reading, not a fact, and re-running it costs one call.** Which row you are on can
change while the harvest is still going, because another session commits or pushes into the same
checkout — so quote a verdict taken at the top of a run and you may hand the user the previous
answer. Confirmed twice on `plan-conveyor`, and the interval is the point: thirteen hours apart on
2026-09-03, where "unpushed skill work" became "install is stale against a clean, pushed checkout",
the **row changing** from one no install could fix to the one an install does; and then **inside
ninety seconds** on 2026-09-05, two rows of the table apart, with a parallel session's commit
landing at 23:44:21 in the gap between two calls at 23:43 and 23:45. So this is not a long-interval
precaution — a fast run that resolves at the top and reports at the bottom is exposed too, and is
exactly the run where nobody would think to re-check. The git ahead-count already carries this rule
under step 5; `skills-state` is the check whose output most directly becomes advice, so it needs it
more.

A dirty checkout does **not** block the run. Both sessions above harvested correctly, because every
command they ran was against the committed version. Confirm in passing that the commands this run
needs are not themselves inside the uncommitted diff, and — **only if this session is working in the
skills repo** — treat it as a finding about step 6's fold-back, since that is the one case where the
fold-back is an edit into a checkout another session may be holding. From anywhere else it blocks
nothing: step 6 files a plan rather than editing, and a filing needs nothing from that checkout.

**A clean diff is not the whole answer, and this is the outcome it cannot see.** The comparison
comes back identical whenever the installer has already run — while the copy frozen in _this
session's context_ at load time is still the old one. No filesystem comparison reaches that. The
consequence is worse than running stale code: it produces confident, specific, wrong statements
about the very skills the harvest is auditing, in the report nobody re-checks. That is what
`--since <session start>` answers: it lists every commit under the skill since the instant this
session began, each marked with the parts it touched, and names each part that moved with its own
remedy. If `SKILL.md` moved after the session started, **re-read it from disk before relying on
it**, whatever the diff said — **from the checkout when the checkout is the one that is ahead.**
Re-reading the installed copy is the fix for a stale _context_ against a current install; when the
install is itself behind, it hands back the same superseded text the session already holds, and the
instruction reads as satisfied. Confirmed 2026-08-30: a harvest ran fourteen minutes after a commit
to this very skill, re-read the installed copy as written, and got its own stale wording back; the
checkout was clean, pushed, and two paragraphs ahead.

**One case makes the whole branch a no-op, and it is the common one in this repo: the commits that
moved the skill are _this session's own_.** The subcommand lists them; when every one of them is
this run, the context holding the newest text on the machine is not stale — nothing was superseded,
because nothing was written by anyone else. Say so in one line and move on; do not re-read four
files to confirm that the session remembers what it just wrote. The re-read exists for a _different_
session's commit landing under this one's feet, and treating the two alike is how the most expensive
step in this procedure fires on the case it was never about. Confirmed 2026-09-02: a harvest in this
repo found all four skills it leaned on moved after session start, all four by its own commits. What
still pays is the second half — checking whether anything already done ran under superseded wording
— because a script committed mid-session does change what an earlier call returned.

**And that half has its own carve-out, in the same case: a session working _in_ the skills repo
usually called the checkout all along.** The `scripts/` line warns that an earlier call may have run
the installed copy, which is true from anywhere else and near-impossible here — a repo-relative
`skills/<name>/scripts/<file>` is what a session in that repo naturally types, and it is current by
construction. Confirm it from the transcript rather than assuming either way; the question is only
which path the calls used. Confirmed 2026-09-04 in this repo: three skills' `scripts/` all differed
between install and checkout, all three were reported as possible stale execution, and every call in
the session had gone to the checkout — the whole branch was moot.

**The mirror case is stated by the subcommand itself: `scripts/` commits that are all unpushed.**
The installer clones from the remote, so no install carries them, and a session that called the
installed copy ran unchanged code; the line says `all unpushed, so no install carries them` and
narrows the read-the-diff remedy to calls made to the checkout. Confirmed 2026-09-28: an
invoke-stubs harvest was told to read the diff for two `plan-conveyor` commits its own row listed as
unpushed.

**The cheapest trigger for all of this is free and arrives unprompted: the available-skills listing
changing mid-session.** A skill present that was not there before, or a description reworded, is
direct evidence that the installer has run since the session began — which is exactly when the
timestamp check is worth paying for on the skills this run leans on. It costs nothing, it needs no
command, and it covers a case the diff cannot reach: a re-install that touched skills this run was
not using still tells you the install state moved. Confirmed 2026-08-31, and it is what triggered a
re-check that the prescribed checks would not have: both changed skills' installed copies matched
the checkout, so the diff said "same" for everything and would have prompted nothing.

The three subdirectories fail differently, which is why the subcommand reports `SKILL.md` and the
rest apart. Only `SKILL.md` is held in this session's context, so only it can go stale there. **Diff
it rather than re-reading it**, the same technique the next paragraph prescribes for `scripts/` —
`diff -u <installed>/SKILL.md <checkout>/skills/<name>/SKILL.md` returns the handful of lines that
changed where a re-read returns the whole file. Confirmed 2026-09-07: a stale harvest diffed instead
of re-reading and got four hunks, ~40 lines, against ~700 — and every hunk changed what the run then
did. **The one case that needs the full re-read is a re-install that ran mid-session, _after_ the
skill was loaded**: the diff is only sound when the copy held in context is one side of it, and
there the held text is neither. `skills-state` prints the install's mtime, so that case is
recognisable rather than something to assume; the listing changing mid-session (above) is the other
tell. **For a skill whose commands are a script, probe before re-reading**: `--help` on each
subcommand this session actually called answers whether those calls meant what was assumed and
whether a better one now exists, and `skills-state` prints the exact probe on the rows where this
case fires. Re-read `SKILL.md` only when the session leaned on its prose rather than its commands,
or when the probe shows an interface that moved under a call already made. Confirmed 2026-09-26:
`plan-conveyor` ten commits past a held ~700-line copy, and two `--help` calls showed `commit -m`
unchanged — so nothing done earlier was owed a correction — plus a new `--body` flag and `push`
subcommand.

`scripts/` is shelled out to, so the next call already runs the new code — but a call made _earlier_
in the session ran the old one. **Read the diff before deciding a note is enough.** A change that
reworks output is a one-line note; a change that _adds or widens a check_ means the earlier call
answered a question the current code would have answered differently, and the remedy is to re-run
that command from the checkout. `diff -u` on the one script is cheap, and it is the difference
between "this result is stale" and "this result was never computed". Confirmed 2026-09-03: a session
had run `plans.py list` several times against an installed copy in which the status-drift check ran
at family scope only, while the checkout ran it at every scope; the re-run came back clean, which is
what a benign instance looks like, and a note alone would have left that unknown. `references/` is
read on demand and is inert. Confirmed 2026-08-30: a directory-scoped query fired the
re-read-and-audit branch on a commit that touched only a `references/` page, and the audit was empty
because the held wording had never changed. **It stays inert for the verdict, and stops being inert
for a page this run actually opened** — the difference changes nothing about the install's state, so
it must not move the verdict, but a reference read from a stale copy was read stale like anything
else. Diff that one file, the same as the other two.

**`boundary`, `transcript` and `skills-state` all ran from the copy under test, and no ordering
fixes that** — resolving the checkout is `skills-state`'s own job, so some call is always made
before the staleness answer exists. The subcommand therefore reports its own exposure: when the
stale script is the one executing, its verdict names which of its subcommands actually differ
between install and checkout, and says whether the three above are among them. Usually they are not
— confirmed 2026-09-07, six commits stale with every change in `sweep`, so all three pre-check
answers were current and only a hand-written diff could show it. When they _are_ among them, re-run
them from the checkout before trusting what you already collected; when the two copies cannot be
compared at all, the verdict says that instead of reporting no difference.

**When the checkout is ahead, name whose unpushed commit closes the staleness.** The push is
outward-facing and belongs to whoever authored it, per step 5's rule about unpushed commits, so the
report ends on that fact rather than on a remedy. Confirmed 2026-08-30: the checkout was `ahead 1`,
and that one commit was exactly the one carrying the wording the run had just re-read. Note the
asymmetry that makes this easy to miss — the session is not blocked, since reading the checkout is
enough to run correctly. Only the next step is in question, which is the part nobody re-checks.

**And when the session has already _acted_ on that skill, re-reading is only half the fix.** Ask
whether anything already done was done under superseded wording. Re-reading corrects the next call;
it does nothing about the pushes already made. Confirmed 2026-08-30: a session had run
`plan-conveyor`' `scan --mode tree` before pushing a store, while a commit landing four hours after
it loaded that skill had changed the pre-push gate to `--mode history`. Re-reading would have left
the pushed history unchecked; running the superseding command retroactively is what closed it, and
it came back clean.

The failure this whole branch exists for, confirmed 2026-08-29: a session held `plan-conveyor` from
load time, was told by a later commit that the store's pre-push gate is `scan --mode history` rather
than `--mode tree`, never saw it, and filed the opposite claim into a plan — a confidentiality gate,
reasoned about from stale wording.
