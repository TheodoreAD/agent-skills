---
name: release-herald
description: "Use when writing the release notes for your own repository's release — drafting the GitHub release for a tag from every pull request and commit since the previous release, working out what users must change (breaking, API and configuration changes, deprecations), listing what the release publishes (packages, images, charts, on any registry), or creating that GitHub release as a draft through gh, on github.com or GitHub Enterprise Server. Handles gitflow (squash-merged feature PRs, release and hotfix PRs into main) and trunk repos, and says when PR descriptions or commit messages are too thin to write from. Not for judging someone else's package or its release cadence, and never cuts, bumps, tags or pushes anything."
license: MIT
compatibility: "Python 3.11+ (stdlib only) and gh, authenticated for the repository's host — github.com or GitHub Enterprise Server. Reaches that host's REST and GraphQL APIs through gh only; never runs git. Writes under ~/.config, ~/.cache and ~/.local/state (release-herald/; the XDG variables are honoured), and on the host only when asked: one comment on a release pull request, and a GitHub release, as a draft by default."
---

# A release users can act on

Release notes are for the people who **use** what a repository ships. They lead with what those
people must change, then what is new for them, then everything else. This skill collects the whole
change set between two releases through `gh`, without touching git. It grades how much the PR
descriptions and commit messages actually say, and hands you a digest to write from. Writing is the
part left to you.

Two rules hold throughout. **Draft from what the pull requests and commits say, and never invent a
change, a migration step or a version.** **Never tag, bump, push or publish on your own
initiative**: the default output is markdown, and creating the release is a separate step the user
asks for.

## What this skill reads, runs and writes

- **Reads**: through `gh`, the repository's tags, commits, compare ranges, pull requests (title,
  body, labels, files, commits, linked issues), file diffs for the files that count as user-facing
  surface, `.github/workflows/*`, Actions variables, runs, jobs and deployments, and its file tree.
  Locally, its own config, cache and drafts.
- **Runs**: `gh repo view`, `gh api` (REST and GraphQL, always with `--hostname`; `propose` sends a
  POST or a PATCH, everything else reads), and `gh release view|create|edit` (always with
  `-R HOST/OWNER/REPO`). Never `git`. With no `--repo`, `gh` itself reads the current directory's
  remote, once, to name the repository.
- **Writes**:
  - `setup --accept` writes the per-repository config at
    `~/.config/release-herald/repos/<host>/<owner>/<repo>.toml`.
  - `collect` writes the collected JSON and the digest to `~/.cache/release-herald/…`, and the draft
    under `~/.local/state/release-herald/…`: a new one with its words left to fill in, or only the
    computed part of the one already there.
  - `seal` rewrites the computed part of the notes file it is given.
  - `setup` writes its proposal to `~/.local/state/release-herald/…`.
  - `publish` creates a GitHub release: a **draft** unless `--live`; `--update` replaces an existing
    release's notes.
  - `propose` creates one comment on the release pull request it is given, or edits that comment.
    Nothing else changes on the host.
  - Nothing is ever written into the repository's working tree.
- **Network**: the repository's own host only, through `gh`. Package registries are never contacted;
  where an artifact lives is read from the workflows and confirmed by the user.

The paths are the Linux layout **on every OS**, and `$XDG_CONFIG_HOME`, `$XDG_CACHE_HOME` and
`$XDG_STATE_HOME` override them. A repository's config is keyed by its **URL on its host**, never by
a working-tree path, so a worktree, a second clone, or a session outside any checkout all find the
same file.

## Run the script

[`scripts/herald.py`](scripts/herald.py) holds every deterministic step. `S` is this skill's
directory.

```shell
python3 $S/scripts/herald.py repo [--repo HOST/OWNER/REPO]       # host, flow, config path
python3 $S/scripts/herald.py setup                               # first time per repo: a proposal
python3 $S/scripts/herald.py setup --accept <proposal.toml>      # after the user confirms it
python3 $S/scripts/herald.py collect --tag v1.2.0                # change set, digest, the draft
python3 $S/scripts/herald.py seal <draft.md> --tag v1.2.0        # renew its computed part
python3 $S/scripts/herald.py check <draft.md> --tag v1.2.0 [--dropped 12,15]
python3 $S/scripts/herald.py publish --tag v1.2.0 --notes-file <draft.md>   # a draft release
python3 $S/scripts/herald.py explain                             # how quality is graded

# before there is a tag, on the release's open pull request N
python3 $S/scripts/herald.py collect --proposed 1.2.0 --head release/1.2.0
python3 $S/scripts/herald.py propose --pr N --notes-file <draft.md>  # post, or edit in place
python3 $S/scripts/herald.py propose --pr N --refresh            # after more commits on the branch
python3 $S/scripts/herald.py publish --tag v1.2.0 --notes-from-pr N  # once it is tagged
```

`--repo` takes `HOST/OWNER/REPO`, `OWNER/REPO` or any URL; without it, the current directory's
repository. **Pass it whenever the user names a repository or a host.** A corporate GHES repository
needs nothing else, because the host comes from the repository's URL and no host is written into the
script. Every subcommand takes `--json`.

## The procedure

1. **Resolve.** Run `repo` and check the host, the repository and the flow it reports. If any of
   them is wrong, stop and ask.
2. **First time for this repository, or `collect` says the workflows changed: set up.** `setup`
   proposes three things:
   - **the flow** — gitflow when a `develop` branch exists
   - **the surface** — which files count as API or configuration
   - **the artifacts** — read from the release workflows: a job's `environment.url`, registry
     logins, `pypi-publish`, `uv`/`twine`/`npm publish`, JFrog `jf rt upload`/`jf docker push`,
     `docker push`, `helm push`, `aws s3 cp`, release actions, task-runner publish steps — then
     checked against the previous release's runs and deployments

   **Show the proposal to the user and have them confirm or correct it.** A destination held in a
   secret, or published by a task runner such as `inv dist.publish`, cannot be read — ask for it.
   Then `setup --accept`. Do not spend effort reading registries to verify a destination; the user's
   answer is the source.
3. **Collect.** `collect --tag <tag>` picks the previous release by version: a final release
   compares against the previous final (release candidates in between are skipped), a pre-release
   against the previous tag of any kind. `--previous` overrides. Read its summary.
4. **Report the signal before drafting, every time.** Tell the user the quality counts — items, PR
   descriptions and commit messages, each graded empty / thin / adequate / rich. On a **low-signal
   warning** (half or more of the kept items thin or empty), say plainly that there is little to go
   on and list the weakest items with their links. Let the user choose: enrich those PRs first, or
   proceed, with those entries written from title and diff only.
5. **Draft** from the digest, in the file `collect` printed (`draft to:`): replace every
   `<TODO: …>`, following the template below, and leave what is between the `herald:auto` markers
   alone.
6. **Check.** `check <draft> --tag <tag>`. Fix every error; read every warning. When it says the
   computed part is not what the change set says, run `seal`. **Then read them as their readers**,
   in a repository that uses repo-tasks: "Read them before they go out" below.
7. **Show the user the notes** together with:
   - the range and flow used
   - what was excluded, and why
   - which entries are thin
   - any deprecation without a removal version
   - any artifact without a confirmed destination
8. **Only when asked, create the release**: `publish --tag <tag> --notes-file <draft>` makes a
   **draft**. `--live` publishes, and needs the user's words saying so. `--update` replaces the
   notes of an existing release. `publish` refuses when the tag is not on the remote — it never
   creates a tag — and when a release already exists without `--update`. It re-runs `check` first. A
   notes file over the host's 125,000 characters goes out as a shortened copy: the least important
   changes leave the list, and it says how many. `check` warns beforehand.

## Read them before they go out

**In a repository that uses repo-tasks** (`pyproject.toml` names it), for every release, twice.

As a user with a lot of work of their own:

- Does this break me, and what exactly do I type?
- Is there something here I want? I give it ten seconds.
- Can I stop after the first screen without missing something I must do?

As somebody who installs it for the first time: does the first command work as written, and do I
know what it may read, write and send?

**Make each part quick to use or to skip, not the whole thing short.** Fix what fails and `check`
again. **Then ask of each fix whether a tool caused it**, or a pull request description that never
said it. Those go into a plan with `plan-conveyor`, filed for the repository that owns the tool
(repo-tasks for its tasks, the skill's own for this one and `pr-scribe`), with the release and the
words quoted. Search the open plans first and add to the one that is there. A reading that found
nothing files nothing.

## The proposal: notes that are reviewed with the release

In a flow with a release pull request, write the notes while it is open. They are then reviewed with
what they describe, and publishing is one command.

1. `collect --proposed <version> --head <branch>` does what `collect --tag` does for a branch that
   is pushed and not tagged. Draft from its digest as above. Link documentation as
   `URL/blob/<branch>/…`; publishing points those links at the tag.
2. `propose --pr N --notes-file <draft>` runs `check` and puts the notes on the pull request as one
   comment, "Release notes proposal for vX.Y.Z", with the commit or the release candidate it was
   drafted at. Running it again edits that comment. On an error from `check` nothing is posted.
3. After more commits or another candidate, `propose --pr N --refresh` collects again and renews the
   changelog, the data block and the commit, leaving the words alone. It exits 1 and names what the
   words now miss: a declared break or action that is not under Action required, or a break or
   feature that arrived since. Edit the draft and propose again, or leave the words when you judge
   the newcomer needs none: it is named once.
4. The merge freezes the comment, and `propose` refuses from then on. After the tag,
   `publish --tag <tag> --notes-from-pr N` makes the draft release from it, without its title.

The comment writes authors without `@`, which would notify each of them, and the release page writes
`@login`. Only a comment by somebody who can write to the repository counts as the proposal, since
anybody can comment on a public pull request. Notes too long for a comment lose their least
important lines, and say how many. `--pulls-repo` is for a rehearsal: it reads the pull requests
from another repository that holds the same commits.

## How the change set is found

**Trunk**: every commit between the two tags. Each is mapped to its merged pull request, and commits
with no PR are kept as **direct commits**.

**Gitflow**:

- A release is a merged pull request **into the production branch**. It is identified by its base,
  so a release branch named by hand, `rel-1.2` say, is found as surely as `release/1.2`. That PR is
  a container. Its changes are the PRs behind its commits, and its own description becomes
  release-level context for the overview.
- Two comparisons are tried: from the previous tag, and from the previous release PR's branch tip.
  The one with fewer commits is used. When release PRs are squash-merged into `main`, the previous
  tag reaches back to the start of history and the previous release's tip does not. For a hotfix it
  is the other way round. For merge-committed releases the two agree.
- Back-merges (`sync/*`, with every commit that came through one), version bumps and merge commits
  are excluded, in commits mode too, and the digest says so. A change that touches only internal
  paths is excluded from the digest's items and still listed in the notes, under Internal. A pull
  request that a hotfix already brought into the previous release is excluded by its `(#N)`.

**Squash-merged PRs** contribute their description and their squash commit message.
**Merge-committed PRs** contribute their description **and** their individual commit messages. Read
both. In commits mode (`--source commits`, or automatic when most commits have no PR), every commit
is its own entry.

**A description sealed by the `pr-scribe` skill** (it starts with `<!-- prs:v1 -->`) is read by its
data block instead of pasted: the item shows the author's declared impact, the summary, the breaking
changes with their migrations, the actions asked of users and what was not verified, and omits the
computed table, the trailers, the squash copy and the patches, which restate the same facts. The
digest header then adds **declared impact** beside the tag bump, so a `minor` tag that carries a
declared `major` is visible. When a signal reads an item as breaking and the author declared none,
the item says so: ask before writing it up. Anything not sealed is shown whole, as before.

Per item, the digest marks **signals**, which are evidence, not verdicts:

- **BREAKING?** — a label, a `!:` title, or "BREAKING CHANGE" / "action required" in the text
- **surface** — a changed file matching the repository's surface globs, with that file's diff
  included
- **deprecation**, **security** (a CVE or GHSA id)
- **docs** — the files a "See …" link should point at

Read the surface diffs. A renamed key, a changed default or a removed parameter is a change the user
must act on, whether or not anyone labelled it.

## The notes

```markdown
<Overview: what users get, in their terms. Patch: one line at most. Minor: one to three sentences.
Major: one short paragraph.> <Always: "No action is required to upgrade." or "N changes require
action, see below.">

## ⚠ Action required

### Breaking changes

**<What changed>** ([#N](URL/pull/N)) Previously, <old>. Now, <new>. This affects <who>. To migrate,
<step or snippet>. <Opt-out, or none.>

### Configuration changes

- `app.toml`: `old.key` → `new.key`; `x` now defaults to `Y` (was `Z`). ([#N](URL/pull/N))

### Deprecations

- `<thing>` is deprecated and will be removed in <version>. Use `<replacement>` instead.
  ([#N](URL/pull/N))

### Security

- <CVE/GHSA id>: <one line>. ([#N](URL/pull/N))

## Highlights

### <Feature>

<One to three sentences.> <Usage a reader can copy, e.g. "Pass `max_retries=` to `submit()` to stop
retrying after N attempts."> See [docs/retries.md](URL/blob/TAG/docs/retries.md).

## Try it

- `<command, key or setting>`: <what the reader will see>

<!-- herald:auto changes --> … the computed layer … <!-- /herald:auto changes -->
<!-- herald:data … -->
```

**The notes have two layers, and only the first is yours.** The words, down to "Try it", are for a
person deciding whether to upgrade. Below them the script writes every change on one line, grouped
by type (Breaking, Features, Fixes, Performance, Other, Documentation, Dependencies, Internal) and
ranked inside each group by declared impact, then by whether it reaches users. Then come the
artifacts, the compare link, and the same rows as JSON in a hidden `herald:data` comment, which is
what a program reads. `collect` writes that layer into the draft, `seal` renews it, and `check`
fails when it was edited by hand. A change in the wrong group is fixed at its source: a `Type:`
trailer in its pull request (`feature`, `fix`, `performance`, `documentation`, `dependency`,
`internal`, `breaking`) decides over everything the script infers.

- **Omit every empty section.** A patch release has no Highlights.
- **Past tense, from the user's side.** The words say what changed for a user. The titles are
  already in the list below, so never repeat them as prose, and never paste a commit log.
- **Nothing from the review.** No `Verified:` line, no trailer, no verification or review section:
  `check` refuses them. They stay in the pull requests, one click away.
- **Compact links.** The link text is `#N` and nothing more. A direct commit is linked by its short
  sha. Every link is built from the URL the digest names as its link base: never a bare `#N`, which
  links only inside a release body, and never a typed host.
- **What an author declared users must do is always under Action required.** `check` fails when a
  sealed description's breaking change or required action is not linked there. When you judge that
  it does not concern users after all, say so with `seal --dropped N`, which records it, and tell
  the user.
- **Name the exact key, flag, function, parameter, endpoint or environment variable**, in backticks.
- A deprecation names its removal version. If none is given, write "in a future release" and tell
  the user.
- **One to three highlights**, each with usage and a link to the documentation at the tag. That is
  where "how to use the new feature" lives: next to the feature, near the top, where a skimming
  reader still is.

Why this shape and not another is in [`references/research.md`](references/research.md): 21
projects' release notes, the published writing guides, and the `gh` and API behaviour every step
above relies on.

## Configuration

The proposal `setup` writes is the config, with comments. The keys are:

| key                                       | what it does                                                                                            |
| ----------------------------------------- | ------------------------------------------------------------------------------------------------------- |
| `url`                                     | the repository it belongs to                                                                            |
| `flow`                                    | `gitflow` or `trunk`; delete the key to detect on every run                                             |
| `production_branch`, `integration_branch` | the branch names, when they are not the default branch and `develop`                                    |
| `source`                                  | `auto`, `prs` or `commits`                                                                              |
| `surface`                                 | globs for files whose change is user-facing                                                             |
| `[exclude]`                               | `labels`, `title_prefixes`, `head_patterns`, `internal_paths`, `dependency_authors`                     |
| `[[artifacts]]`                           | `kind`, `name`, `destination` (with `{version}` / `{tag}`), `workflow`, `job`, `evidence`, `confidence` |
| `workflow_digest`                         | what the artifact answer was derived from; a change makes `collect` say so                              |

Edit the file by hand whenever that is quicker than re-running `setup`.

## Without the skill

[`references/prompt.md`](references/prompt.md) is the whole procedure as one prompt: the `gh` and
GraphQL calls, the gitflow rule, the quality rubric and the template. Anyone can paste it into an
agent that has `gh`, without installing anything. Its GraphQL and thresholds are the script's own,
kept identical by a test.
