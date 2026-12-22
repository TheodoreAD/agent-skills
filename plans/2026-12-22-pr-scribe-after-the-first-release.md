---
status: idea
updated: 2026-12-22
---

# pr-scribe: what the first real release left open

## Context

herdr-tsukimori v0.1.0 (2026-12-22) was the first release made with pr-scribe, release-herald and
repo-tasks' gitflow tasks together. It went through. These are the leftovers, none of them urgent.

## Open questions

- [NEEDS CLARIFICATION: does the warning "commands are listed under `Ran:` but no `Verified:`
  trailer carries them" make sense on a release? `check` and `merge` gave it on the real release
  pull request and exited 0. A release's list of what ran is its own, but its members' `Verified:`
  trailers stay in their squash commits, and nothing asks a release author for one.]
- [UNVERIFIED: a release whose branch holds a commit made without a pull request that declares an
  `Impact:`. `direct_commits` lists and counts it; tried on a local repository only.]
- [UNVERIFIED: a dependency bump opened by a real bot. Tried on made-up branches only.]

## Recommended direction

Drop the warning for a release in `_check_trailers`, unless its author gives a reason to keep it.
For the other two, look at the first real case and close the item.
