---
status: landed
updated: 2027-01-02
---

# A browser film test times out under load

## Context

Seen 2027-01-02: `uv run --with playwright pytest tests/browser` run beside the full gate had one
failure of 75, `test_a_film_plays_by_itself_unless_the_system_asks_for_rest[no-preference-Stop]`
(the Stop button not there within 10 seconds). Its four cases passed alone right after.

## Open questions

None.

## Done

The four cases run again beside a full suite: each took several times its usual time (setup 6 to 9
s, teardown up to 12 s). The page draws nothing before `/drafts` answers, and `Person.sees` waited
10 s, so the limit was the cause and no fault of the page was found. It waits 30 s now, and
`test_a_page_that_is_slow_to_answer_is_still_waited_for` holds `/drafts` back 12 s.

## Migrated to

`tests/browser/at_the_page.py` (the comment in `Person.sees`) and that test in
`tests/browser/test_flows.py`.
