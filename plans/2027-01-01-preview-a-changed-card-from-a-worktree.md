---
status: idea
updated: 2027-01-01
---

# Preview a changed card from a worktree

## Context

Found 2027-01-01 while asking decision 24 again from a worktree. The page reads the main checkout's
records first, so `crowley.py open --path <worktree>` showed the old card. Looking at the new one
took a throwaway clone with its own `XDG_STATE_HOME`, a config with `default = "repo"`, and
`crowley.py open` run again after each edit of the record.

Seen there too: a picture above the options (under `## Asked`) shows at its own pixel size, so four
720px drawings stood twice as large as the same drawings inside options. Joining two drawings into
one picture made them match.

## Open questions

[NEEDS CLARIFICATION: a preview command for one record from the checkout it is edited in, or is the
clone enough?]

## Recommended direction

A preview that renders one record from the given checkout without joining the shared page.
