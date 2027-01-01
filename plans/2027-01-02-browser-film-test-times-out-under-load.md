---
status: idea
updated: 2027-01-02
---

# A browser film test times out under load

## Context

Seen 2027-01-02: `uv run --with playwright pytest tests/browser` run beside the full gate had one
failure of 75, `test_a_film_plays_by_itself_unless_the_system_asks_for_rest[no-preference-Stop]`
(the Stop button not there within 10 seconds). Its four cases passed alone right after.

## Open questions

None.

## Recommended direction

Nothing until it is seen again on a quiet machine. Then find what the button waits for.
