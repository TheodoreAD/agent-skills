---
status: in-progress
updated: 2026-12-30
source_repo: ~/plans
source_session: 5f51a623-1d91-46b7-a6a5-44caa2621db9.jsonl
source_moment: 2026-12-29T23:46:00Z
source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact
---

# A trial closed a whole space of live sessions

## Context

2026-12-30 01:24:47: a session started by the head office (`other-agents`, herdr-tsukimori worktree)
ran `herdr-app do space.close` with `confirmed: true` on the space holding its trial tabs. The space
was another repository's: the running game driver, nine sessions of its crew and two of the user's
own sessions ended with it, and the delivery under way died. Nothing reported it: the session closed
as `enough`, and the head office saw it 20 minutes later, when a message to the driver failed. The
driver and the user's two sessions were resumed from their transcripts.

The user, 2026-12-29: "orchestration shouldn't close sessions that might still have useful things
inside" and "i don't want to reopen any session myself, ever."

## Recommended direction

1. A rule in `parallel-agents-taudelta`, and in every brief it writes: never close or delete a
   space, and close no tab or terminal that you did not create; close each of yours by its own id.
2. Trials and test tabs get a space of their own, never a repo space that exists.
3. Make it mechanical where it can be: something that refuses `space.close` while the space holds
   terminals the caller did not start (herdr-app or the mods; ask which can).
4. `sessions.py wait` should say when a running session's process ended without `close`, the
   driver's own included.

## Added by the game driver after bringing its crew back

- `sessions.py reopen <name>` takes only closed sessions (or a gone keeper), so a session whose
  process was ended from outside cannot be brought back. Asked for `nature`, it opened an old closed
  session of the same name (opus, 2026-12-26) in the new one's worktree. It should prefer an open
  record whose process is gone, and name the session id when a name fits several. Seen at `bd5fe42`.
- A space is closed only when every tab in it is one's own.

## Progress (2026-12-30)

- [x] 1 and 2: the rule is in the skill and in every brief `sessions.py` writes; trial tabs go in a
      space of `sessions.py space new`.
- [x] 3, as far as our code reaches: `space close` refuses a space the caller did not make or one
      holding a terminal it did not start.
- [x] 4: `wait` says `GONE`; the head office for every job's sessions.
- [x] `reopen` prefers the lost session and lists ids where a name fits several.
- [ ] Refuse `herdr-app do space.close` itself. [UNVERIFIED: whether a mod or a setting of herdr-app
      can refuse a command; nobody has looked.]
- [ ] Try `space new`, `tab` and `close` against a real window: tested with fakes only.

A session the user opened has no record, so `wait` cannot say that one was lost.
