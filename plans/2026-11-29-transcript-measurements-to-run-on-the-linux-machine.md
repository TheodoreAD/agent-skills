---
status: idea
updated: 2026-11-29
---

# Transcript measurements to run on the Linux machine

## Context

Settling the plan backlog on 2026-11-29 left about a dozen questions that a cheap local measurement
over **session transcripts** would answer. That session ran on the Windows machine. The user's
guidance there, verbatim: "this windows machine has little activity compared to the linux machine,
but it's a bit more recent. many skills were built on the linux side with bash. make sure you weigh
that when constructing your strategy."

So none of these were measured there. The Windows transcripts are few and recent, and none use the
Bash tool, because it is disabled there in favour of PowerShell. A rate taken from them would look
representative and not be. The measurements whose evidence is the same on both machines (git
history, committed plans, skill files, code) were run on Windows that day and recorded in their own
plans.

Run these from an agent-skills session on the Linux machine, cheapest and newest first. Record each
result in its plan, in the shape that day used:

- **When it settles the question:** replace the block with
  `Settled <date> by measuring <what> (local evidence): <answer>`, then
  `The question as it stood: <the original text>`.
- **When it only informs:** add a `Measured <date> (local evidence): <numbers>` paragraph under the
  block.

## The measurements

1. **`2026-09-26-claims-misses-checks-pass-and-counts-quoted-phrases.md`, two blocks.** For the
   narrower "checks pass" pattern, measure the candidate regexes over the transcripts as the
   31-of-1,191 count did. For blanking quoted spans, re-run `claims` with spans blanked and count
   the real claims lost. Use `session-harvest`'s `harvest.py claims`.
2. **`2026-09-12-harvest-should-ask-what-the-context-is-still-worth.md`:** how to detect a finding
   that reached no file. Run the "subagent finished, no commit followed" and "long turn, no write"
   heuristics over real transcripts, and count the false positives.
3. **`2026-09-05-piping-a-pty-command-deadlocks-after-it-succeeds.md`:** count
   `inv … | head`/`| tail` hangs and timeouts across the Bash corpus. The plan decides only at a
   second instance.
4. **`2026-09-07-listing-budget-truncates-real-sessions.md`, two blocks.** Break the observed
   19.7k-character listing down by origin, and read the two real truncated listings against those
   sessions' requests.
5. **`2026-09-07-web-fetch-instead-of-clone-is-unmeasured.md`:** prototype the fetch-versus-clone
   counter and read samples, to tell a legitimate fetch from a lazy one.
6. **`2026-09-03-skill-dependencies-and-bundling.md`:** add a per-session skill-name set to `Usage`
   in `fitness.py`, then compute which skills fire together.
7. **`2026-09-04-session-rule-adherence-evidence.md`:** pull the one unexplained
   `git-mutating-in-chain` hit's full command with `audit.py --json`, if that transcript still
   exists.
8. **`2026-09-07-research-md-table-prints-the-rates-it-corrects.md`:** where sample 8's row came
   from. Re-run `audit.py` over that transcript's window, if it still exists.
9. **`2026-09-01-conventional-commits-and-emoji.md`:** does a type prefix help an agent? Count how
   often agents filter `git log` by category in the transcripts.
10. **`2026-08-29-scan-cannot-tell-citation-from-disclosure.md`:** how often a citation collides
    with a work root. Run `plans.py scan` across every repo and the store there and classify the
    hits. The work roots live on that machine, so the counts can name nothing. Report shapes and
    numbers only.
11. **The heredoc rows added 2026-11-29**, in
    `2026-11-08-bash-audit-heredoc-row-counts-sanctioned-rewrites.md`: run `audit.py --days 30` and
    read the `heredoc-write`, `heredoc-rewrite` and `heredoc-rewrite-unread` samples.

Beyond these, the costly measurements (`claude -p` trigger runs, installing other harnesses) are
listed in their own plans and were not attempted.

## A disposable Linux environment on the Windows machine

The user, 2026-11-29: "you may test anything you need linux-side by installing things with
power-user-linux-setup in wsl, cloning the repos in wsl under ~/projects and going wild there, we
can always tear it down and recreate with the scripts."

So Linux-side **behaviour** can be tested from the Windows machine without asking first. Install
through power-user-linux-setup in WSL, clone the personal repos under WSL's `~/projects`, and treat
the whole environment as disposable. It suits the checks the 2026-11-29 plans left `[UNVERIFIED]` on
"the Linux machine":

- harvest's store-mirror and CI rows (`2026-11-27-harvest-open-plans-check-misses-store-mirror.md`,
  `2026-11-25-harvest-ci-check-misses-pull-request-runs.md`);
- `scan` on a file outside a repo (`2026-11-25-scan-cannot-check-a-file-outside-a-repo.md`);
- store-routed `absorb` (`2026-11-25-filings-for-store-routed-repos-are-never-announced.md`);
- the uncommitted-filing hold (`2026-11-08-absorb-takes-a-filing-its-author-is-still-writing.md`);
- `archive_stores` (`2026-11-27-doctor-flags-a-deliberately-identity-less-client-store-forever.md`);
- symlinked skill installs (`2026-11-27-repo-skill-installs-across-the-family.md`).

What a fresh WSL install **cannot** stand in for is the corpus: the measurements above read the
Linux machine's long Bash transcript history, and a new WSL environment has none. Those still run on
the Linux machine itself.

## Open questions

None. Each measurement is defined by its own plan.

## Recommended direction

Work down the list in one Linux session, record results as above, and retire this plan once every
item has either a result in its plan or a note saying why it could not be run, such as an expired
transcript.
