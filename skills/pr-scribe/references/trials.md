# What the first end-to-end trials found

The skill was run end to end on a public throwaway repository (named with a long hash, so no real
name is held): six pull requests through `develop` into `main`, a tag, release notes by
`release-herald` as a draft. Each was read three ways: as a **reviewer** (the rendered PR), as an
**agent** (`git log` and the cache only, no code checked out), and as a **user** (the release
notes). What each reading found, and what changed.

## As the author

- **A section tag closed with the wrong name** said only "N sections". It now lists what is missing,
  what is unknown, what repeats and what is out of order.
- **The advice for a missing data block was `run seal`**, which cannot work without `--base` and
  `--head`. It now says `seal FILE --base BASE --head HEAD`.
- **`None. <reason>` was refused**, though the skeleton itself invites a reason. Text may follow
  `None.`.
- **`--from-commits` repeated the title** as the first line of the summary. One commit now seeds its
  body only; several seed `**subject.** body` each.
- **A line-ending change looked like removed public names**, because every line differed. Candidates
  are found with `--ignore-cr-at-eol`.
- **An empty `Safe to skip:` was told to write `- None`**, which that group refuses. The hint is per
  group.

## As a reviewer

- The rendered PR hides every tag, as intended (checked with GitHub's own markdown renderer).
- The line "Computed from the diff; `seal` regenerates it." is housekeeping for a tool, not for the
  reviewer. It is now a hidden comment in the section.
- **A new configuration file was invisible**: a PR that added `tallykit.toml` showed no new public
  name because nobody could have listed a file that did not exist. A new shipped configuration file
  is now listed ("new file ...") and counts as a new public name.

## As an agent reading `git log`

- **The squash message lost its PR number**, because an explicit subject replaces GitHub's `(#N)`.
  It is added back: it is how a commit finds its PR.
- **The squash body began with `## Summary`**, a heading from the PR. Section text is now read
  without its heading.
- **Facts were only in the PR.** The message now ends with computed `Impact:`, `Shipped:` and `Dev:`
  trailers: `git log --format='%(trailers:key=Impact,valueonly)'` answers "was anything breaking
  since v1" with no network.

## As a merger

- **A workflow registers a few seconds after a push**, so the first `merge --wait` saw no checks and
  refused ("workflows exist but no check is reported"). With workflow files present, "nothing
  reported yet" is now pending and is waited for, up to the deadline.

## As a user of the release

- **`release-herald`'s digest was 640 lines for six small PRs**: each full description, each squash
  copy and each patch. It now reads a sealed description's data and prints the summary, the declared
  impact, the breaking changes, the actions and what was not verified (125 lines for the same
  release). It also prints the **declared impact** of the range beside the tag bump the version
  numbers imply, so "major in a 0.x minor" is visible instead of inferred.
- **A release described by hand dropped a breaking change** in a test of the guard, and `check`
  refused it three ways (impact, breaking, action). A release description is now assembled from its
  PRs, so that case needs an author to do it on purpose.
- Its notes template (`⚠ Action required` first) held; herald's lint caught a first draft that used
  a heading of my own.

## The second journey: trunk flow, a failing CI run, a fix to an open PR

A second throwaway repository with only `main`. One PR added a function with a bug and a test that
catches it.

- **A failed gate run left no `Verified:` trailer**, and `check` warned that `Ran:` had nothing
  behind it. The ledger cannot be made to say what did not happen.
- **`merge` refused on the failing check by name** while GitHub itself still reported the PR as
  `MERGEABLE`: the host's verdict and the checks' verdict differ, and only the second is the one a
  merge should honour.
- **After a fix commit the old description was refused**: "the description is for 5a7457fa and the
  branch is at a9ca50b5". The guard is the point of recording the SHAs.
- **`seal` left the old trailers in place** after a passing gate run on the fixed tree, so the PR
  would have gone in without the `Verified:` line it had earned. `seal` now replaces `Verified:`
  lines with what the ledger backs for the current clean tree, and leaves the block alone when it
  has nothing (dirty tree, never run, failing).
- **`update` wanted `--pr N`** where `merge`, `show` and `history` take the number first. It is now
  `update N FILE`.
- Trunk flow needed nothing else: release-herald detected `trunk`, mapped the one PR, and showed the
  declared impact.

## Not yet tried

- A GitHub Enterprise Server host (none available), and a PR opened by someone else. The unit tests
  cover the logic; none was run live.
- Reading a real review thread on a PR: it needs a second person.
