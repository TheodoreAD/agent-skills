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
the whole environment as disposable. **Keep everything on the distro's own disk** (`/home/...`,
ext4), never under `/mnt/c`. The user, 2026-11-29: "make sure to use the native fs, not the windows
disk … the performance will be terrible otheriwse".

**Done 2026-11-29**, in Ubuntu 24.04 under WSL2:

- **Setup:** `install.sh --dev --ref master --bootstrap-only`, then `inv wsl.install --dns=no`. That
  stops at `inv identity.init`, an interactive git-identity wizard, which was skipped because
  nothing is committed from WSL. Repos are cloned over HTTPS into `~/projects`.
- **Two traps for a driving session:**
  - Once `wsl.install` makes zsh the login shell, `wsl.exe -- <cmd>` runs through zsh, which expands
    `$var` before bash sees it. A clone loop then cloned `https://github.com/<owner>/.git` and hung.
    Use `wsl.exe -e bash -lc '…'`.
  - `pkill -f <pattern>` inside `bash -c` matches its own command line and kills it, exit 15.
  - Under `bash -lc`, nvm's node is not on PATH, because PULSE sets nvm up for zsh only. So `npx`
    resolves to the **Windows** one through WSL's PATH interop, runs in `C:\Windows`, and
    `inv agents.install-skills` fails with `Local path does not exist: C:\Windows\skills`. Anything
    that needs node goes through `wsl.exe -e zsh -lic '…'`.
- **The full suite:** 1582 passed, 16 skipped, in **25 s**. The same suite takes about 7.5 minutes
  on the Windows machine. The symlink and POSIX-mode tests that Windows skips all ran and passed.
- **plan-conveyor, end to end on a disposable machine** under `~/e2e`: invented client roots, its
  own config and stores, driven through the real CLI:
  - `scan --path` on a file outside every repo: one hit on a dirty file, exit 1, and none on a clean
    one.
  - A committed filing for a store-routed repo is announced by `absorb` there.
  - An uncommitted filing for a repo-routed repo is held by `absorb --apply`, then absorbed once
    committed.
  - `archive_stores` moves the identity-less client stores from `problems` to "archived by choice".
  - It also found that a store-routed repo was still being told to read an uncommitted filing. That
    is fixed in `44a44ac`.

  The driver is attached: `e2e_setup.py` builds the machine and runs checks A to E, all of the
  above. Copy it into WSL and run `python3 ~/e2e_setup.py`. It deletes and rebuilds `~/e2e` on every
  run, and reads plans.py from `~/projects/agent-skills`. The four plans those checks closed are
  retired. Setting `archive_stores` for the real client roots on the Linux machine is filed for
  power-user-linux-setup.
- **Repo skill installs** (`2026-11-27-repo-skill-installs-across-the-family.md`):
  `inv agents.install-skills` on Linux writes relative symlinks, and the plan's survey reports every
  one current. The shadowing probe is not run: it needs a logged-in Claude Code in WSL, and
  `claude auth status` there says `loggedIn: false`.
- **Not reproducible in WSL:** harvest's store-mirror and CI rows
  (`2026-11-27-harvest-open-plans-check-misses-store-mirror.md`,
  `2026-11-25-harvest-ci-check-misses-pull-request-runs.md`). Both need the real gitflow repo, its
  transcripts and an authenticated `gh`, so they stay with the Linux machine.

What a fresh WSL install **cannot** stand in for is the corpus: the measurements above read the
Linux machine's long Bash transcript history, and a new WSL environment has none. Those still run on
the Linux machine itself.

## Open questions

None. Each measurement is defined by its own plan.

## Recommended direction

Work down the list in one Linux session, record results as above, and retire this plan once every
item has either a result in its plan or a note saying why it could not be run, such as an expired
transcript.

## Attachments

- `e2e_setup.py` — committed, 6 KB, attached 2026-11-29
