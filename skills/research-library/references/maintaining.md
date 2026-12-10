# What the library costs, and keeping it current

`$S` below is this skill's directory, `~/.agents/skills/research-library`. Shell variables do not
survive between an agent's commands, so write the path out in full on each call.

## What the library costs

```shell
python3 $S/scripts/library.py size                  # entries at or above 250 MB, biggest first
python3 $S/scripts/library.py size --min 0          # everything
python3 $S/scripts/library.py size --ungreppable    # and how much of it no text search can read
```

`--ungreppable` is what makes re-cloning an existing entry text-only a decision with a number
attached rather than a principle. It classifies by **content**, not by the exclusion list, so the
report can contradict the patterns — which is how the extensionless residue stays visible: 620 files
and 16 MB library-wide, 1.25% of the ungreppable weight and reachable by no extension pattern. Small
enough to be the answer rather than a reason for a second filter. It reads every file in the store
(184,279 files in 2.9s warm on a 3 GB library), which is why it is a flag.

Measured 2026-09-08 over 86 entries: **1,286 MB of 3,274 MB of working tree, 39%, is ungreppable**.
It concentrates — `block/goose` is 310 MB of 343, `RooCodeInc/Roo-Code` 276 of 293 — and the biggest
entry in the library is the counterexample that keeps path exclusion a separate question:
`nodejs/node` is 15 MB of 669, because its 669 MB working tree is vendored V8 and OpenSSL
**source**, greppable to the last byte.

Per entry it splits `.git` from the working tree, **because they have different remedies and the
ratio says which applies**: a large `.git` at one commit is big blobs, where the only lever is not
keeping the clone; a large working tree at one commit is vendored directories. Measured on the worst
entry in a real 4.8 GB library — 940 MB at **one commit**, of which a single vendored `deps/`
directory was 675 MB, while the `src`, `lib` and `doc` a reference clone exists for totalled 34 MB.
Depth was not the problem there and no amount of re-shallowing would have moved it.

## Updating, deepening, and getting the disk back

```shell
python3 $S/scripts/library.py update                      # every clone, each at its intended depth
python3 $S/scripts/library.py update <entry>              # just this one
python3 $S/scripts/library.py update --pages --stale 30   # pages due, asked conditionally
python3 $S/scripts/library.py deepen <entry> --depth 500  # more history, recorded as deliberate
python3 $S/scripts/library.py reshallow <entry>           # back to a depth-1 footprint, disk included
```

`update` refreshes each clone to its remote's latest — a shallow fetch and hard reset, since these
are disposable reference clones, not working copies with local commits to preserve. It and
`library.py check` answer different questions and neither replaces the other: one moves every clone
forward, the other says whether moving it forward can possibly do anything.

**A clone deeper than one commit with nothing recorded is skipped, not truncated.** Nothing
distinguishes a deliberate deepening from an accident, and truncating is the answer that cannot be
undone by reading. Confirmed 2026-09-07 in a 71-entry library: exactly one entry was deep, it had
been deepened on purpose to read a dependency's constraint history, and a loop refreshing everything
with `fetch --depth 1` would have destroyed that in silence. Use `deepen` rather than a hand-typed
`git fetch`, so the intent lands in the entry's `depth:` field and `update` can see it.

**`reshallow` exists because re-shallowing by hand does not reclaim the disk.** Measured 2026-09-07
on `encode/httpx`, `.git` in KB: a fresh `--depth 1` clone is 2,492; deepened by 400 commits and
re-shallowed with `fetch --depth 1` and `reset --hard` it reports **one commit again while the disk
does not move at all**; adding `reflog expire`, `gc --prune=now`, `repack -a -d`, `prune` and
`gc --aggressive` reaches 4,852 and stops there. The cause is **tags** — deepening brings them, each
pins a commit deep in history, and every object below stays reachable. Delete them and the same
clone lands at 2,472, below where it started. The widely-published sequence omits that step, so run
verbatim it leaves a clone permanently 95% larger and reports success. That is five commands in
order, one of which appears in no reference material: exactly the shape that belongs in code.

It refuses on a detached HEAD, where the tags may be the thing the clone exists to read; `--force`
overrides.

**An entry that looks suspiciously stale after a refresh is usually pinned**, and `check` names it:
a clone made with an explicit `--branch <tag>` leaves `HEAD` detached and keeps tracking that one
ref forever, so `git fetch origin` re-fetches the same thing and the refresh reports "up to date" on
something years old. Confirmed 2026-09-02, the first run of `check` over a 52-entry library: one
such clone, and 51 entries that a cruder rule would have flagged as pinned when they were cloned
exactly as this skill says. `check --remote` adds the one question that needs the network — whether
the tracked branch is still the remote's default — and is off by default so the rest stays instant.

## Before the first entry: `init`

`library.py init` creates the library where every other command will look for it (`--root`, else
`$RESEARCH_HOME`, else `~/research`), its four buckets and an empty index. On an existing library it
adds only the buckets that are missing and touches no entry. Ask the user before the first `init`:
the directory is theirs to place. A location other than `~/research` only sticks once
`RESEARCH_HOME` is exported in their shell profile, and `init` says so.

## After upgrading the skill: `fix`

**`check` names what an older version of this skill wrote that the current one would not, and `fix`
brings it up to date.** Today that is line endings: a library built on Windows before 2026-12-10
holds its own text files (provenance, manifests, the index, extracted `page.txt`) with CRLF, which
also stops `check` from spotting a duplicate page added since. `fix` lists them and changes nothing;
`fix --apply` converts them. Rehearse on a copy first if the library matters:
`fix --root <copy> --apply`. What an entry keeps as it came — `page.html`, a clone's files, an asset
— is never touched.
