---
status: idea
updated: 2026-12-27
---

# Absorb carries private repo names into a public repo

## Context

2026-12-27: six plans absorbed into this public repository each had a `source_repo:` line naming the
repository they were filed from, and four named a private one. `absorb` moves the line as it is, so
only the scan before the push caught it, after the plans were already committed.

## Recommended direction

`absorb` into a repository that is or may become public replaces a `source_repo` that names a
private repository with "a private repository", or says so and leaves the file where it is.
