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

## Not yet tried

- Trunk flow (no `develop`), a PR whose CI fails, `update` after new commits to an open PR, and a
  GitHub Enterprise Server host. The unit tests cover the logic of each; none was run live.
- Two things need a person: reading a real review thread on a PR, and a PR opened by someone else.
