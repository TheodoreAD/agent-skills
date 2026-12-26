# Tags and promotion

Read when the moment in the title arrives; SKILL.md keeps the rules for every turn.

## Tags

Five inline markers, all `[SHOUTY-WORD: text]`, so the judgment calls below become greps instead of
re-reads, and nothing costly is lost when a file is deleted.

| tag                        | means                                           | at retirement                          |
| -------------------------- | ----------------------------------------------- | -------------------------------------- |
| `[NEEDS CLARIFICATION: …]` | open question                                   | **blocks `planned` and `landed`**      |
| `[DECISION: …]`            | settled choice + why it beat the alternatives   | → design rationale                     |
| `[PITFALL: …]`             | non-obvious trap, confirmed by hitting it       | → design rationale                     |
| `[DEFERRED: …]`            | consciously scoped out, still wanted            | → an open plan; **blocks deletion**    |
| `[UNVERIFIED: …]`          | designed or implemented but not actually proven | → verify or defer; **blocks `landed`** |

**Five is the whole vocabulary.** Don't add a sixth — inconsistently-applied tags are worse than
none, because the greps still return results and get trusted while being incomplete. There is
deliberately no `[VERIFIED:]`; the _absence_ of `[UNVERIFIED:` is the signal.

**`set-status` enforces the two tag columns above, and it gates on the status you are moving _to_,
not on the one you are leaving.** `in-progress` is deliberately ungated: starting work with
questions open is the normal case, and `blocked on <reason>` exists for when it is not. `landed`
gates on both `UNVERIFIED` and `NEEDS CLARIFICATION`, because it is the status that precedes
deletion and `idea -> landed` skips `planned` entirely. That last clause is a fix, not a
description: until 2026-09-02 the question gate hung off `planned` alone, so the one transition
ending in a one-way door was the one nothing checked, and a plan carrying two open questions went
straight to `landed` printing nothing but its status line. `DEFERRED` blocking deletion is still
prose in the retirement procedure rather than a gate — see step 2 there.

**`set-status` also refuses a status outside the vocabulary** (`ready`, `done`) unless `--force`,
and lowercases a known one (`Planned` becomes `planned`, which also keeps it from slipping past a
gate that compares exactly). A status is one line; a line break is refused even with `--force`.

Not bare `TODO`/`FIXME` — those collide with code comments, making `rg TODO` useless in a repo that
also contains source.

**A cause that you did not test is `[UNVERIFIED: …]`; a tested one names what was run.** A guessed
cause reads like a found one as soon as it stands in a file, and nobody looks at it again. Confirmed
2026-08-30: one plan gave three causes for one broken environment in a row, the first two wrong,
each written as a fact.

**A number stands beside the command that produced it, and something put off beside what it takes to
look again.** Later the claim is then checked by running a line and not by finding out how.

**Tag the claim, not the section.** One tag per discrete, individually-extractable fact. A tag
scoped to "everything below this heading" can't be migrated mechanically, which is the whole point.

**A tag opens its own line**, starting a paragraph or immediately following a list marker of any
kind (`-`, `*`, `+`, `1.`, `1)`), a blockquote `>` or a task box `- [ ]`. Searches for it must be
anchored the same way — a bare `rg '\[DEFERRED:'` matches every prose _mention_ of a tag, so any
document discussing this convention reports a false backlog. **A tag inside a fenced code block is
an example, not an open item**, and is never counted or gated on. `plans.py tags` is the anchoring,
applied across what `list` reads at the same scope:

```shell
python3 <path> tags --tag DEFERRED               # the whole backlog, no file opened
python3 <path> tags --file <file>.md             # one plan, all five tags
python3 <path> tags --scope family --tag deferred --status in-progress   # every repo, any case
```

Tag at status transitions, not while drafting — those are the moments someone is already reading
closely. Retrofit an existing corpus in one pass rather than lazily; half-tagged is the failure mode
above.

## Promoting a plan

**Promote in place, in the same file — never split into a second file for the same topic.** Resolve
every `NEEDS CLARIFICATION` first, then `python3 <path> set-status <file> planned` — it runs that
gate and refuses while any remain, so a refusal is the answer, not an obstacle to route around with
`--force`. Rewrite the body as `## Context` → `## Design` (numbered subsections, one per
file/component touched, rationale inline) → `## Files touched` → `## Verification`.

As work proceeds, bump `status` again with the same command (it also stamps `updated`) — never by
editing the frontmatter, per "`status:` and `updated:` are `set-status`' output" above, which is
where the measurement lives. The sections don't change:

- `in-progress` — actively being built.
- `blocked on <reason>` — stalled on something external, with the reason in the status line itself,
  e.g. `blocked on the upstream API adding a /search endpoint`.
- `landed` — implemented and verified. Transient; see "Retiring a plan".
- `abandoned` — killed before landing. Also transient.
- `superseded by plans/<file>.md` — a landed plan whose decision was later reversed by another.
  `new <topic> --supersedes <old>` writes both links and this status in one step.

**`check` names the open plans that later work speaks against**, in the repo's `plans/` and in its
store folder: the status is not one of these words, or since the plan's own last commit a file it
names was removed, a commit named it and left it alone, or a branch it names was merged. Plans that
only name a file that changed are a number, and `--all` lists them. Run it after a batch of work
with `--since <commit>`. Each one is a question, is the plan still true?, and correcting the plan
silences it. A plan that holds needs no edit. For an in-progress plan nobody has touched for long:
`list --status in-progress --stale 30`.

**Resolving a question** is `resolve <file> [<line or words>] --answer '<decision>'`: the
`[NEEDS CLARIFICATION:]` becomes a dated `[DECISION:]` with the question kept underneath, and the
gate counts one fewer.

**Parking an idea** is `set-status <file> idea --wait YYYY-MM-DD`: `list` hides it until that date
and counts it in its footer, `--all` shows it, and any terminal status clears the wait. Use it for
an idea that is deliberately not now, rather than leaving it to age in the listing.

Optional `depends_on: [<repo-name>, ...]` frontmatter names sibling repos this plan can't fully land
without. Omit it for the ordinary single-repo case. An entry that is a plan's dated filename
(`2026-12-01-schema.md`, in any repo) names a plan this one waits on instead, and `list --ready`
leaves the plan out until that one is finished or retired. `--ready` also leaves out every
`blocked on …` plan, so it answers "what can be started now".
