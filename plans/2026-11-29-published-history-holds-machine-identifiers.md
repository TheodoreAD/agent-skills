---
status: in-progress
updated: 2026-11-29
---

# Published history holds machine identifiers

## Context

The scan gained this machine's hostname and OS username as terms on 2026-11-29, in `4490d0d`, and
its first runs over published history found two things the global rule forbids in a public repo.
Neither value is written here. The commands below reprint them, and the evidence is local.

1. **agent-skills: the Linux machine's OS username, in home paths.** It appears 55 times across
   about 30 commits since 2026-09-04: evidence lines in plans absorbed from other sessions, a test
   fixture, and a `.claude/settings.json` that `fe68055` later removed. Today's absorb commit
   `c3453bd` added two. Four tracked files still carry it: `tests/unit/test_audit.py`,
   `plans/2026-09-26-sweep-has-no-row-for-public-commits-without-a-scan.md`,
   `plans/2026-11-25-harvest-ci-check-misses-pull-request-runs.md` (retired) and
   `plans/2026-11-27-harvest-open-plans-check-misses-store-mirror.md` (retired on 2026-12-26).
   `scan` cannot catch this from the Windows machine, because the username belongs to the Linux
   machine. Only `[private] extra` covers it here.
2. **power-user-linux-setup: this Windows machine's hostname**, twice in its published history, as
   an SSH key's name in a sentence one commit added and a later one rewrote.

```shell
git log --all --format='%h %ad %s' --date=short -G '/home/[a-z][a-z0-9_-]+/'   # in agent-skills
python3 skills/plan-conveyor/scripts/plans.py scan --mode history --path ../power-user-linux-setup
```

A hit in pushed history is a purge decision for the user, never an edit. Redacting the tree changes
nothing about what is published. power-user-linux-setup already has a plan for this decision,
`plans/2026-08-28-published-history-purge.md`, which lists this repo in its `depends_on`.

## Open questions

Decided by the user 2026-11-29: **stop it recurring and leave published history as it is**, with no
purge. Both questions this plan opened are answered by that.

- **Done on the Windows machine, 2026-11-29:** the Linux username is in this machine's
  `[private] extra`, so `scan --mode staged` here now catches it. The four tracked occurrences read
  `/home/me/`. A later `scan --mode tree` found three more in plans, in Claude Code's encoded
  transcript-directory form (`-home-<user>-projects-…`), which the `/home/<user>/` search above does
  not match. They read `-home-me-` since 2026-11-29. Search with the scan, not that regex.
- **Left for the Linux machine:** add this Windows machine's hostname to that machine's
  `[private] extra`. It is a config edit on a machine this session cannot reach. That is the one
  step left before this plan can retire.

## Recommended direction

- **Stop the recurrence first; it costs nothing.** Do the `[private] extra` entries on both
  machines. Replace the four tracked occurrences with `~/...` or a placeholder such as `/home/me/`,
  which the fixtures elsewhere already use.
- **Leave the purge for its own decision, made in power-user-linux-setup's existing purge plan**, so
  both repos' histories are rewritten in one coordinated pass if at all.
