---
status: idea
updated: 2026-12-28
---

# What is left in order

## Context

The user, 2026-12-27: "don't we have a lot more plans left behind to see about that are also about the game sytems and the tooling?" and "i'm more in the mindset of getting the tooling very well done so i can get that out of the way, especially for the orchestration and herdr, the testing and so on."

This plan orders what is left in this repo: orchestration, Herdr and testing first, with what each needs from the user kept apart. Statuses come first: every open plan is checked against the code and git log, and what landed is retired (repo-held only; filed store plans stay in the store, since other sessions work from them).

## Progress

- [ ] verify the statuses of all 103 plans (two read-only agents, verdicts in the session's scratchpad)
- [ ] apply the statuses, repo-held then store-held, committing in small steps
- [ ] retire the landed repo-held plans (`plans.py guide retire`)
- [ ] write the order below
- [ ] gate, scan, push
