---
status: landed
updated: 2026-12-30
---

# Absorb does not scan what it brings in

## Context

2026-12-30: `plans.py absorb --apply --only <file>` moved a filed plan into this public repo, and
its body named a private repository. The absorb and its commit went through without a word; only
`scan --mode outgoing` before the push caught it, and the unpushed commit had to be rewritten.
Another plan filed for this repo covers the frontmatter's source repo; this is the body.

## Recommended direction

`absorb` runs the scan over what it is about to bring into a public repo, and says the hits, with
their lines, before the file is committed.
