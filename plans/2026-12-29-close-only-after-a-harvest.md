---
status: in-progress
updated: 2026-12-29
source_repo: ~/plans
---

# Close only after a harvest

## Context

The user, 2026-12-29: "i don't want to reopen any session myself, ever. you can put that into the
rules. orchestration shouldn't close sessions that might still have useful things inside." And: "
shouldn't we close opus sessions as soon as their complex task is done instead of continuing there?"

`close` checked the LEFT list and the review of files outside the repository, not that a harvest had
run. Of 31 driven sessions closed by that day, 5 had not invoked session-harvest.

## As built

- `close` refuses, and `tidy` leaves open, a session that has not run session-harvest since its last
  work, and says what to send it. Only where that skill is installed. `--unharvested '<why>'` closes
  it all the same. "Since its last work": asked for more after the harvest (by the user or another
  session) and then edited a file or committed.
- The skill says that the user never reopens a session, that a session the user opened is asked to
  harvest before anybody proposes closing it, and that an Opus session closes once its hard part is
  written down.

Not seen: work done after a harvest by shell commands alone, without a commit.

## Steps

- [x] The check, its tests, the skill's words
- [x] Full gate on Windows (3592 passed), Linux tests (685), pushed as `8133df2`, CI green
- [x] `harvested` read one real transcript rightly (the builder's own, after its harvest)
- [ ] Install, then see one real `close` refuse or pass; land this plan then
