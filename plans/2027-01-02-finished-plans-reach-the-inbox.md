---
status: landed
updated: 2027-01-02
source_repo: ~/plans
source_session: 5f51a623-1d91-46b7-a6a5-44caa2621db9.jsonl
source_moment: 2027-01-01T23:46:00Z
source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact
---

# Finished plans reach the inbox

## Context

The user, 2027-01-02, answering whether agents may clear away finished plans: "agents may retire
plans, but they need to follow all the procedures to make sure we don't leave behind useful info if
it's not in our docs/skill references/vaults/etc. Also, the done items should be in the inbox, if we
don't do that already, to make sure we can reopen them if needed."

## Recommended direction

- Retiring by an agent always goes through `guide retire`: useful content moved first.
- A finished or retired plan shows in Crowley's Inbox as a thing to accept, with a way to reopen it
  (the plan restored from git, status set back). No answer means it stays retired.
- First check what Crowley shows for finished work today; build only the gap. Many finished plans at
  once must not flood the Inbox: one card that lists them.

## What was built, 2027-01-02

Crowley showed nothing for finished plans before. Now one Inbox card, "N finished plans", lists per
repo those that ended in the last 14 days, landed, abandoned, superseded or retired
(`scripts/desk_done.py`). "Accept" moves the card to the Archive. "Reopen" is kept as a wish that a
waiting session takes (`crowley.py take p-<mark>`), which restores the file or its earlier status
and leaves the commit to that session.

Live the same night, reinstalled: one row, 326 plans on the first card, and no open card gone on any
desk.

[DECISION: 14 days back, so that the first card does not list a whole history; `DAYS` in
`desk_done.py`.] [DECISION: the page writes into no repo, so a reopen waits for a session, as an
answer does.] [DEFERRED: a plan retired longer ago than 14 days is reopened by hand,
`guide retire`.]
