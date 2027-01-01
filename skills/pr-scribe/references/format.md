# The description format, version 1

Read this when a check fails and the message is not enough, when changing `pr_scribe.py`, or when
another skill needs to read a description. `scripts/pr_scribe.py explain` prints the short form.

## Contents

- [The tags](#the-tags)
- [The kind of change](#the-kind-of-change)
- [Computed parts inside prose](#computed-parts-inside-prose)
- [Sections that declare nothing](#sections-that-declare-nothing)
- [A bundle: a release or a replay](#a-bundle-a-release-or-a-replay)
- [The sections and their grammar](#the-sections-and-their-grammar)
- [The data block](#the-data-block)
- [What `check` enforces, and why](#what-check-enforces-and-why)
- [The squash message](#the-squash-message)
- [Which pull requests are not squashed](#which-pull-requests-are-not-squashed)
- [The cache and the state](#the-cache-and-the-state)
- [Reading a section from another skill](#reading-a-section-from-another-skill)

## The tags

Hidden HTML comments, so a person reading the PR on the host sees none of them and a program sees
all of them:

```text
<!-- prs:v1 -->
<!-- prs:title The title, at most 72 characters, never containing two hyphens in a row -->

**Change**: `feature/x` into `develop`

<!-- prs:section summary -->
## Summary
...
<!-- /prs:section summary -->
...six more sections...

<!-- prs:data
{ ...json... }
-->
```

**A program finds a section by its tag, never by its heading**, so a person can reword a heading
without breaking a reader, and a stranger's comment that happens to contain `## Summary` is not a
section. The cached copy keeps the description verbatim in `<n>.body.md` for the same reason: the
Markdown page wraps text in untrusted markers, and the body file is exactly what the host holds.

The order is fixed: `summary`, `breaking`, `actions`, `review`, `changes`, `verification`,
`trailers`. Each appears once. The only exception is a folded section, below.

## The kind of change

The first visible line says what the change is for, and `prs:data` holds the same as `kind`.
`describe` reads it from the head's name, and `--kind` overrides it. Every kind keeps the seven
sections, so a program finds them all; what differs is which part of the prose code writes and what
is left to an author. A description sealed before kinds were recorded has none and stays valid; the
next `seal` adds it.

| **Kind**              | **Read from**                | **What code writes**                                                                       | **What the author writes**                                   |
| --------------------- | ---------------------------- | ------------------------------------------------------------------------------------------ | ------------------------------------------------------------ |
| **`feature`**         | any other name               | the table, the candidates                                                                  | everything else                                              |
| **`back-merge`**      | `sync/*`                     | all of it: the residue                                                                     | nothing                                                      |
| **`release`**         | `release/*`, `--rollup`      | the version and tag, the upgrade impact, the members and what they declared                | an overview, what ran, a candidate no member answered        |
| **`hotfix`**          | `hotfix/*`                   | the version line, which open release or `develop` must also take it, what conflicts there  | what was broken and what fixes it, and the rest as a feature |
| **`revert`**          | `revert-*`                   | which commit it takes out, the first tag and the open releases that hold it                | why, and what somebody who relied on it does                 |
| **`dependency-bump`** | `dependabot/*`, `renovate/*` | all of it: old and new version, where upstream's changes are listed, which files import it | nothing                                                      |
| **`regeneration`**    | only `--kind`                | what to skip and the command to repeat                                                     | the command, and why the output differs                      |

Where a kind's facts come from, and their limits:

- **A hotfix** asks this clone which `release/*` branches hold something production does not. With
  one open, the fix goes there and `develop` gets it when that release comes back; with none it goes
  to `develop`. The conflict is found by trying the merge. A fix to `support/*` goes nowhere else.
- **A revert** reads git's own sentence, `This reverts commit <sha>`, else the number in the host's
  branch name (`revert-12-feature/x`). `check` refuses one that names neither.
- **A dependency bump** compares whole manifests and lock files, since a lock file's version line
  does not say whose it is. The link is the changelog a bot's message names, else the package's
  page, or its repository when the lock says it comes from one. A package from a private index gets
  no link. "Imported by" looks for the package's own name, so one imported under another name is
  reported as not found by that name. Its own line in a manifest is no breaking candidate; any other
  key that changed there still is, and then an author has to answer it.
- **A regeneration** keeps its candidates: a schema that lost a key breaks its readers whoever wrote
  the file. `check` refuses one that does not say `` Regenerated by `COMMAND` ``.

**A new kind is added when a description first reads wrong** (the owner, 2027-01-01, decision 20).
It is an entry in `CHANGE_KINDS`, a branch name in `HEAD_KINDS` if one says it, and one function
that returns its computed blocks. Proposed and left out: a patch to an old release line (a hotfix
into `support/*` already says that no back merge follows), an internal change (folding the sections
that declare nothing removes most of what it would save), a conflict fix (the files, the side kept,
what may now behave differently), a merge from a long-lived integration branch, a rollback of a
whole release, and a pull request that only moves files. A replay of another repository's history is
no kind: `--synthetic` marks it, and it takes the bundle shape.

**A back merge needs no author, and passes `check` exactly as `describe` wrote it.** Its own diff is
a copy of what already shipped, so what matters is the **residue**: what the branch changed that is
in neither side. Code derives that by letting git merge the two sides on its own
(`git merge-tree --write-tree`) and comparing the result with the branch. Each conflicted file is
listed with the side that was kept, every other file with its size. Four things follow from nobody
writing it:

- It raises no candidates. A public name that differs came across from the other side and was
  answered in the pull request that made it.
- It needs no `Co-Authored-By:`. The merged commits' own are carried, people included, and a
  `Back-merge: v1.2.0 into develop` line keeps the block from being empty.
- It claims no verification. CI has not run when it is written, so it says that.
- The sides are the target commit the branch last took and the tag its name carries, not one merge
  commit's parents, so merging the target again while the pull request is open does not hide how the
  first conflict was settled.

A reason why a conflict was settled one way is worth adding by hand, outside the computed part.

## Computed parts inside prose

Text between `<!-- prs:auto NAME -->` and `<!-- /prs:auto NAME -->` is computed. `seal` rewrites it
for the current head and leaves everything around it alone, so an author's words go outside the
markers. A block somebody deleted is not put back. The markers never reach a commit message.

A release has four: `version` (the version, its tag and what upgrading costs), `members` (the list
in the summary), `breaking` and `actions`, taken from what its pull requests declared. A commit made
on the branch without a pull request counts by its `Impact:` trailer: above `none` it is listed
after the pull requests and raises the release's impact, as release-herald ranks it in the notes. A
break, a dismissal or an action the release itself adds goes beside the block, under the same group
header where there is one. Two `Semver impact:` lines may then stand in the section, and the higher
one counts, so an author can raise what was computed and not lower it. Which pull requests are in it
is settled when it is described; a later `seal` or `refresh` adds those merged since and removes
none.

`refresh` is `seal` for a description that is already on the host. It asks the host for the two
branch tips instead of trusting this clone's, and takes the branch's own tip where the pull request
still reports the commit before it, which happens for a moment after every push.

## Sections that declare nothing

A `breaking`, `actions` or `review` section with nothing in it cost a reviewer about 70 words before
the first fact. `seal` writes each as one line and puts them together in one closed `<details>`,
just before the change table and after the ones that say something:

```text
<!-- prs:folded -->
<details>
<summary>No breaking change (semver impact patch), nothing to do, no review notes</summary>

<!-- prs:section breaking -->
**Breaking changes**: none. Semver impact: **patch**. Only a guide is added.
<!-- /prs:section breaking -->
...
</details>
<!-- /prs:folded -->
```

- Each keeps its tag, and `prs:data` holds the same facts as before, so a program that reads either
  needs nothing new. `sections get` prints the full form.
- Nothing is folded while a `<TODO>` is left: until then an author has to see what there is to fill.
- To declare something in a folded section, write its full form in place of the line and run `seal`,
  which opens it. `check` refuses one that is folded and declares something.
- A dismissed candidate, a second paragraph of reasons or a major impact keeps `breaking` open.
- A section with one empty half shows the other half alone. `<!-- prs:none Safe to skip -->` stands
  for the bullet that said nothing, and `sections get` prints it in full.
- A description that was never folded stays valid.

## A bundle: a release or a replay

A release, and a replay (`--synthetic`) of more than one commit, put many changes under one
description. Its summary is **an overview of at most 100 words and then one line per member**, and
`check` refuses more words, a member without its line, or a member listed twice. Each member's
reasoning stays in its own pull request or commit, where `git log` keeps it: the longest description
written before this rule had 2,650 visible words, 2,220 of them members' bodies pasted into the
summary. A replay's lines carry the day each commit was first made. The computed parts do not count
toward the 100, and the list does not count toward the length warnings.

The change table's list of names is short in a bundle too: three names per line, five files, and a
count of the rest.

## The sections and their grammar

Every bullet is `- text`. A group header is its own line. `seal` puts a wrapped paragraph or bullet
on one line, because the host shows every line end as a break.

- **summary**: prose. What changed, named the way a reader would search for it; then what it is for,
  what it beat and what it cost. At least 25 words (a warning below that). A replayed description
  starts with a `>` quote saying so; a squash drops it.
- **breaking**:
  - `Semver impact: **none|patch|minor|major**`, required.
  - Either the line `None.` or bullets `- **what** — migration`. A bullet with no migration is an
    error: a break with no way through it is the one thing a reader cannot act on.
  - A bullet may start with a candidate id in backticks, which answers that candidate as breaking.
  - `Dismissed candidates:` then `-`id`reason`, one per dismissed candidate.
- **actions**: `Required:` and `Recommended:`, each followed by bullets, or `- None`. What a
  consumer does on their side, in order, including how to roll back.
- **review**: `Look at first:` (a path in backticks, then `— why`) and `Safe to skip:`. A skip item
  carries the command that regenerates it in backticks, or reads `nothing to skip`.
- **changes**: computed. A table of kind and reach (shipped or dev) with files, added and removed,
  and a total. `seal` writes it; nobody types it.
- **verification**: `Ran:` (command and result) and `Not run:` (what and why). Each has a bullet or
  `- None`. Never claim more than ran.
- **trailers**: a fenced `text` block, one `Key: value` per line. `Co-Authored-By:` names the model
  and its version with an address. `Plan:` names a file this repository tracks, or one the change
  itself deletes. `Verified:` lines come from `gate run`, not from memory.

## The data block

`seal` derives it from the prose and the live diff. **Nobody edits it**: `check` re-derives it and
reports any key that differs, which is how a hand edit, or a prose edit made without sealing, shows.
Keys: `schema`, `kind`, `title`, `impact`, `synthetic`, `breaking` (each with `candidate`, `what`,
`migration`), `dismissed`, `actions` (`required`, `recommended`), `risk` (`path`, `why`), `skip`
(`what`, `detail`), `verification` (`ran`, `not_ran`), `trailers`, `plan`, `candidates` (the ids the
diff produced), `rollup` (the PR numbers a release description aggregates; empty for any other) and
`changes`: `base_ref`, `head_ref`, the two commit SHAs, totals and the rows.

The JSON is written with `--` and `<` as `\u002d\u002d` and `\u003c`: valid JSON, and unable to end
its own comment or open a nested one.

## What `check` enforces, and why

- **A bundle is an overview and a list**, and **nothing folded away declares something** (both
  above).
- **Every section, once, in order, closed.** A reader that finds sections by tag needs them.
- **A revert names what it takes out, and a regeneration its command.** Each is the one thing its
  kind is for.
- **No `<TODO` left.** The skeleton's placeholders are the agent's job; shipping one is the most
  likely failure of an agent in a hurry.
- **The table equals the diff.** Recomputed from the SHAs the data block records, so a check run a
  week later, or on another clone, sees the diff the description was written for.
- **Every candidate answered.** A name or key removed or changed on a _surface_ file (`mod.json`, an
  `__init__`, a CLI module, a settings file, and what a repository adds) is not necessarily a break,
  so the code does not decide; it refuses to let the question go unanswered. A key named `version`
  is ignored: it changes on every release. An object in a JSON list is one name, its `command`,
  `id`, `name` or `key`. A file of the tests is never surface.
- **The declared impact is not below the floor.** A confirmed break is major, a new public name
  minor, a change to shipped code, configuration, infrastructure or dependencies patch, anything
  else none. A repository's own tool configuration at its root (`ruff.toml`, `dprint.json`,
  `repo-tasks.toml` and the like) is dev, and so is a `pyproject.toml` whose change is only its
  dependency groups, a checker's or test runner's `[tool.*]` table, or a `.dev` version. Neither
  raises candidates. A `[[rule]]` in `pr-scribe.toml` overrides it.
- **`Co-Authored-By` names a model and a version**, because the history is how a later reader learns
  who wrote what, and `Claude` alone says nothing. A release carries its commits' co-authors, people
  included, so there one line that names a model is enough.
- **One-line trailers.** A wrapped trailer ends the block for git, which then parses none of the
  trailers above or below it.
- **A release says at least what its pull requests said** (when `rollup` is set): not a lower impact
  than any of them declared, and every breaking change and required action they carry is present.
  The PRs are read from the cache as they were sealed.
- **The data block equals what the prose derives.**
- **At merge only:** the recorded head equals the PR's head (`--match-head-commit` repeats the guard
  on the host's side), checks on that exact commit are green, and workflow files with no reported
  check is a refusal.

Two lengths are only warnings, 150 words of summary and 500 in all, because a refusal over length
teaches a wrapper to skip the check, and the author owns the text. The structure of a description
alone is about 250 words before folding, so a lower limit would warn on every one.

What it cannot do: prove that a `Ran:` bullet was run. The `Verified:` trailers come from recorded
evidence for a clean tree, which is the strongest thing a script on one machine can offer; a bullet
typed by hand is a claim.

## The squash message

`squash` (and `merge`) keep the commit-worthy subset, because `git log` read by an agent should not
carry tables: the title, the summary, one `BREAKING CHANGE: what — migration` line per breaking
change, one `Action required: …` line per required action, then the trailers as the last block. The
two prefixes are the ones `release-herald` already treats as breaking and action-required signals.
The title gets the host's `(#N)` back, because an explicit subject replaces it and it is how a
commit finds its PR. A merge commit (a release, a hotfix, a back merge) takes its subject from the
pull request's title instead, with the same suffix, so the history reads
`Merge v1.2.0 into develop
(#41)`. Three trailers are computed and appended unless the author wrote
the key: `Impact:` (none, patch, minor or major), `Shipped:` (the kinds of file that reach a
consumer) and `Dev:` (the kinds that only reach the people building it), and each bullet under
`Not run:` becomes a `Not-verified:` line, so `git log --format='%(trailers:key=Impact,valueonly)'`
answers a question about semver level with no network. The full description stays on the PR, and
every version of it in `history`. The summary is kept whole: cutting it to its first paragraph was
tried and dropped, because in a bundle the list of members comes after that paragraph and is the
part of the history worth keeping.

## Which pull requests are not squashed

`merge` reads the method from the head's name: `release/*`, `hotfix/*` and `sync/*` get a merge
commit, anything else is squashed, and `--method` overrides it. A squash of any of the three puts a
commit on one long-lived branch that the other does not hold, so the merge base stays behind.
Rehearsed 2026-12-22: after a squashed release the next one came out `CONFLICTING` as soon as
`develop` touched a file `main` holds, and a plain back merge conflicted too; after a merge commit
it was `MERGEABLE`.

- The merge commit's subject is the pull request's title with its number, and the release's list
  stays in the pull request.
- A ruleset sees the target branch and not the head, so `develop` has to allow both methods and the
  choice is made here. `main` can allow merge commits alone.
- Do not require `main`'s pull requests to be up to date with it: a release that follows a
  merge-commit release shows as `BEHIND` and would be blocked.

## The cache and the state

- **Cache** (`~/.cache/pr-scribe/<host>/<owner>/<repo>/prs/`): `<n>.md` (front matter, description,
  checks, reviews, comments, commits, files), `<n>.body.md` (the body, verbatim) and `index.md` (one
  row per PR, small enough for a program that reads files with a size cap). Disposable.
- **State** (`~/.local/state/pr-scribe/<host>/<owner>/<repo>/`): `prs/<n>/history/` (a new file
  whenever the body differs from every earlier one) and `evidence.jsonl` (what the gate ran, on
  which tree, with what exit code). Not disposable.
- Text written by other people is wrapped in `<!-- untrusted:begin NAME -->` markers in the page.

## Reading a section from another skill

A skill does not import this script; it reads the format. For one section of a PR:
`python3 <skill dir>/scripts/pr_scribe.py sections get <n> breaking --json`, or in code, the regex
`<!-- prs:section (\w+) -->\n(.*?)\n<!-- /prs:section \1 -->` over the body, and the `prs:data`
comment for the facts. A body with no `<!-- prs:v1 -->` marker is not one of ours, and a reader
falls back to what it did before. A section's text starts with its `## Heading`, which names it for
a human and carries no information: a reader drops it. `release-herald` reads a PR this way
(`read_prs` in its script) and a unit test feeds it a description this skill sealed, so a format
change that breaks the reader fails the gate here, not at a release.
