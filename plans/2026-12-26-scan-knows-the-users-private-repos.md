---
status: landed
updated: 2026-12-28
---

# `scan` learns the names of the user's own private repos

A private repo of the user's is named in a public one, and the scan before the push says nothing,
because it only knows employers, clients and secrets.

## Context

`scan` derives its forbidden terms from the projects root: the directories of client and employer
roots, and `[private] extra` in the config. The user's own repos lie under one root with their
public ones, so none of their names is a term. On 2026-12-25 a session had the name of a private
repo in one in three of its commits to a public one, and the outgoing scan was clean. The driver
session noticed it by reading.

## Open questions

- (closed here: NEEDS CLARIFICATION: is a private repo's bare name a leak in the user's eyes, or only what is
  said about its content? Recommended: the name counts, since the rule for a client's repo already
  says so of private repos, and an exception is one line of config.]
- (closed here: NEEDS CLARIFICATION: do old finds in pushed history count? Recommended: no, only what a push
  adds; a list of old ones is for the user to read once.]

## Recommended direction

1. Ask the host, not the disk: `gh repo list --json nameWithOwner,visibility --limit 1000` for each
   owner that a remote on this machine names. A clone does not say whether its repo is private.
2. Keep the answer in the skill's state directory with its date, never in a repo: such a list is
   itself what must not be published. `scan` reads that file and never the network. A command, or
   `doctor`, refreshes it and says how old it is.
3. A term is the repo's name as a whole word, and `owner/name`. Short or common names would hit
   everywhere, so a name of one ordinary word is reported as a question, not a refusal, or listed as
   allowed in the config.
4. Without `gh`, or signed out, the scan says that private repos were not looked for. It must not
   pass in silence.
5. Try it first on the last 200 commits of the public repos and count the false hits.

## Migrated to

- Built in: d7cb7d1; a bare repo name counts, with an ignore list in the config.
- Still open: nothing.
- Not migrated: the reasoning and rejected alternatives above, read back with `plans.py archive`.
