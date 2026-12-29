---
status: idea
updated: 2026-12-28
---

# Loose ends from retired plans

## Context

What was still open in plans that were retired on 2026-12-28, one list per area. Each line names its
plan, which `plans.py archive --show <file>` reads back. A line is given to somebody or struck; this
plan goes when none is left.

## Testing

### From 2026-09-05-a-piped-gate-that-cannot-lie.md, retired

- [UNVERIFIED: that the option survives into a live session end to end. The invocation line and the
  snapshot's additive `setopt` list both say it does, and the probe ran under a bare `setopt` in a
  child zsh, but no session has run with the `~/.zshenv` snippet deployed. First check after deploy:
  `setopt` in a Bash call lists `pipefail`; then `(exit 3) | tail -1` reports exit 3 in the tool
  result.]
- [UNVERIFIED:]
- The week-after `audit.py --compare` for layers 1 and 2, on the Linux machine; the output volume of
  plans.py.

### From 2026-09-05-quiet-gate-changes-what-the-instruments-see.md, retired

- Take a fourth audit baseline: all three predate the pattern anchoring of 2536d38.

### From 2026-09-07-research-md-table-prints-the-rates-it-corrects.md, retired

- Where sample 8's row in the masked-gate table came from (the transcript has probably expired).

### From 2026-11-08-bash-audit-heredoc-row-counts-sanctioned-rewrites.md, retired

- [UNVERIFIED: the rows' counts over a real Bash corpus. The Windows machine's sessions use
  PowerShell, so its transcripts hold almost no Bash calls. Run `audit.py --days 30` on the Linux
  machine and read the three rows' samples.]

### From 2026-11-25-harvest-ci-check-misses-pull-request-runs.md, retired

- [UNVERIFIED: the original repro, the sweep of a session in that gitflow repo, on the Linux
  machine, after `skills update -g` there. That repo is not cloned on the Windows machine where this
  was built.]

## Research

### From 2026-09-07-research-library-clone-size.md, retired

- [NEEDS CLARIFICATION: does `add` take a **path**-based `--sparse` at all? The saving on
  `nodejs/node` is a 6x lever and the cost is that a grep silently does not see the excluded
  directories — silent, which is the failure mode this corpus weighs heaviest. Still open, and
  deliberately separate from the type-based exclusion below, which is safe by construction and hits
  an almost disjoint set of entries. A middle answer worth testing: allow it, record the excluded
  paths in `SOURCE.md`, and have `check` report any entry whose checkout is partial, so "the grep
  saw everything" is never assumed.]
- The Linux machine's real library has not run through the new refresher.

### From 2026-09-27-package-health-release-files.md, retired

- [UNVERIFIED: how often sessions still hand-roll the PyPI fetch after `package_health.py` landed. A
  rough `rg` for `curl…pypi.org/pypi/` over `~/.claude/projects` matched around 170 transcripts on
  2026-09-27. That count is contaminated, because the home `AGENTS.md` rule text contains the same
  string and is loaded into sessions. Measure it with `session-bash-audit` or `skill-fitness`'s
  repeated-script mode, counting Bash tool-use commands only.]
- [UNVERIFIED: a monorepo's releases list mixes packages — `biomejs/biome` interleaves
  `@biomejs/js-api@6.0.0` with the CLI's — so its cadence counts all of them. Not handled; a filter
  by tag prefix is the obvious fix if it misleads in practice.]
- [UNVERIFIED: what crates.io does without a `User-Agent`; the script always sends one.]
- The monorepo release cadence mixes packages; crates.io without a User-Agent is untried; the aider
  entry needs `package:` set by hand.

### From 2026-12-12-research-library-wiki-mirror-export-and-dossier.md, retired

- Not tried: hard links, Fandom/Miraheze/wiki.gg live, a live `dossier.py gather`.
- The game repo's tasks/games.py can shrink to a wrapper over dossier.py.

### From 2026-12-25-research-library-closed-pages-and-slow-drives.md, retired

- A configured root that hangs still blocks; `screenshots` has no --despite-robots; UESP, wiki.gg
  and non-English Wikipedia are not in DOCUMENTED_APIS; no behaviour scenario for closed pages.

### From 2026-12-26-research-library-page-hang-and-url-crash.md, retired

- The page hang was never reproduced and RENDER_LIMIT has no test.

### From 2026-12-27-research-library-asset-colon-on-windows.md, retired

- Not tried against Commons itself, nor `--resume` of a Linux-made entry with such names.

## Orchestration

### From 2026-12-25-closing-reviews-what-agents-made.md, retired

- [UNVERIFIED: that `/clear` is why a folder is used under a later session's id. It was inferred
  from who wrote where. The design holds either way, since it never takes the id as proof.]
- [UNVERIFIED: a review in a real close, with its cost in tokens and minutes. `list` and `check`
  take 1 to 2 seconds on this repo's own session. Three real closes after the merge give the rest.]
- [UNVERIFIED: macOS, for the profiles and for the script.]
- Step 7, about 2027-01-08: compare the numbers, move the reasons to session-harvest's rationale.md.

### From 2026-12-25-leftovers-clean-themselves-up.md, retired

- [NEEDS CLARIFICATION: which ignored folders each repo can make again is for its owner to say, in a
  `.worktree-rebuildable`. Without one, a worktree with a single ignored config file stays. The
  driver knows the repo concerned.]
- [UNVERIFIED: a removal in a real repo. All were in temporary folders, one of them through
  `checkpoint.py` with the machine's real sessions and processes. The first real run waits for the
  driver's review.]
- [DEFERRED: branches `worktree-*` that are merged and whose worktree went another way. Only the
  branch of a worktree removed here goes with it.]
- [DEFERRED: moving agents' worktrees out of the repo's folder, so that nothing that walks the repo
  meets them. The harness puts them there; look at whether its setting allows another place.]
- Step 7, about 2027-01-08: count the lines of leftovers.jsonl.

### From 2026-12-23-many-cheap-agents-and-a-shared-limit.md, retired

- [UNVERIFIED: `room` with real agents on Linux and macOS. CI runs its tests on Linux and Windows,
  but the count was compared with real agents on Windows only.]
- Haiku roles on more than two documents, and whether 8 is the right machine limit.

### From 2026-12-26-a-driver-hands-over-and-one-ledger.md, retired

- [UNVERIFIED: that a session renamed or started as "Main" beside another "Main" is reached by its
  address, and that background commands of the old one do not end with its tab.]
- [UNVERIFIED: that a session's `total_cost_usd` includes its subagents' cost.]
- [UNVERIFIED: the address `driver` prints works on Linux.]
- [DEFERRED: a process that stays while the wait on it changes hands (the decision page's listener)
  has no place in the handover.]
- [DEFERRED: Herdr's exit notices still go to the old driver.]
- [DEFERRED: the user wrote three times into the old tab; a sign there, "handed over to X, write
  there", would help.]
- [DEFERRED: a time written from memory was wrong five times in an evening; print the clock where a
  time gets written down.]
- [DEFERRED: `job` lists the old driver's unfinished background commands by id alone; give the
  command or its description.]
- [DEFERRED: `room` and `start` count a session as an expensive agent at work while it only holds a
  background command (a CI watch blocked a start for minutes; `claude agents --json` said busy,
  ListAgents said shell). If the two cannot be told apart from the JSON, say so in the refusal.]
- [DEFERRED: `close` ends a tab and Herdr then tells the starter "exited (exit 1)", which reads like
  a failure.]
- [UNVERIFIED: `total_cost_usd` includes what a session's subagents cost.]
- [UNVERIFIED: the address `driver` prints works on Linux.]
- [DEFERRED: a test that reads `harvest.py`'s `TASK_RE` (and `plans.py`'s `TRANSCRIPT_TASK_RE`)
  against the opening words `sessions.py` writes, and fails when they part. After pull request 2 is
  merged into this branch.]
- Herdr exit notices still go to the old driver; `close` reads like a failure; `room` still counts
  some waiting sessions as expensive.

### From 2026-12-26-the-driver-settles-its-sessions.md, retired

- Live tries still owed: `wait` over a real merge, question and typed words; `close` on a gigabyte
  worktree; `adopt` and `job` after a compaction; all of it on Linux.

### From 2026-12-26-the-orchestration-skill-is-blocked-by-its-audit.md, retired

- [UNVERIFIED: whether `skills add` without `--yes` stops an agent on a high or medium rating.]
- [UNVERIFIED: that this moves Socket's rating, and that Herdr's machine link works through it.]
- [UNVERIFIED: that any of these lowers a rating. The scanner names behaviour, not sentences.]
- herdr-remote's `hc-via-b64` still uses `eval`; read the skills.sh rating of the reworded text.

## Plans

### From 2026-09-28-store-mirror-keyed-by-repository.md, retired

- [UNVERIFIED: that every host this machine uses (GitHub, a Bitbucket Server instance, Azure DevOps)
  matches repository paths case-insensitively. It does not block shipping — the "ignoring letter
  case" note and the `doctor` check make a wrong assumption visible instead of silent — but it
  belongs in the design rationale once checked.]

### From 2026-09-22-deterministic-plan-commits-and-migration.md, retired

- [DEFERRED: **the raw-git fallback has not been re-measured.** 88 `git commit` and 42 `git add` /
  `git rm` calls naming plan paths sat within two Bash calls of a `plans.py commit` — the
  shared-index hazard reopened by hand. The messages and the verification either side of the call
  were two of the reasons for reaching past it, so the right next step is to re-run the audit after
  this change rather than to add anything.]
- [DEFERRED: **the gate runs in the wrong order.** 95 `inv quality.precommit` calls came _after_ a
  `plans.py commit` against 42 before it. The first reading of that — sessions committing before
  gating — does not survive its own check: of the 95, only **2** re-committed the same plan, while
  89 went on to commit a _different_ one, which is a batch rhythm rather than a mistake. The real
  evidence is elsewhere and is weaker but genuine: `power-user-linux-setup` carries four reflow-only
  cleanup commits against plan files (`e79bb6b`, `7869a38`, `f195fef`, and `ddec24d`'s tail) and
  one, `bb74cce`, whose subject records "4 dprint-shaped CI failures". The cost is paid a push
  later, not a call later, which is why the transcript window could not see it. Whether `commit`
  should run the repo's gate itself still has its objection — it would make a plan commit in the
  store run a work repo's toolchain, which is what the store exists to avoid.]
- [UNVERIFIED: the 97% is strong evidence of practice and weaker evidence of necessity. Every one of
  those bodies was written when the author had to write the whole message anyway, so the marginal
  cost of a body was near zero; now that the subject is free, the rate might have fallen on its own
  without anything being lost. Two things argue it would not. A body's vocabulary is a median 73%
  already present in the plan it commits, so most of them are restatement — and restatement _at
  `git log` speed_ is exactly the artifact being asked for, since the alternative is opening forty
  files. And the retirement case is not restatement at all: the file is gone from the tip, so the
  commit is the only thing there. Settling this properly means re-measuring the rate after the rule
  ships.]
- [UNVERIFIED: **and the sharper version of that, raised by the user: the 97% came from agents
  writing whole messages after `-m`, never from anyone writing a `--why`.** So the open question is
  not only whether the rate holds but whether the _quality_ does, and there is a mechanism for it
  not to. `-m` reads as "write a commit message", which a model has enormous priors for; a flag
  named `--why` with a placeholder reading "the reason" reads as a sentence fragment. The wording at
  all three prompts now states the body standard for exactly that reason, but the only evidence
  either way is five `--why` bodies written in the session that designed the flag — 257 to 1,156
  characters against a corpus median of 716 for repo-held plan commits. Comparable, and worthless as
  a sample: self-selected, primed, and the thinnest of them was the first one written. Re-measure
  body length **and** whether bodies still name an alternative, which is the part a thin one drops
  first. **First independent re-measure, 2026-09-26: holding, n=4.** Every derived-subject plan
  commit after `6f3e22c` (2026-09-22T21:09) across the personal repos and the store, excluding the
  designing session's and the measuring session's own: `59e2dc6` 1,524 chars, `6ba5bb5` 1,118,
  `e5030a0` 412, `f8f134e` 187. Median 765 against the corpus's 716, and all four name what they
  beat or left open ("one up-front guard rather than the restructuring the entry expected"; a 3.14
  config run as the control, "Pylance is not covered"). The shortest is short because its change is
  one clause, which the standard allows. Stays open: four bodies from two sessions is a direction,
  not a rate. Re-run the same query at ~20.]
- Re-measure the raw-git fallback and the commit body rate (body_measure.py, in git history);
  whether `commit` should run the gate.

### From 2026-12-26-scan-does-not-know-private-repo-names.md, retired

- `scan` does not know the names of skills that exist only in a private repo.

## Crowley

### Seen on 2026-12-29 while unsure advice was put on the joint screen

- The browser suite once ran 27 green and one error: the setup of a film case failed with "Response
  has been disposed", raised by the `**/status` route of the test before it
  (`test_an_open_page_renews_itself_after_an_update_but_not_under_the_pen`), whose page had closed.
  Seen once, under load; not repeated.

### From 2026-12-25-one-desk-for-deciding.md, retired

- [DEFERRED: claims pushed to the remote, so that two computers cannot take one number. Reopen it
  when a second computer asks questions in the same repo.]
- Not tried: Linux, a non-Chromium browser, sessions waiting in earnest; measure plan-conveyor's
  description against its neighbours. The game's change-over is in `crowley-moves-out`.
