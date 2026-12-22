---
status: landed
updated: 2026-12-22
source_repo: personal/power-user-linux-setup
source_session: d08021eb-9bff-4355-9e88-ca29b37a2357.jsonl
source_moment: 2026-12-22T11:20:00Z
source_plan: plans/2026-12-22-herdr-tsukimori-first-release.md
---

# A release pull request carries a proposal of the release notes

## Context

The owner (2026-12-22): "the release pr should contain a release note proposal, so that a human
could see what is going to become the release. this could also be good for an agent testing the
release without the context of what was built."

Today the release pull request holds a rollup of the pull requests squashed into the release
(pr-scribe `describe --rollup`), and the release notes are written later, from the tag, by
release-herald, so nobody reviews what the release will say until the draft exists. The proposal
moves that review to the pull request, where the release can still be changed or stopped.

## Evidence

- The first release's rehearsal wrote its notes by hand after the tag (55 lines for 35 pull
  requests, `notes-0.1.0.md` in a scratchpad that is gone); the release pull request was a separate
  3,699-word description that mostly restated the same pull requests as names.
- release-herald `collect` needs a tag; a release branch has none until `release-finalize`, so a
  proposal needs a range that ends at the release branch's head.
- pr-scribe can already read one section of a description for another skill (`SKILL.md`, "reading
  one section"), which is the way the notes can leave the pull request and become the draft release
  without being copied by hand.

## What it would hold

Only what a person deciding the release, or an agent testing it cold, needs; no verification, no
trailers, no review guide (`contributing/change-text.md` in repo-tasks draws the three lines).

- **Upgrade verdict and actions**: what a user must do, what breaks, taken from the pull requests'
  declared sections, so a person sees the release's risk first.
- **What is new, in user terms**, one to three highlights, and the changelog by change type and
  importance (the ranking in `2026-12-22-release-herald-ranked-changelog-and-data-block.md`).
- **How to try it**, for an agent without the context of what was built: for each user-facing
  change, one line saying how to see it working (the command, the key, the setting), so a tester can
  check the release against what it claims. This part is new; no pull request declares it today.

## Open questions

- [DECISION: DECIDED 2026-12-22, the owner: "it should be a persistent second comment, separate from
  the pr description, adequately titled, and not modified after the pr is merged to reflect changes
  that might occur in the actual release. the pr description should talk about what it actually
  does, in the typical pr description format, and the release should have its own format. when in
  doubt, also look at what major projects do for these formats." So: a pull request comment, not a
  section of the description; the description keeps the usual pull request format. (decided
  2026-12-22)]
  - The question as it stood: Where does the proposal live in the description: a tagged section
    (`<!-- prs:section release-notes -->`) so `release-herald publish` and a tester read it by tag,
    or a hidden block? Recommended: a tagged section, read with the existing section reader.
- [DECISION: DECIDED 2026-12-22, the owner: "when pushing, the code should check if the pr
  description and/or release note proposal should change as well, and change them if so". So the
  push step re-derives both and updates them in place until the pull request merges; at merge the
  comment is frozen. (decided 2026-12-22)]
  - The question as it stood: The proposal is stale once another commit lands on the release branch.
    Recommended: it records the head it was drafted at, `check` fails when the head moved, and
    `seal` says to redraft.
- [DECISION: DECIDED 2026-12-22, the owner: "the release note proposal can be whatever size the
  release is, sometimes these can get quite large. there should be platform limits for this." So it
  is outside the 500-word warning; it is bounded by the host instead (GitHub: 65,536 characters for
  a comment, 125,000 for a release body), and a proposal that would not fit is cut by ranking, never
  silently truncated. (decided 2026-12-22)]
  - The question as it stood: Does it count toward the length warning a reviewer gets (500 words)?
    It is the thing being reviewed, so folding it in a `<details>` and counting it separately is
    recommended.
- [DECISION: DECIDED 2026-12-22, the owner: "shouldn't it be for every candidate? how would we know
  when a release is final?" So the proposal is refreshed for every candidate and none is treated as
  the final one; a release is final when its pull request merges into the production branch and the
  tag has no candidate suffix, and that is the moment the comment freezes. (decided 2026-12-22)]
  - The question as it stood: A release candidate cycle (`rc1`, `rc2`) redrafts per candidate; does
    each candidate's pull request carry its own proposal, or only the final?

## Recommended direction

Settled by the owner's answers above (2026-12-22); what is built is not yet any of it.

1. **Two texts, two homes.** The pull request description stays in the usual pull request format and
   says what the release pull request does (the merge, the version, the actions and breaking
   changes). The release note proposal is a second, persistent **comment** on that pull request,
   with a title that says what it is ("Release notes proposal for v0.1.0, draft"), written in the
   release's own format. Before building the format, look at what major projects do for release
   notes and for a release pull request (for example Kubernetes, Rust, Home Assistant, and the
   GitHub generated-notes layout) and record what was taken from each in the pr-scribe and
   release-herald references.
2. **release-herald proposal mode**: `collect --proposed <version> --head <release branch>`, with
   the previous release as today (or the root commit for a first release), writing a draft that
   carries the head SHA and no tag.
3. **Kept current by the push step.** When a commit is pushed to the release branch, the push step
   checks whether the description and the proposal still describe the branch and rewrites whichever
   has moved, in place, with the head SHA it was drafted at. Every release candidate gets this; none
   is special, because only the merge into the production branch (a tag with no candidate suffix)
   makes a release final.
4. **Frozen at the merge.** After the pull request merges, the comment is never edited again, even
   if the published release later differs; the difference is what the release notes' own draft is
   for.
5. **Size is the host's limit, not ours.** The proposal sits outside the 500-word reviewer warning.
   The limit is the platform's (a comment holds 65,536 characters, a release body 125,000), and one
   that would not fit is shortened by the ranking (importance, then type), never cut at the end.
6. `release-herald publish --notes-from-pr N` takes the draft release's body from that comment, so
   what the reviewer read is what is published.
7. A first release rehearsal (`plans/2026-12-22-herdr-tsukimori-first-release.md` in
   power-user-linux-setup) is where this is built and tried, since the first release is where the
   notes matter most.

## Migrated to

- The proposal comment, its refresh, what freezes it and what is published from it:
  `skills/release-herald/SKILL.md`, "The proposal: notes that are reviewed with the release".
- What Kubernetes, Rust, Home Assistant and GitHub's generated notes do:
  `skills/release-herald/references/research.md`.
- `pr_scribe.py refresh`: `skills/pr-scribe/references/format.md`, "Computed parts inside prose".
- Not migrated: posting and editing the comment on a live host is unproven until the rehearsal,
  which `plans/2026-12-22-release-tools-build.md` tracks.
