---
status: in-progress
updated: 2026-12-28
---

# Stale sessions closed at once

## Context

Four finished sessions rested 7 to 22 hours: the user had typed into them, the driver asked whether
to close, then `rest --for` hid them and `wait` said nothing twice. The user, 2026-12-28:

"if we need decisions, or have leftovers, and the sessions are best closed because we might carry
over a lot of context we don't need, it's better to close the sessions and leave the work to crowley
to surface. keeping sessions around makes it much harder for me to gauge how spread out the work is
and how much parallel work is going on, and the orchestrator also loses context after a while [...]
the goal is to minimize the time it takes to close a session that isn't blocked by me. this improves
measurements as well as slots [...] we might think we have many sessions going when most are idle,
so that kind of detection might need analysis." Also: "i recall you asked me to confirm something in
another non-orchestrator session from time to time, so we need to account for those situations
somehow. [...] push back on antyhing that would make the system worse."

## Measured, 2026-12-28

- 27 Claude Code sessions ran on the machine: 15 busy, 12 idle. Most idle ones the user opened.
- Of the sessions this script started and that were open and running (17): 8 driven ones worked, 2
  rested until a merge, 3 counters rested or had stopped, 1 counter and 1 handed one worked, 2
  handed ones were gone.
- The limits count busy sessions only, so closing an idle one frees no slot. It helps the user's
  overview and the driver's context.
- Herdr's API reports no unsent typed text, so no guard can look for it.

## Recommended direction

- [x] A rest without a branch expires after four hours, with or without a LEFT list.
- [x] `room` and `job` lead with the exact `close` command for a finished session.
- [x] `start` refuses while a finished one is neither closed nor resting.
- [x] `room` counts started sessions that work, ask, rest and are idle.
- [x] SKILL.md: finished, or waiting only for the user, means closed at once. The question goes to
      `ask`, leftovers to a plan, `reopen` brings the conversation back. `rest` is for a merge or
      work elsewhere. A dialog only its own tab can answer: tell the user the tab's name, do not
      close.
- [ ] Rationale entry (written), gate, push, CI green, report to "plans".

## Where it stands

- The path fix is merged (671455c). Main's Linux CI is red from a720456 (`tests/unit/test_desk.py`,
  `test_after_an_update_the_page_is_served_by_the_new_code`); "plans" was asked who mends it.
- The steps above passed `inv quality.related`.
- `decision-ledger` mended the red Linux run (6c6ffb6). The second job is pushed (ff9468c), CI
  watched.
- The keeper rename is pushed (5261b24) and the tabs of the running keepers (win-configs,
  power-user-linux-setup, herdr-tsukimori) are renamed. CI is green on Linux and Windows.
- Left: installing the user-wide copy (`inv ai.update-skills`, another repo's task, asked of
  "plans"). Until then the installed script writes the old words and the old tab sign.

## Next job, after this one

- [ ] The user, 2026-12-28: "let's rename counter to Keeper with the key". In
      parallel-agents-taudelta and wherever else it shows, "counter" becomes "keeper" with 🗝️: tab
      titles, `sessions.py` words and output, docs, tests. The old command word stays as an alias
      for running sessions. Running tabs are renamed. Report when merged and installed.

## Open questions

- A session the user typed into stays open until the user has seen its last reply (`typed_reasons`).
  [DECISION: Crowley carries it, by the user's words above: "it's better to close the sessions and
  leave the work to crowley to surface". `close` and `tidy` put it there; where Crowley cannot take
  it, the session stays open.]
