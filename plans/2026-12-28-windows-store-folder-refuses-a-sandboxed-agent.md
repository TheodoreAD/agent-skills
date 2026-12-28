---
status: idea
updated: 2026-12-28
---

# Windows store folder refuses a sandboxed agent

## Context

Seen 2026-12-28 on Windows. Codex CLI in its sandbox cannot read `~/plans/repos.toml` ("access
denied"), so `plans.py absorb`, the first call of a session, fails in it. The folder grants only
SYSTEM, Administrators and OWNER RIGHTS, with no entry for the user. That is what Python on Windows
makes of `mkdir(mode=0o700)`, and `plans.py` creates its store with `STORE_MODE = 0o700`.

[UNVERIFIED: that this permission list is why the sandbox's restricted token is refused. Try it on a
throwaway folder.]

## Recommended direction

On Windows, create the store (and the state folders made with the same mode) without the mode, or
with an entry for the user's own account, which other users are still kept out of by the home
folder's permissions. A store that already exists needs a step in `doctor` to mend it.
