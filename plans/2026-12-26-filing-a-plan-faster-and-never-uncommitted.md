---
status: idea
updated: 2026-12-26
---

# Filing a plan for another repo: faster, and never left uncommitted

## Context

Three findings about filing plans from the review of `session-harvest`, two of them carried over
from the now retired `2026-12-23-session-harvest-how-it-works-and-speed.md`.

## Evidence

- **Left uncommitted.** One of three close-outs in a behaviour test (2026-12-26, Sonnet) filed a
  plan with `new --for` and did not commit it in the store. SKILL.md of session-harvest says
  "committed in the store at once", and the session's report did not mention it.
- **`absorb` took 6.0 s** in one of two calls on the Windows PC (2026-12-23, one run). [UNVERIFIED:
  why. It was not looked into.]
- **Eight plans took about a minute** to commit in the store the same day, 7 to 9 s each: every
  `plans.py commit` scans and pushes by itself.

## Recommended direction

1. Let `new --for` with a `--body` commit the plan by itself, since it is complete then. Without a
   body it prints the commit command as its last line.
2. Find out what `absorb` does in its 6 s.
3. Let `commit` take several new plans, each still its own commit, with one scan over all and one
   push.
