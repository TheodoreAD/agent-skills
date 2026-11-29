---
status: idea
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
   `plans/2026-11-25-harvest-ci-check-misses-pull-request-runs.md` and
   `plans/2026-11-27-harvest-open-plans-check-misses-store-mirror.md`. `scan` cannot catch this from
   the Windows machine, because the username belongs to the Linux machine. Only `[private] extra`
   covers it here.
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

[NEEDS CLARIFICATION: purge the history of either repo or both (a rewrite, a force-push, and asking
GitHub to expire the old objects), or accept what is published and only stop it recurring?]

[NEEDS CLARIFICATION: add the Linux username to `[private] extra` on this machine, and the Windows
hostname to `[private] extra` on the Linux machine, so `scan --mode staged` catches each machine's
names from the other one?]

## Recommended direction

- **Stop the recurrence first; it costs nothing.** Do the `[private] extra` entries on both
  machines. Replace the four tracked occurrences with `~/...` or a placeholder such as `/home/me/`,
  which the fixtures elsewhere already use.
- **Leave the purge for its own decision, made in power-user-linux-setup's existing purge plan**, so
  both repos' histories are rewritten in one coordinated pass if at all.
