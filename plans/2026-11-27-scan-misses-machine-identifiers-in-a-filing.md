---
status: idea
updated: 2026-11-27
source_repo: github.com-personal/power-user-linux-setup
source_session: 8cc35a74-7667-47a4-92d5-5a1f26a0896e.jsonl
source_moment: 2026-11-27T20:17:00+02:00
source_plan:
---

# `scan` passes a filing that names this user's machine, so a public repo nearly got a hostname

## Context

`plans.py scan` derives its forbidden terms from the directory names under `projects_root` and adds
secret patterns. The global rule "Keeping personal details out of a repo" also forbids a computer
name, OS username, home path, key names and hardware, and nothing mechanical checks those.

A plan an agent-skills session filed `--for` power-user-linux-setup carried the Windows machine's
hostname, inside a `herdr-remote.py doctor --host <name>` line. power-user-linux-setup is public. On
absorption, `scan --mode staged` and `scan --mode tree` both reported **0 hits** on the commit
holding it. The name came out only because the absorbing session ran its own `rg` for personal
details before pushing. It folded the fix into the unpushed commit, so nothing was published.

Kind of misuse: a rule **followed and still producing the wrong outcome**. The scan was run before
the commit and the push, as the rule says, and it is aimed at client names, not at the machine.

## Evidence

- The absorbing session's transcript, `source_moment` above: the absorbed plan's Evidence section,
  the clean `scan` results, then the `rg -i` that found the hostname, and the amend before
  `git push`.

## Open questions

[NEEDS CLARIFICATION: should `scan` derive machine identifiers too — this machine's hostname, the OS
username, the home path — and hosts named in `~/.ssh/config`, which is where another machine's name
lives? The last needs reading a file `Read(~/.ssh/**)` denies to agents, so it may have to be a
`[private] extra` list kept by hand, or the hosts parsed by the script without echoing them.]

## Recommended direction

Add the local identifiers `scan` can derive without reading secrets (`socket.gethostname()`,
`getpass.getuser()`, `Path.home()`) to its terms, reported like any other private term. Document
`[private] extra` as the place for another machine's name.
