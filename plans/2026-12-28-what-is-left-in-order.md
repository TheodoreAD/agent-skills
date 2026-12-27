---
status: in-progress
updated: 2026-12-28
---

# What is left in order

## Context

The user, 2026-12-27: "don't we have a lot more plans left behind to see about that are also about
the game sytems and the tooling?" and "i'm more in the mindset of getting the tooling very well done
so i can get that out of the way, especially for the orchestration and herdr, the testing and so
on."

Every open plan of this repo was checked against the code and `git log` on 2026-12-28. This plan is
the order to take what is left in. A name below is the part after the date; `plans.py list` and
`search` find it. _(store)_ marks a filed plan, still in the plans store. Game plans are in the
game's repo and are not ordered here.

## Order

### 1. Testing: the gate first, since all later work runs through it

1. `upgrade-to-repo-tasks-0-18-0` _(store)_: this repo is at v0.16.1.
2. The Bash audit's missing rows, one batch: `session-view-omits-sed-i`,
   `session-bash-audit-measures-rg-grep-letter-collisions`, `session-rule-adherence-evidence`.
3. `scan-friction-on-a-worktree-branch`: the sweep's half.
4. `what-a-save-before-compaction-prevents-and-at-which-limit` _(store)_: the harder task and its
   run, at most $25, after the 2026-12-28 06:00 reset.
5. `tools-about-tools-become-one`: five steps.
6. Small: `layer-2-was-replaced-after-the-parent-plan-recorded-it`, `a-piped-gate-that-cannot-lie`
   (measurements), and the Testing list in `loose-ends-from-retired-plans`.

### 2. Herdr: cheap, and it stops agents repeating mistakes

1. One pass over the herdr-mods skill: `herdr-mods-facts-from-a-large-scene`,
   `herdr-skill-what-subagent-files-and-scrolling-do` (rule 5 there is wrong today),
   `herdr-shared-state-and-local-storage` _(all store)_.
2. `herdr-remote-added-machine-can-type-into-its-parent-terminal` _(store)_: needs the user first.
3. `what-needs-the-user-and-where` _(store)_: steps 2 and 3 are built; left are the same number in
   Herdr, asking only on Crowley, and removing the old ask cards.
4. `herdr-lessons-not-yet-proven`: each when next in hand.

### 3. Orchestration

1. `workshops-and-a-head-office`: run the one-week trial, then keep or change the rule.
2. `keep-what-a-later-study-of-the-sessions-needs`: the archive. Every week without it loses
   records.
3. `worktree-aware-new-commit-and-ledger` _(store)_: `new` is refused from a subagent's worktree.
4. `progress-handoff-and-claim-commands`, `live-state-stale-and-status-vocabulary` _(store)_: check
   first what Crowley and `sessions.py` already cover.
5. Dated, about 2027-01-08: the recounts in `how-one-person-works-with-many-agents`,
   `agents-stay-in-their-repo-and-two-ways-to-orchestrate`, `how-well-plan-conveyor-works-for-us`
   _(store)_, `leftovers-clean-themselves-up`, `closing-reviews-what-agents-made`.
6. Owed checks: `a-driver-takes-over-lean` (one measurement), and the Orchestration list in
   `loose-ends-from-retired-plans`.
7. `source-control-workflow-skills-and-library`, `repo-skill-installs-across-the-family`.

### 4. Plan tooling

1. Leaks first: `absorb-copies-private-source-repo-into-public-repos` _(store)_,
   `new-for-writes-an-absolute-source-repo`.
2. Daily friction: `plan-conveyor-slow-git-reads-as-no-repository`,
   `filing-a-plan-faster-and-never-uncommitted`.
3. `an-idea-that-nobody-takes-ends`,
   `migrate-keeps-depth-reads-the-conversation-and-checks-currency`.
4. Later: `retire-check-batch`, `plan-index-generator-and-split`,
   `work-tracker-references-and-retired-plans` _(all store)_,
   `a-retired-plan-may-never-have-owned-what-cited-it`, `private-content-flow-detection`.

### 5. Crowley

`crowley-moves-out` waits for the game to change over, with
`one-desk-for-deciding-and-handing-out-work` _(store)_ steps 4 and 5.

### 6. Research, skills and publishing

- Research library: `two-traps-found-on-a-design-job`,
  `research-library-fails-certificates-on-some-hosts`, `research-library-roots-follow-ups`,
  `research-library-steam-reviews-and-fetch-failures` _(all store)_,
  `web-fetch-instead-of-clone-is-unmeasured`.
- `pr-and-release-text-read-by-its-readers`, `repo-pitch-the-page-behind-the-line` _(store)_,
  `pr-scribe-after-the-first-release`, `pr-scribe-further-kinds`,
  `herald-groups-the-steps-of-one-feature`.
- `skill-risk-ratings-are-user-facing-and-unwatched`, `repo-presentation-and-pitch-skill`,
  `all-our-tools-as-one-living-thing`, `our-skills-with-other-agents` (due about 2027-01-27),
  `stub-authoring-skill`.

## Needs the user

None of this blocks sections 1 to 4 except where said.

- **Herdr:** may a machine added to Herdr type into its parent's terminal, or is it cut off
  (`--no-parent`)? A second PC and a passphrase key, to prove two lessons.
- **Orchestration:** should Opus sessions compact at 400k instead of 600k
  (`one-system-for-plans-harvest-and-orchestration`)? Where should the session archive live, and are
  transcripts copied or kept longer? Verdicts on the counter trial, and after 2027-01-08 on one
  entry point per project.
- **Old scratch folders:** yes to removing them (23.6 GB when measured), if not already said.
- **Crowley:** is his repo public or private, and who installs him? Yes to converting the game's
  decisions, if not already said.
- **Publishing:** send the two GitHub Support purge requests or drop them
  (`github-support-cache-purge`); purge private repo names from history or leave them
  (`history-still-names-private-repos`); dispute the scanners' skill ratings or not.
- **Later:** which trackers (`work-tracker-references-and-retired-plans`), the open questions of
  `source-control-workflow-skills-and-library`, the storefront choices of
  `repo-presentation-and-pitch-skill`.
- **On the Linux machine:** `transcript-measurements-to-run-on-the-linux-machine`,
  `published-history-holds-machine-identifiers`, `repo-skill-installs-across-the-family`.

## Finished, waiting to be retired

- **Filed, so not yet markable** (`set-status` refuses until absorbed):
  `one-full-test-run-per-push`, `frontmatter-that-does-work`, `the-flow-of-long-unattended-work`,
  `a-decision-ledger`, `agents-stay-in-their-repo-and-two-ways-to-orchestrate` (recount left),
  `how-well-plan-conveyor-works-for-us` (recount left), `our-own-tool-for-deciding`,
  `crowleys-makeover`, `decisions-set-reads-ask-as-asked-by`,
  `library-cleanup-single-primary-and-dead-files`, `library-roots-project-lenses-and-backups`. Their
  tails are in the plans; carve them at retirement.
- **Cited by code or docs, so the citation moves first:** `repo-tasks-consumer-sweep`,
  `one-desk-for-deciding`, `the-desk-is-called-crowley`, `session-harvest-complete-review`, and,
  still marked in progress over one open item each: `research-library-clone-size`,
  `package-health-release-files`, `store-mirror-keyed-by-repository`,
  `plan-conveyor-progressive-disclosure-and-behaviour-evals`.
- **Attachments or a step still to run:** `deterministic-plan-commits-and-migration`,
  `a-driver-takes-over-lean`.

## Progress

- [x] statuses checked against code and `git log` (two read-only agents; the big plans were read by
      heading and section, not end to end)
- [x] statuses applied
- [x] 18 finished repo-held plans retired, open items in `loose-ends-from-retired-plans`
- [x] order written
- [ ] after the 2026-12-28 06:00 reset (the head office's word: full gates had jammed the test
      queue, so mine was stopped): `git fetch`, rebase on `origin/main`, `inv quality.precommit`,
      `plans.py scan --mode outgoing`, push this branch to `main`. `dprint check` passed on
      `plans/`; the scan was clean at 89% of the week; the tests have not run.
