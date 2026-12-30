---
status: landed
updated: 2026-12-30
source_repo: # a private repo
source_session: aa1dbfea-e98f-43c1-91e6-925dbf26f709.jsonl
source_moment: 2026-12-30T08:13:00Z
source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact
---

# Harvest scan times out on merged history

session-harvest's `harvest.py sweep`, seen 2026-12-30: the confidentiality scan of a session's
commits to a public repo timed out after 90 s. The range ran from the session's first commit to
HEAD, 258 commits, most of them merged in from the integration branch, not the session's own (it
made some dozens). It reports 'not a clean result' and gives no next step. Wanted: scan only the
session's own commits, or name the command that scans the unpushed range
(`plans.py scan --mode history --range origin/<branch>..HEAD`).
