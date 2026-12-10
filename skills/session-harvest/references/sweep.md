# Step 5: the live-state sweep

Read when SKILL.md's step 5 sends you here.

The parts of "dangling" that are not in the conversation at all. The transcript says what was
_intended_; these say what is actually true now. `python3 $H sweep --boundary <instant>` runs them —
processes, listening sockets, disk artifacts, git state for every repo the session wrote to, CI,
both stores, the absorb queue, `depends_on` plans, files written outside every repository, paths
named in edits that do not exist, and the confidentiality scan of every public repo the session
committed to. Add `--repo <path>` for a repo the transcript cannot show. Run it even when the
session felt tidy, because every one of these has been wrong at least once.

**The scan row runs the scan itself**, over the session's own commits: `--mode history --range` from
the first one, removal lines excluded. That is the check a session of 13 commits to a public repo
never ran, filed 2026-09-26, while every other row reported clean. A hit is reported with its
commits. If any are pushed it is a purge decision for the user, not an edit. A clean result with no
scan named before it is still a finding about the session, so say so.

**Two of those steps shell out to the platform's own tools**: processes come from `ps -eo` and
listeners from `ss -ltnp` on Linux, and from `Get-CimInstance Win32_Process` and `netstat -ano` on
Windows. The Linux pair is what every measurement in this skill was made with; the Windows pair is
reasoned from documented output and tested against fixture text only, so read a first Windows sweep
as a claim to verify rather than a result. On macOS, or wherever a listing does not run, the step
reports itself unavailable with the reason — the honest answer and not a clean bill of health.
Everything else in the sweep is `git`, the harness's own files, and Python, and works anywhere.

What the script cannot do is decide what a finding means. That is this list:

**Every row here names a consequence, and a row that names only a state will have one invented for
it.** A report has to say why an item is in it, so a bullet that reports a fact and stops leaves the
reporting session to supply the reason — and it will, plausibly and out of the nearest thing it
remembers. Confirmed 2026-09-08: the store's unpushed-commits row said to report the count and not
what it cost, and one harvest filled the gap with "no future session gets offered them by `absorb`",
stated twice and unchallenged both times because it sounds like the mechanism working. It is false;
`absorb` reads a local directory. Every other row below names what goes wrong — an orphaned server
serves `.env` to the LAN, a masked exit invalidates a green claim — and the one that did not is the
one that produced a fabricated consequence. So when a row's cost is small, say that it is small
rather than leaving it unsaid: a stated small cost cannot be inflated, and an unstated one can.

- **Processes and what they serve.** A backgrounded poll outlives the turn that spawned it —
  confirmed 2026-08-28, four CI-poll loops 36 hours old, still polling, whose exit condition could
  never be true; the harvest was the only thing that would ever have found them. For anything
  holding a listening socket the bind address and the directory it serves are the finding, not
  liveness: a long-running dev server is _supposed_ to be running. **A development server's default
  bind is usually every interface**, and that default is invisible locally, since bound or unbound
  every local run behaves identically and only the reachable audience differs. Confirmed 2026-08-31:
  `python3 -m http.server --directory <repo root>`, 24 hours up, on `0.0.0.0`, serving that
  repository's `.env` and `.git` to the whole LAN.

  **A loopback bind narrows the audience; it does not close the finding.** An orphaned server is
  still an orphan, and the directory it serves is still readable to everything running as this user
  — which on a machine with several agent sessions and a browser is not a small set. Report an
  unowned listener over a repository root whatever its bind address, and say what is under it; the
  sweep names the served directory and any secret-shaped file in it, and `curl` on one gitignored
  path turns that into a status code. Confirmed 2026-09-02: an `http.server` deliberately bound to
  `127.0.0.1` by the repo's own task — the 2026-08-31 hazard designed out — three and a half hours
  old, orphaned by a one-shot command, whose gitignored `.env` answered 200. The run nearly stopped
  at "bound to loopback, safe". Both cases belong in the report side by side, so the next reader
  does not learn "check the bind address" as the whole rule.

  **An orphan that comes back is a different finding, and killing it again is not the answer.**
  Re-check the pid before reporting a kill as done: a fresh pid over the same port and directory
  means something restarts it, so the kill closed one instance and nothing else, and a report saying
  "killed" describes a state that no longer holds. Confirmed 2026-09-05: the same `http.server` over
  the same repo root was killed at the user's request, and a sweep half an hour later found it back
  under a new pid, sixteen minutes old, reparented to `systemd --user` exactly as before — orphaned
  again rather than held by a live session, which is the check that tells the two apart. Say that
  the kill did not hold and let the lifetime question own the fix; killing on a loop inside one
  session is the shape this skill refuses everywhere else.

  **The sweep answers both of those questions itself now, so read its line rather than re-deriving
  it.** Every process and every listener carries its parent pid and that parent's command, and says
  `ORPHANED` when the parent is `systemd`/`init`/`launchd`, `held by a live process` when it is
  anything else, and `holder unknown` when the parent is not in the listing — the third is an honest
  gap, never a quiet orphan. A row also says when the process **started after this session's last
  activity**, which is what separates this session's litter from somebody else's process; on a
  machine running parallel sessions age alone never establishes that. Both were prose rules costing
  two `ps -o pid,ppid` calls per run until 2026-09-06 — the "a correction a script can simply not
  make belongs in the script" case that step 6 names.
- **Disk artifacts outside any repo.** Container images and build caches, throwaway interpreters,
  volumes — none of which `ps`, `git status` or either store can see. Report the sizes with a
  proposed removal line the user can approve; do not delete unasked, because the build cache is
  shared with every other project on the machine and an image another session is about to reuse
  costs a rebuild. **Say which were one-off verification artifacts and which a committed README
  names — the session is the only party that can still tell those apart.** Confirmed 2026-09-01: a
  run that had verified a container fix left a 4.11 GB image, 445 MB of others and a ~58 GB
  machine-wide build cache, while the processes check reported clean and correctly so.

  **An artifact created during the window is not this session's, and the same parallel-sessions
  caveat the git bullet carries applies here just as hard.** The sweep now cross-checks the images
  against whether this session ran `docker` at all — zero docker calls means nothing is
  attributable, whatever the timestamps say — and prints the unattributable rows under their own
  heading rather than dropping them, because the sizes are worth seeing whoever made them. **Never
  propose a removal line for a row under that heading**: it is another session's work, possibly a
  live one mid-run, and this bullet's own reason for not deleting unasked is that an image another
  session is about to reuse costs a rebuild. Confirmed 2026-09-06: a harvest reported twenty images,
  2.4 GB, as "new this session" for a session whose 183 Bash calls contained no `docker` at all. It
  read as authoritative in the one direction nobody checks — a specific, plausible number the
  reading session had no cheap way to falsify.
- **Files this session edited that no repository and no store covers.** The sweep subtracts every
  write path inside a git repo and reports what is left; the work is saying **what would recover
  it**. Every other check here asks whether a store was left tidy, and a file belonging to no store
  is not untidy, it is unseen. An example file in a repo plus a validator that rejects a bad one is
  a real recovery path and not an obvious one; "no copy anywhere" is a finding worth stating
  plainly. Confirmed 2026-09-01: a session edited an unversioned config outside every working tree —
  no diff, no history, no backup, and operational data of the kind the repo that reads it exists to
  protect. The edit was correct and user-approved, which is what makes it the right instance:
  nothing went wrong and the sweep still could not see it, so a wrong edit would have been equally
  invisible.

  **Recovering one is often a command, not a sentence, and which command turns on whether the file's
  question recurs.** Three dispositions:
  - **Evidence for one finding a plan records** — a probe or repro in the scratchpad:
    `plan-conveyor`' `attach` copies it beside the plan and records it there, and it retires with
    the plan. Confirmed 2026-09-18: a harvest reported a reproducer as having no copy anywhere,
    correctly by the text above and one command short; `attach … --commit` closed it.
  - **A diagnostic the next incident will want** — promote it into the repo as a script by the
    repo's own convention. An attachment is deleted with its plan, and "filed somewhere stable" is
    easy to mistake for "still present": confirmed 2026-09-20, the same session pulled one probe
    back out of its retiring plan into the repo, because the question it answers recurs.
  - **A live config outside every tree** — neither. A copy is a stale duplicate of a file that keeps
    changing, so the finding is stated plainly, as the 2026-09-01 instance was.

  Which `attach` flag applies, and why a local attachment is invisible to `scan`, is
  `plan-conveyor`' to say; read it there before attaching a file you have not read.

  **Rows in a harness scratch directory print as their own group** — a session scratchpad, or a
  background job's `tmp/` — because they are ephemeral by design, and the first disposition above is
  the only one that can apply to them. They filled whole lists before (9 of 9 rows, 2026-09-09) and
  were kept listed rather than counted, since the reproducer `attach` exists for lives there. Plain
  `/tmp` is not grouped: a file written there directly is the original finding.

  **This check and its neighbour — paths written into files that do not exist — read nothing but the
  transcript, so both print `none` or `skipped` and never nothing at all.** Until 2026-09-08 they
  vanished from the report whenever no transcript resolved: absent rather than empty, in a report
  whose every other section printed normally, so there was no gap for a reader to notice. Confirmed
  twice — 2026-09-03, where the same session's degraded run covered one repo against the resolved
  run's three and produced no `CORRECTION?` lines at all; and 2026-09-04, by a harvest that read the
  whole sweep, moved on, and found the hole only when re-reading this file for a later step. The
  header now also says when the repo set collapsed to the working directory for the same reason.

  **Each also prints its own limit, and the limit they share is the tool call.** Every count here is
  derived from the transcript, so whatever a script does _inside_ one Bash call is out of scope —
  and that seam has three independent instances by 2026-09-08, none reachable by fixing the others:
  a live config rewritten by a repo's own `inv` task rather than by `Edit`, so this very check came
  back empty on exactly the class of file it exists for; a retrofit that re-cloned seven library
  entries from a list held inside a script, where argv named two; and a truncation counter blind to
  the SIGPIPE its own verification script produced. A reader who learns that once for one row will
  still read the next row as complete, which is why the rows say it rather than this page alone.
- **Git state, every repo the session touched** — not just the primary one. Touched means wrote
  into, or ran something other than a read against: a repo only read through `git -C` to write a
  filed plan accurately is not swept, nor is a `cd` the harness reset. If you changed a repo in a
  way the transcript cannot show, pass it with `--repo`. An unpushed commit is the most common real
  loose end, and a session that ends with one usually believes it pushed. The sweep reads the
  upstream branch rather than typing `main` (measured 2026-08-30: 22 of 71 clones were on `main`,
  fewer than were on `master`), runs the count unpiped so a wrong branch exits 128 rather than
  printing a calm `0`, and checks the `git fetch` succeeded before trusting either answer — on this
  machine a fetch needs the Zenity SSH-passphrase dialog and fails with
  `Permission denied (publickey)` when nobody is at the keyboard, leaving `origin/<branch>` exactly
  where it was so the ahead-count still prints a plausible number against a stale ref. When that
  happens the machine's own diagnostic names the fix (`inv ssh.check` here) — do not reach for
  `ssh-add`, and apply the fix as a per-call environment prefix rather than an `export`, which does
  not survive to the next Bash call.

  Three judgements the count does not make for you:
  - **Who wrote the unpushed commits.** Where sessions run in parallel the ahead-count is not
    necessarily this session's work, and "you have two unpushed commits, push them" publishes
    another session's unfinished history under a recommendation that reads as routine. Name which
    are this session's and which are not, and let the user decide. Confirmed 2026-08-29: two commits
    from a parallel session appeared in the ahead-count between one push and the next, and asking
    rather than pushing was the only thing that surfaced them.
  - **Whether any of them corrects something already pushed.** That is not deferred work — it is a
    live inaccuracy with a reader — and reported flat it is indistinguishable from three plan
    updates in an ahead-count. The sweep lists paths that are both unpushed now and published
    earlier in this session; an overlap is not proof, but it is a short list to read and empty for
    most sessions. Name it in "needs action now", with what the remote currently claims. Confirmed
    2026-08-30: a session pushed a package description arguing why the package existed, learned an
    hour later that the argument was false, and committed the correction without pushing — so the
    remote served a justification known to be wrong while its fix sat in the ahead-count alongside
    ordinary tidying. Keep it to the same-session case; "is anything this repo currently publishes
    known-wrong" is a different question no harvest can answer in bounded time.

    **Read the diff before calling it a correction — the line no longer does.** It printed
    `CORRECTION?` until 2026-09-08 and routed straight into "needs action now" on the strength of
    two path sets. Two of its three failure shapes were fixed by narrowing: a parallel session's
    work (gone once the check intersected with this session's own writes) and a repo this session
    never touched. The third cannot be: "touched before a push" and "touched after it" contains
    every file a long session keeps working on. Confirmed 2026-09-04, where all three flagged paths
    were this session's own writes in its own repo and every one was an _addition_ to what was
    published — a new paragraph, appended incident recording, appended assertions. The remote was
    serving less, not serving wrong. So the line says what it measures, and the judgement that only
    a diff can make stays yours.
  - **That the count is from now.** Re-read it at report time; one taken earlier in the session is
    the session's memory wearing a measurement's clothes. Confirmed 2026-08-30: a session reported
    the plans store as "7 unpushed commits, 4 of them other sessions'", correct when counted; at
    harvest it was 27, of which 25 were other sessions'. On a machine this parallel the count moves
    fastest in the repositories several sessions share, which are the ones a harvest is most likely
    to be asked about.
- **Sibling repos this skill itself wrote to.** A skill self-update (step 6) commits locally and
  reaches nothing until it is pushed and re-installed, so **your skills repo** — whichever one these
  skills were installed from — is a repo the session touched and the one most likely to be
  forgotten, because the edit felt done when it was committed.
- **Paths this session told other sessions to run.** A rule written into an always-loaded
  instructions file, or a `SKILL.md` command block, names a path on this machine — usually an
  installed copy, not the checkout the session was editing. The sweep reports home-rooted paths
  written into files that do not exist; run one of the ones that do. Confirmed 2026-08-29: a session
  deployed a `~/.agents/AGENTS.md` rule pointing at `~/.agents/skills/<name>/scripts/<file>` while
  the installed skill still had no `scripts/` directory, so a machine-wide rule instructed every
  future session to run a file that did not exist. The checkout worked perfectly throughout, which
  is why nothing surfaced it.

  **Only `AGENTS.md`, `CLAUDE.md` and `SKILL.md` are read, because existence cannot tell an
  instruction from a description.** Confirmed 2026-09-04: a harvest of a session whose subject was
  where each coding agent reads its instructions listed ten paths, **all ten false positives** —
  vendor directories for agents not installed here, which the installer deliberately does not
  create, and a docs table recording where three other agents look, which will never exist on this
  machine and is correct content regardless. The cost was never the noise: a section that has been
  all-false-positive once is one the next harvest skims, and the true positive above would have been
  the eleventh line. Spellings of one path now collapse to one row for the same reason.
- **CI, for anything this session pushed.** A green local gate is not a green CI run. The sweep
  reads `gh run list --json`, and reading the conclusion as JSON is the point: `--json` has no exit
  code to lose, so there is nothing for a pipe to take away. Never hand-roll an `until` loop, and
  never watch through a filter — confirmed three times, each by a harvest executing this checklist
  with the warning in front of it, reporting `tail`'s `0` as the run's. **The sweep also lists runs
  on other branches whose head is a commit this session made**, and says when that branch is gone
  from origin. A gitflow session's CI runs on its feature branches' PRs, and the squash merge
  deletes them, so the current branch alone read "no runs" three times in one session on 2026-11-25.
  It read the same way for ten green runs, and would have for a red one merged anyway.
- **Shared stores outside any repo**, if you keep any. `$RESEARCH_HOME` — set it only if you use the
  `research-library` skill — holds clones, caches, anything the session added to a location no
  `git status` covers. The failure is a half-finished convention rather than a missing file — a
  clone without its `SOURCE.md`, or one that failed partway — and it is invisible to every other
  check here precisely because _this_ store is not version-controlled. **Also check the entries the
  session _changed_, not only the ones it added**: a deliberate divergence from the store's shape
  reads as conformant, because the entry is present and its metadata is intact. Confirmed
  2026-08-30: a session deepened a `--depth 1` reference clone to ~436 commits to read a
  dependency's constraint history, which was the right call and left the store holding one entry
  that silently no longer matched its own convention. Record the divergence and why, in whatever
  file that store uses for per-entry metadata.

  **A changed mtime is not this session's work, and this bullet is where that mistake is easiest to
  make**, because the library is refreshed wholesale by one command and cloned into by any parallel
  session. The sweep attributes each changed entry from this session's own commands — the entry's
  directory name, or the `<owner>/<repo>` the URL that created it carried — and prints the rest as a
  bare count. Confirmed 2026-09-07: a sweep called **30 entries** changed, including a whole
  dotfile-manager cluster that was another session's research topic; **five** were this session's,
  and its transcript said which. Do not report a count from this bullet as work the session did —
  the number that matters is the attributed one, and the convention checks above are the part that
  is true whoever made the entry.
- **The plans store, `$PLANS_HOME` — a separate bullet, for a different reason.** Set by the
  `plan-conveyor` skill and absent if you do not use it, in which case the sweep skips this and says
  so. The sweep reports its dirty state and its unpushed commits, and runs `plans.py absorb`
  read-only. Two failures with separate owners: an uncommitted plan is this session's own mess, and
  a plan filed _for_ this repo is another session's gift. **The reason this went unnoticed in a
  skill whose whole subject is unswept state is that both neighbouring bullets appear to own it**:
  the store is a git repository (so the git bullet seems to cover it) and it sits outside every
  working tree (so the shared-stores bullet seems to). Each framing hands it to the other. What the
  git bullet actually misses is **uncommitted** work: an uncommitted plan is not a commit, so no
  ahead-count sees it.

  **Committing and pushing are two findings with two different costs, and only the first is
  urgent.** An uncommitted plan is a live same-machine concurrency cost: `plan-conveyor` puts every
  other session into its add-a-new-file fallback instead of editing, for as long as the dirty window
  lasts. Report that every time, at full strength. **An unpushed one costs off-machine backup and
  nothing else** — the store is the only copy of plans that live in no repo, plus the in-transit
  copy of anything filed `--for` a repo that has not absorbed it, so a disk failure loses exactly
  those. Say that, in those words, and leave the decision with the user, who has already said they
  work from one machine at a time and push before starting elsewhere. Do not write "the store has no
  remote" either — the shareable tier has one and the sensitive tier deliberately does not; a push
  is gated by that skill's content scan.

  [PITFALL: **do not reach for the handoff story, which is the wrong answer nearest to hand.**
  `absorb` reads a local directory and never a remote — no `fetch`, no `pull`, no `ls-remote`
  anywhere in `plans.py`, and `plan-conveyor` says `Network: none` outright — so a filed plan is
  visible to every session on the machine the moment its file exists, whatever the push state. What
  makes the wrong version attractive is that a real cross-session handoff sits right beside it:
  `new --for` writes into the store and the next session in that repo is offered it. "The handoff
  needs the store pushed" is one plausible step from something true, which is how it got stated
  twice in one session without being checked, 2026-09-08.]

  The **repo** ahead-count above is not over-reported for the same reason and should keep its
  urgency: an unpushed repo commit means the change is not in the product and CI has never seen it,
  which is true whatever the machine count. Checked 2026-09-09 rather than assumed, because the two
  rows look alike and one habit applied twice would have demoted both.

  **`absorb` runs here even though `plan-conveyor` already tells every session to run it first**:
  the queue refills for as long as the session runs, because the sessions filing into it run
  concurrently. Measured 2026-08-30 in a session that followed the first-call rule correctly — 4
  plans at session start, 4 more two hours in, and 1 at five hours, that last one a credential
  exposure that sat unread for half an hour. Report a mid-transaction store — uncommitted changes
  that are not yours — rather than working around it; it means another session is actively holding
  that directory.
- **`depends_on` plans whose blocker may have lifted.** The routing filter above parks work owed to
  a mid-restructure repo in a `depends_on`-tagged plan — which stores it safely and gives it no
  trigger. Nothing watches the named repo, so a plan waiting on a repo that has been ready for days
  is indistinguishable from one waiting on a repo that is still busy. The sweep lists the tagged
  plans and their targets; **sorting them is yours**, because the tag carries two meanings that take
  opposite answers. Work parked because that repo was mid-restructure (this bullet's case, and a
  deprecated one now that `new --for <repo>` exists) is answered by that repo's current state.
  `plan-conveyor`' own documented meaning — "sibling repos this plan can't fully land without" — is
  not: the named repo being idle says nothing, because the blocker is a change that repo has not
  made yet, and only reading the plan answers whether it has. Report readiness only for the first
  kind; "seven plans ready" assembled from clean `git status` output is a claim the check never
  made. Confirmed 2026-08-29: eight tagged plans, three sibling repos all clean, and exactly one of
  the eight was queue-shaped. And verify against the working tree rather than the plan's prose — the
  same check that day read "surgery finished" from a clean `git status` and a landed plan, then
  found two modified files a few minutes later.
- **Work the session promised but never verified** — a test tier it added to but never ran, a
  consumer it changed but never swept. "I'll report when it lands" in the last message is a promise
  the harvest has to either keep or retract.
- **Work handed off to another session, and what it blocks here.** This user runs parallel sessions,
  so "another session is doing X, don't touch it" is a routine instruction — and it creates state no
  other check finds: not a process, not git state, not CI, not an unkept promise, but a dependency
  this session is stopped on and deliberately not solving. Name it in the report with what it
  blocks, so the handoff cannot fall between the two sessions. Do **not** re-probe the handed-off
  thing to report its status; that is the instruction being violated one call at a time. Confirmed
  2026-08-28: a session finished its work, could not push because the ssh agent was empty after a
  reboot, was told another session owned that — and the only remaining record of the blocked push
  was the harvest report.
- **Whether a finding is already owned, before reporting it as new.** A sweep that reaches back
  through history or across repos surfaces things this session did not cause, and on a machine
  running parallel sessions the likeliest explanation for a real finding is that someone else
  already found it. Check before escalating: the sibling repos' recent commits and their open plans.
  Report an already-owned finding as _confirmed still open_ and name the plan that owns it — never
  as a discovery, and never by acting on it. Confirmed 2026-08-29: a confidentiality scan returned
  55 hits in published history and was minutes from being reported as urgent, when another session
  had already rewritten both histories, force-pushed, opened a support request for the residue, and
  written all of it into a plan. Several probing calls, and nearly a duplicate alarm, for work that
  was done.
- **What a push here obliges elsewhere.** Every other check is about this machine's own state; this
  is the only category a push _creates_ rather than leaves behind, and it is invisible to all of
  them — the consumer's tree is clean and its CI is green precisely because nothing has changed
  there **yet**. Confirmed 2026-09-05: a session changed the module every gate step in a repo now
  calls, pushed it, and the sweep reported dirty 0, unpushed 0, CI green, nothing owed. By every
  check the skill ran, that session was finished; it was not. That repo's bootstrap is unpinned
  until a version tag exists, so **every consumer's next CI run installs whatever `main` is at that
  moment**, with no consumer-side action and no notice. The trigger was written down — in a file
  nobody had reason to open. The sweep now derives consumers from the machine, the same move `scan`
  makes for private terms: any checkout whose own manifest or bootstrap script names the repo, plus
  that repo's consumer-facing doc where it has one. **Reporting is the whole action** — sweeping a
  consumer means running its tasks in its tree, which is not this session's to do, so it goes in the
  report and the next-session prompt. The skill already knew this shape for exactly one repo, in the
  bullet above about a skill edit reaching nothing until pushed _and_ re-installed; that was the
  mechanism written as a special case.

  **Where that doc states its trigger, the sweep reads it**, and the obligation line fires only when
  this session's changes match it or no trigger can be read. Confirmed 2026-09-18: five consumers
  and "report it and file it" for a push of a CI workflow, docs, plans and a test, none of it under
  the paths the repo's own "When to sweep" section lists. A warning that fires on every push to a
  widely installed repo is one the reader stops reading. The comparison covers files written with
  the edit tools, which the section's closing line says. **And a repo under a temp or job directory
  is not swept at all** — named on one line instead, since a throwaway `git init` in a scratchpad
  degraded three sections and matched its basename, `clone`, as installed by two unrelated repos.
- **Whether this session landed something one of _this_ repo's open plans designed.** The failure is
  a session that builds everything a plan specified, documents it, and never touches the plan: it
  goes on saying `idea` with open questions the code has answered, `absorb` never raises it because
  nothing is terminal, and the next session reading `list` sees live design work. Confirmed
  2026-09-05: two plans were answered by six commits in one evening, the landing session ended with
  no status bump on either, and the next harvest nearly proposed building what already existed. The
  sweep lists this repo's open plans that name a source file this session wrote three times or more,
  **or three or more such files at any count**, and were last touched before the session began,
  ranked by how many they name. The second form is a design plan's shape — it lists what it will
  change, once each — and was added 2026-09-28 after a plan the session had answered outright was
  missed while an incidental `conftest.py` edit was listed. **A prompt, never a gate** — measured
  2026-09-08 across 8 repos and 167 open plans, 43% name a source file that moved after them, which
  is noise, and the subject proxy only brings it to 14%. What is left is structural: a session that
  edits a file makes every plan about that file look stale. `set-status` stays the only thing that
  moves a status. **A file that is the subject of 5+ open plans and 15%+ of them is folded**: rows
  matching only such a file become one counted line, and `--verbose` lists them. Confirmed
  2026-09-26: a setup-repo session's 15 rows became 4 rows and one line, because 11 matched only the
  repo's own config file. The same rule folds a genuinely central file (`plans.py` here, 20%) —
  accepted, since the line still names it, and the session that landed a design knows which plan it
  built. **"This repo's plans" includes its store mirror**, resolved by `plans.py where`. A
  store-routed repo has no `plans/`, and its own design plan used to land under "plans elsewhere"
  while this section printed `none`. Confirmed 2026-11-27, on a plan still at `idea` with six of its
  pieces merged. **A plan this session edited whose `updated:` still predates the session is listed
  whatever it names**: its frontmatter was changed by hand rather than by `set-status`, so both its
  date and its status are suspect.
- **What this session made stale somewhere else** — the reactive bullet above turned around. Every
  other check here asks what is dangling _for_ this session; a plan in another repo describing a
  mechanism this session just replaced is the inverse, and nothing else surfaces it: not dangling,
  not a process, not git state, and the session that wrote it is gone. **The cost is not the stale
  prose but a scheduled measurement whose subject moved**, which emits a confident wrong number
  rather than an error. Confirmed 2026-09-05: a session replaced a repo's gate-output mechanism
  while a plan elsewhere recorded that mechanism as its landed layer 2, with a comparison booked a
  week out against a baseline saved to isolate exactly that layer — a null result there would have
  read as "the change did nothing". The sweep lists plans in other repos and in the shareable store
  naming a source file this session wrote; they are **candidates, not a verdict**, on the same
  footing as `depends_on`, because a plan naming `quality.py` may be about something else. This
  repo's own `plans/` are not searched — a session is already reading those, and including them
  turns an edit to a well-discussed file into a page of true-but-useless rows. **Nor is a name every
  package has its own copy of** (`__init__.py`, `pyproject.toml`, and the like, printed as
  `not searched`) — the lesson the written-paths check above learned first. Confirmed 2026-09-13: 22
  of 24 rows matched only those two names, and the two real rows sat below them. **And a plan
  elsewhere counts only if one of its paragraphs names the file's repo too**, unless the plan lives
  in that repo's checkout or store mirror: the subject is this repo's `ci.yml`, not any file called
  that. Re-run 2026-09-26 on a session that changed `setup.toml`, `ci.yml` and `util.py` in the
  machine's setup repo: 19 rows by basename, 4 with the rule, and each of the 4 was about that
  repo's files. The trade is a plan that refers to the repo only obliquely, which the section's own
  `limit:` line states.
