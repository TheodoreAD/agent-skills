---
status: landed
updated: 2026-12-22
source_repo: personal/power-user-linux-setup
source_session: d08021eb-9bff-4355-9e88-ca29b37a2357.jsonl
source_moment: 2026-12-22T01:30:00Z
source_plan: plans/2026-12-21-herdr-tsukimori-move-as-pull-requests.md
---

# release-herald: a ranked changelog of every pull request, and a data block for agents

## Context

The user asked (2026-12-22) that release notes present everything in a very structured way,
aggregating the pull-request information that is relevant to users, and also list the pull requests
grouped by change type and importance, so a proper changelog sits at the end for agents, with each
of commit, pull request and release note keeping only what is in scope for it. The reference that
states the three artefacts is `contributing/change-text.md` in repo-tasks.

## Evidence

`references/prompt.md` step 10, read 2026-12-22 in the installed copy:

- "All changes" groups by type (Features, Fixes, Performance, Documentation, Dependencies) and has
  no rule for the order inside a group, so importance is the reader's to infer.
- Step 6 drops back-merges, version bumps, CI/tests/plans-only changes and `internal` labels from
  the notes, so the notes are not a complete changelog: an agent asking what changed finds the
  user-facing subset.
- The published body is prose only. `collect` writes a JSON file of the change set, but it stays in
  the cache and is not part of the release.
- The inputs to rank by already exist on every squash commit: `Impact:`, `Shipped:` and `Dev:`
  trailers written by pr-scribe, readable with
  `git log --format='%(trailers:key=Impact,valueonly)'`.

## Found on a real first release (2026-12-22)

A rehearsal of a repository's first release (35 pull requests, tag `v0.1.0`) ran the skill end to
end:

- `collect --tag v0.1.0` stops with "no previous release found ... pass --previous <tag> (a first
  release has no range)". Passing the repository's root commit as `--previous` works and reports the
  range as `(initial)`, so a first release can default to the root commit instead of refusing.
- `collect`, `check` and `publish` resolve the repository from the working directory, so run from
  outside it they read another repository's cache and fail with "nothing collected"; the error names
  the wrong repository and not the cause. `--repo` exists, and the message should say to pass it.
- `check` has no `--previous`, so it cannot be told about a first release's range; it read the
  collected file and said `clean`, which is right only because `collect` had the root commit.
- All 35 pull request descriptions graded `rich` and the review flag listed 23 as breaking or
  surface: every pull request of a first release is "surface" because every file is new. A first
  release has no consumer to break, so the flag should be quiet when there is no previous release.
- The notes the rehearsal wrote by hand (what to do, what is new, then every pull request by area)
  came to 55 lines for 35 pull requests and read well; the grouping was by area, because titles
  carry no change type. A change type needs a place in the title or a trailer (`Impact:` is not a
  type) before the grouping above can be mechanical.

## Open questions

- [DECISION: DECIDED 2026-12-22 by the owner: internal changes (CI, tests, plans, tooling) get one
  line each under an Internal group, listed and never described. (decided 2026-12-22)]
  - The question as it stood: Do internal changes (CI, tests, plans) appear in the changelog as one
    line each under an "Internal" group, or stay out as they do now? The recommendation lists them,
    never described.
- [DECISION: DECIDED 2026-12-22 by the owner: a hidden HTML comment in the release body, like
  prs:data in a description. (decided 2026-12-22)]
  - The question as it stood: Does the data block go in the release body as a hidden comment, as
    `prs:data` does in a description, or as an attached file?

## Recommended direction

1. The notes have two layers. The upgrade layer is for the person deciding: overview, upgrade
   verdict, action required, one to three highlights. The changelog layer follows it: every pull
   request, one line each.
2. The changelog groups by change type (breaking, features, fixes, performance, documentation,
   dependencies, internal) and ranks inside each group: a break first, then `Impact:` major, minor,
   patch, none, then shipped before development-only. A line is a link, the author, the impact and
   the reach. Internal lines are listed and never described.
3. A hidden `<!-- herald:data … -->` block holds the same rows as JSON, written the way `prs:data`
   is (`--` and `<` escaped), so an agent reads the release without parsing prose.
4. The release carries nothing from the review: no verification, no review guide, no trailers other
   than what ranks a line. `check` fails a note that quotes a verification line or a
   `Co-Authored-By`.

## Built, 2026-12-22

`load_collected()` names the repository and the `--repo` fix (agent-skills `2536745`), and the notes
prompt says each file once with its keys inline (`4215502`). **Not built:** a first release
defaulting `--previous` to the root commit (the compare API needs a base, so the range has to be
listed through the commits API, which is a change to `resolve_range`), the quiet surface flag when
there is no previous release, the two-layer notes with a ranked changelog and the `herald:data`
block: they carry the open questions above and a design the owner has not seen.

## Migrated to

- The two layers, the ranking, the Internal group and the data block:
  `skills/release-herald/SKILL.md` and `skills/release-herald/references/prompt.md`.
- What other projects do, and why this differs: `skills/release-herald/references/research.md`.
- Not migrated: the findings of the first rehearsal, each now fixed in the script.
