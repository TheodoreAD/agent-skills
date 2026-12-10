---
status: landed
updated: 2026-12-10
---

# plan-conveyor improvements from a three-way review

## Context

The user asked on 2026-12-09 for everything that could make plan-conveyor better: UX, correctness
and accuracy, easier onboarding, better search in large plan stores, better use of YAML frontmatter.
Three read-only reviews ran in parallel that day on the Windows machine. All evidence is local:
reproductions in sandboxed fake machines, timings, and clones of other projects under
`$RESEARCH_HOME`.

1. **A correctness audit of `scripts/plans.py`.** It reproduced 19 findings, and a further 6 are
   suspected from reading.
2. **A measured UX review.** It covered every read command on the real machine (251 plans in 7
   repos), onboarding from zero in a sandbox, a frontmatter inventory of every plan on the machine,
   and a synthetic machine of 50 repos, 2,100 live plans, 400 retired and 7,061 store commits.
3. **A prior-art survey of 18 projects**, 16 read from clones: Backlog.md, beads,
   claude-task-master, GitHub spec-kit, zk, qmd, Obsidian Properties/Bases and Dataview, adr-tools,
   MADR, log4brains, BMAD-METHOD, agent-os, dstask, taskwarrior, todo.txt,
   remark-lint-frontmatter-schema and Front Matter CMS. Kiro specs and Cline Memory Bank were read
   from their docs pages.

Existing plans that already own part of this, and that this plan does not duplicate:

- `2026-09-08-stale-claims-in-live-plans-have-no-prompt.md`: stale in-progress plans.
- `2026-09-29-retirement-has-no-way-to-mark-links-retired.md`: links to retired plans.
- `2026-08-29-plan-docs-mcp-wrapper.md`: an MCP surface.
- `2026-09-22-deterministic-plan-commits-and-migration.md` and
  `2026-09-29-migrate-keeps-depth-reads-the-conversation-and-checks-currency.md`: commit and
  migrate.

The work below is grouped into five tiers, in the order to do them. Each item says what is wrong,
the evidence, and the fix.

## Tier 1: correctness, fix first

These give a wrong answer, lose data, or crash. Each was reproduced unless marked suspected.

1. **`scan` can report 0 hits for content it never read**, which defeats the confidentiality gate.
   - **Merge commits:** `git log -p` prints no diff for a merge. A private term that exists only in
     a conflict resolution passed both `--mode outgoing` and `--mode history`. `_push_one` already
     passes `--cc`; `scan_targets` does not.
   - **Non-UTF-8 files:** in tree mode they are skipped as if binary. A UTF-16 file, which Windows
     PowerShell 5 `>` writes, was skipped, and so was a Latin-1 file. Git shows a UTF-16 file as
     `Binary files differ`, so in outgoing mode it is not scanned either.
   - **Non-ASCII filenames:** `core.quotePath` quotes them in `ls-files` output, so the file is
     reported unread and the scan still exits 0.
   - **Fix:** pass `--cc --text` to the scan's `git log -p`. Read non-UTF-8 text with UTF-16
     detection or a lossy decode, and make anything unread fail the scan. Run git with
     `-c core.quotePath=false`.
2. **`commit_paths` can drop another session's commit from the branch.** `update-ref HEAD <new>`
   runs without the expected old value. A commit landing between `head_commit()` and `update-ref`
   was orphaned. **Fix:** `update-ref HEAD <new> <old>`, or the zero SHA when the branch is unborn,
   and refuse when it fails.
3. **The absorb race guard misses an unstaged edit.** `split_still_being_written` reads
   `git status --porcelain` through `git()`, which strips the output, so the first `M path` line
   loses its leading space and the path is mis-sliced. This is the pitfall `pending_in`'s docstring
   already names. **Fix:** use `-z` through a non-stripping call, or the same `diff --name-status`
   plus `ls-files --others` pair `pending_in` uses.
4. **A rename committed as `rename` instructs leaves both files in HEAD.** `rename` prints
   `commit <new>`, so the staged deletion of the old file is left out. `pending` also drops `R100`
   lines, so it reports nothing pending. **Fix:** print `commit <old> <new>`, have `commit` take a
   staged rename source, and parse `R`/`C` lines.
5. **The `set-status` tag gate misses common spellings and blocks on examples.** `TAG_RE` only
   anchors at the start of a line or after `-`/`*`, so tags after `1.`, `>`, `+` or `- [ ]` pass the
   gate. A tag inside a code fence, such as an example of the syntax, blocks it, and only `--force`
   gets past. **Fix:** accept those prefixes and skip fenced blocks, in both `open_tags` and the
   counts `read_plan` keeps.
6. **`set-status` accepts any status.** `ready` and `done` were taken with exit 0, and a real plan
   carries `ready`. `Planned` passed the gate because the gate compares case-sensitively. This is
   the only command that runs the gate. **Fix:** refuse a status `status_is_known` rejects unless
   `--force` is given, and compare case-insensitively.
7. **One non-UTF-8 plan anywhere crashes `list` and `doctor` in every repo.** `read_plan` raises
   `UnicodeDecodeError`, which `list` reaches through the family read for `waiting on this repo`.
   **Fix:** report the file as unreadable and carry on.
8. **`config set` can report success and leave the config unparseable.** `table_span` needs a header
   line that is exactly `[table]`, so `[answered]  # comment` gained a second `[answered]` table,
   and `_mark_answered` runs outside the restore guard. Every command then failed. **Fix:** match
   headers with an optional trailing comment, match keys by their parsed name, and move
   `_mark_answered` inside the guard.
9. **Frontmatter writing and reading.**
   - **No closing `---`:** `set-status` raises `StopIteration` on a block with no closing line.
   - **Newline in a status:** a status containing a newline injects a second `status:` line, which
     the parser reads as `landed` without running the gate.
   - **Quoting:** quotes are stripped unevenly, so `blocked on 'upstream'` reads back as
     `blocked on 'upstream`, and an inline `# comment` stays in the value.
   - **BOM:** a UTF-8 BOM makes the plan read as having no frontmatter.
   - **Folded values:** a folded `status: >-` is read as `>-`, and its continuation lines survive
     under `updated:`.
   - **`repo:` placement (suspected):** inserting `repo:` depends on an `updated:` line, and can
     insert into the body.

   **Fix:** one frontmatter module, keeping the hand-rolled flat-YAML subset since the scripts are
   stdlib-only. It strips a BOM, requires the closing fence, quotes any value that needs it, drops a
   key's continuation lines along with the key, and inserts inside the frontmatter span. A
   round-trip test is the gate for it.
10. **`refs` misses citations from other repos.** It greps only the current repo and its own store
    folder, and reported 0 references for a plan cited 3 times from another repo's folder.
    Retirement depends on this command. **Fix:** search the same file set `list --scope family`
    reads.
11. **Smaller ones.**
    - Windows junctions are walked as a second repo (`worth_visiting` needs `child.is_junction()`).
    - `sanctioned_remotes` path entries never match on Windows. On POSIX a bare `startswith` also
      matches siblings (suspected). Use `PurePath.is_relative_to`.
    - `write_plan` checks `exists()` and then writes (suspected race). Open with mode `"x"`.
    - A detached store HEAD reads as "no remote" (suspected).

## Tier 2: what an agent needs from one command

Of 10 common questions, 5 need two or more commands today. "Which live plans mention X" has no
command at all.

1. **A title and one-line summary on every `list` row and in `--json`.** The summary comes from the
   H1, which `plan_title()` already extracts. Today every "what is this plan about?" costs a Read.
   This is the cheapest item, and agent-os's standards index and Backlog's titles do the same.
2. **`search <text>` over live plans**, at repo scope or `--scope family`. Plain AND of terms first;
   each hit carries repo, status, title and the matching line. A SQLite FTS5 cache under the state
   directory comes later, if ever: zk shows the shape (an index treated as a disposable cache,
   re-indexed by path diff). At 2,100 plans a full read already costs only about 0.7 s, so the cache
   is not needed yet.
3. **Resolve a plan by a unique topic substring or prefix** wherever a file argument is taken, as
   zk, nb and adr-tools do. `locate()` currently needs the exact filename.
4. **Make flags mean one thing.**
   - `--all` means "include terminal statuses" on `list` but "every repo" on `archive`. Make
     `--scope family` the machine-wide spelling everywhere, keeping `--all` as a deprecated alias on
     `archive`.
   - `tags` has no machine-wide scope at all; give it `--scope` and `--status`.
   - Make tag names case-insensitive.
   - Leave `DECISION` out of the "open tags" count, since it records an answer rather than an open
     item.
5. **`tags` reads the same file set as `list`.** Today it skips `_unscoped`, so the two disagree on
   one repo (24 against 29 DEFERRED). It should also print a tag's whole text, not just its first
   line, and use repo-relative paths.
6. **One shape for `--json`, and on every read command.**
   - SKILL.md says every read command takes `--json`, but `link`, `links`, `scan`,
     `install --explain` and `config` do not.
   - Wrap list output in an envelope
     `{schema_version, scope, elided, waiting_on_this_repo,
     plans}`, so the JSON and the text
     carry the same content.
   - Add a paging footer that prints the literal next command, as Backlog.md does.
7. **Bound the output.** The cap assumes in-progress plans are few, but there are 48 machine-wide. A
   family `list` at 2,100 plans is 505 lines, and `--json` is 923 KB with no limit. Cap every tier,
   print the elided counts and the command that shows them, and add `--count`.
8. **Split SKILL.md by moment.** It is 1,981 lines, about 46k tokens, more than one Read returns.
   Keep a lean core: the start-here table, the hard rules, and the rule that `status:` and
   `updated:` are written only by `set-status`. Move each moment (writing, promoting, retiring,
   stores, migration, confidentiality) into its own `references/<moment>.md`. Backlog.md's per-step
   guides and task-master's tool tiers are the precedent. Also add the "when not to file a plan"
   lines from BMAD's routing table and Backlog's overview: a typo, a read-only question, or a
   one-line edit.

## Tier 3: onboarding

From zero, reaching the first committed plan took 23 commands, 10 decisions and 6 errors or
refusals. A flat layout of 30 repos produces 98 decisions.

1. **Make the documented order work.**
   - `config set` before `install` fails with "no config", so let `config set` and `config confirm`
     create the skeleton.
   - On a machine with no config, `absorb`, `where` and `new` should point to `install --explain`,
     not to `config init` or a three-way route question.
2. **Derive what the machine already knows, and accept answers in bulk.**
   - Where a remote matches `own_accounts`, record `ownership` as derived. The tool already prints
     that suggestion, then asks anyway, 30 times.
   - Add `config confirm --suggested [<glob>]`.
   - Ask the route question during onboarding rather than at the first `new`, which exits 3 after
     "onboarded".
3. **Make onboarding machine-readable.** Give `install --explain` a `--json` with one entry per open
   decision (key, question, choices, suggestion, the exact `config set` line). Give list-typed
   values one spelling that survives PowerShell: today only the TOML literal `'["a","b"]'` works.
4. **Create stores only when needed.** `install` makes `plans-sensitive` before `activities` is
   known, and a `public,private` machine is left with an empty store nothing mentions.
5. **Small fixes.**
   - An onboarded `install --explain` should print only what is open, not 65 lines of answered
     decisions.
   - Drop the live `public_roots = ["github.com-personal"]` placeholder from the skeleton config.
   - SKILL.md's table shows `commit <file>`, but `commit` needs `--body` or `-m`.
   - `doctor` shows "(no rule — asks)" for a repo `where` reports a `[repos]` rule for.
   - Fix the "belong to a client" typo.

## Tier 4: frontmatter

The inventory covered 251 plans. `status` and `updated` are on every one, and nothing is malformed
beyond the following.

1. **One shape per key, written by the tool.**
   - `source_moment` comes in 4 shapes: ISO with Z, ISO with offset, date only, and other.
   - `repo` is an origin URL 6 times and a `host/owner/repo` identity 20 times.
   - 9 values still hold the template's unquoted `#` placeholder, which YAML reads as a comment.

   **Fix:** stamp `source_moment` as ISO UTC, write blank rather than a placeholder, and have
   `links fix` rewrite URL-shaped `repo:` values.
2. **A `fields` report in `doctor`**, after qmd's `metadata` command: the keys in use, their value
   shapes, and unknown keys. `scheduled` appears once and is documented nowhere. Back it with a
   small schema (the known keys, the status enum including the `blocked on`/`superseded by`
   prefixes, ISO dates, list-typed `depends_on`), checked in stdlib Python and also usable by
   editors.
3. **Plan-to-plan `depends_on`.** Let an entry be a plan filename as well as a repo. That gives
   `list --ready` (every dependency landed), an "unblocks the most" ranking, and later a `next`
   command, as in Backlog.md, beads and task-master. Use real YAML block lists, so Obsidian
   Properties reads them as lists and a documented `.base` view over the store works with no code.
4. **`wait: YYYY-MM-DD`, a snooze.** It hides an idea from `list` until the date and counts it in
   the footer, as beads `defer --until` and taskwarrior `wait:` do. This is the honest alternative
   to the idea cap hiding only the oldest ideas. `set-status` owns the key.

## Tier 5: lifecycle and speed

1. **Drift from `Plan:` trailers.** Commits already carry a `Plan: plans/<file>.md` trailer. One
   `git log --grep` per scope can flag:
   - an `idea` or `planned` plan with trailer commits, which should be `in-progress`;
   - an `in-progress` plan with no trailer commit in N days;
   - trailer commits dated after the plan landed.

   This is beads' `orphans`, and it feeds the existing stale-claims plan.
2. **`resolve <file> <tag-or-line> "<answer>"`**, which turns `[NEEDS CLARIFICATION: …]` into
   `[DECISION: …]` and keeps the question underneath, in the lossless shape used 2026-11-29. Pair it
   with spec-kit's discipline in SKILL.md: at most 5 questions at a time, asked through the
   harness's question tool, each with a recommended option.
3. **`new <topic> --supersedes <file>`** writes both back-links and sets the old plan's status, as
   adr-tools does.
4. **A near-duplicate warning on `new`**, using stdlib token Jaccard over titles and summaries
   across the family, as beads `find-duplicates` does.
5. **Speed.** These take `doctor` from about 4 s to about 1 s at 50 repos, and repo `list` from 0.9
   s to about 0.3 s.
   - Read remote URLs from `.git/config` instead of one git subprocess each: about 32 ms per call on
     Windows, and `doctor` makes about 100 of them, reading the same remotes twice.
   - Memoise `clone_identity`.
   - Read each plan once per invocation: `doctor` reads every file three times.
   - Make `list`'s `waiting on this repo` section lazy. It walks the whole family on every repo
     `list`, costing 0.59 of 0.88 s.

## Done 2026-12-09

The user, the same day: "can't we keep everything utf8? i mean for the plans, attachements are as
they come. make sure we have a way to test this without touching what we have. fix and improve
everything you can without my input first. it's ok to add doctor and status and fix commands for
bringing everything up to the latest skill standard when upgrading the skill." Landed, each
reproduction turned into a test:

- **Tier 1 fixes and their commits:**
  - item 1, the scan's blind spots: `c5c8042`;
  - item 2, the commit race: `245983a`;
  - item 3, the absorb guard and `pending` renames: `dce1e4f`;
  - item 4, the rename commit: `964cbc1`;
  - items 5, 6, 7 and 9, the plan file layer, statuses and tags: `6a383bd`;
  - item 8, `config set`: `beb8065`;
  - item 10, `refs` across the family, inside one compartment: `8d6e433`;
  - item 11, the small ones: `aa9f6a2`.
- **UTF-8 standard and upgrade commands:**
  - plans are held to UTF-8 and attachments read as they come (`6a383bd`, `c5c8042`);
  - `fix` and the `doctor` line bring old plans up to the standard (`d723b3c`);
  - `rehearse` runs any command against a throwaway copy (`b611d71`).

  A rehearsal of `fix --scope family --apply` on this machine converted 21 plans in the copy and
  left the real ones untouched. A `status` command was not added: `doctor` already reports state and
  deliberately is not called `status` (its docstring says why).
- **Tier 2 and 3:**
  - Tier 2 items 1–5, titles, `search`, partial names, flag consistency and `tags`: `c2fc8db`;
  - Tier 3 items 1, 3 and 5, onboarding: `657c523`.
- **Tier 4 and 5:**
  - Tier 4 item 1, `source_moment` stamped as UTC and normalised by `fix`: `aa9f6a2`, `d723b3c`;
  - Tier 4 item 2's report half, the `doctor` line: `d723b3c`;
  - Tier 5 item 5's first two parts, remotes from `.git/config` and skipping `rev-parse`: `114ea1f`.
    `doctor` went from 1.47 s to 0.93 s on this machine, and `list` from 0.80 s to 0.46 s.
- **Docs:** `afb3612`.

## Done 2026-12-10

After "do everything else you know that should be done":

- **Tier 2:**
  - item 8, the SKILL.md split, is the disclosure plan's work: a 10 KB core routing to nine
    references, with "when no plan is needed" in rule 7 (`6c38753`);
  - item 6's paging footer: the elided line prints the whole `list` command that shows the rows
    (`8dbdfbe`);
  - item 7's `--count` (`8dbdfbe`).
- **Tier 4:**
  - item 3, plan-to-plan `depends_on` and `list --ready` (`32be6c0`);
  - item 4, `set-status --wait` (`c7b6865`).
- **Tier 5:**
  - item 1, `drift`. On this repo it found 8 real cases in 0.4 s, including this plan still at
    `idea` after 8 commits (`120c3cf`);
  - item 2, `resolve` (`dabb6b1`);
  - item 3, `new --supersedes` (`1973f62`);
  - item 4, the near-duplicate warning on `new` (`bac8361`).
- **Elsewhere:**
  - `new --for` takes a bare repo name (`cef14bb`);
  - every subcommand's `--help` names its guide (`c511a12`);
  - the tags reference documents all of the above (`7c6b5ca`).

[DECISION: `list --json` stays a bare array (decided 2026-12-10)]

session-harvest's `harvest.py` and a plan in power-user-linux-setup parse it that way, and
`--count --json` now carries the totals the envelope was for.

[DECISION: only the `idea` tier is capped (decided 2026-12-10)]

The cap's docstring records why: a limit that can hide in-progress work makes the listing unsafe to
trust. `--count` gives the size of a large store without the rows.

Later the same day:

- **Tier 2 item 6:** `--json` on `scan`, `link`, `links` and `config` (`install --explain` already
  had it), with a test holding all 16 read commands to it.
- **Tier 3:**
  - item 2: decisions carry a `derived` value where every remote agrees, and
    `config confirm --suggested 'ownership.*'` records them in one confirmed step;
  - item 4: `doctor` names an empty sensitive store a personal machine never reads.
- **Tier 4:** `doctor` names a `depends_on` plan that never existed in the dependent's history.
- **Tier 5 item 5:**
  - `first_commit` is read lazily, `_ownership_rule` checks for a plan without parsing every one,
    and `sync_state` drops a redundant subprocess;
  - repo `list` went from 0.42 to about 0.32 s and `doctor` from 1.25 to about 0.73 s.

[DECISION: `install` still creates both stores before `activities` is answered (decided 2026-12-10)]

Deferring the sensitive store was tried, and 40 tests failed. Commands run before onboarding
finishes write into it, and a machine still read as a contractor's has to have it. `doctor` naming
the leftover is the half that was safe to take.

[DECISION: no lazy "waiting on this repo" section (decided 2026-12-10)]

It is the inbound half of `depends_on`, the one a repo-scope `list` exists to show. With the
identity lookups gone it costs the plain family read.

**Still open:** nothing from this review.

## Open questions

Settled 2026-12-09 by the user's instruction above: Tier 1 first, then what needs no input. The
SKILL.md split is still left for its own session, because it touches every reader.

The question as it stood: in what order should the tiers land? The lean is Tier 1 first, since two
of its items defeat the confidentiality gate or lose another session's commit. Then Tier 2's three
cheapest items (titles, `search`, topic resolution), then onboarding. The SKILL.md split (Tier 2,
item 8) is the largest single token saving but touches every reader, so it deserves its own session.

Settled 2026-12-09 by taking the lean: `doctor` reports unknown keys through `fix`'s conformance
check, and there is no schema file. `scheduled` is the only unknown key on this machine.

The question as it stood: is a `fields` schema worth it, given agents go through the CLI? The lean
is a `doctor` report without a schema file first. Add the schema only if unknown keys keep
appearing.

## Recommended direction

Take Tier 1 as one sequence of small commits, each with its reproduction turned into a test. Then
re-measure the scale numbers above before starting Tier 2 item 2 or Tier 5 item 5, so the speed work
is aimed at what is still slow after the correctness fixes.

## Migrated to

Retired 2026-12-10 once every item had landed. Where each part now lives:

- **Each finding and its fix:** the commit that landed it. Every one carries a
  `Plan: plans/2026-12-09-plan-conveyor-improvements-from-a-three-way-review.md` trailer, so
  `git log --grep 'three-way-review'` lists them all with their bodies.
- **The decisions taken along the way:**
  - `list --json` stays a bare array: the `Rejected:` trailer on `8dbdfbe`;
  - only the idea tier is capped: `_print_rows`' docstring in `scripts/plans.py`;
  - `install` creates both stores before onboarding: the `Rejected:` trailer on the empty-store
    `doctor` commit;
  - no lazy inbound-dependency section: the `Rejected:` trailer on the speed commit.
- **What users and agents need to follow:** `references/tags-and-status.md` (`resolve`,
  `--supersedes`, `--wait`, `depends_on` plans, `--ready`, `drift`) and
  `references/setup-and-machine.md` (`config confirm --suggested`).
- **The prior-art survey and the measurements that motivated each tier:** this file's history,
  `plans.py archive --search three-way`.
