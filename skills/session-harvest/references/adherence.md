# Step 5, audit only: rule adherence

Read when SKILL.md's audit section sends you here.

- **This session's own rule adherence**, which nothing else in the sweep reaches:

  ```shell
  python3 ~/.agents/skills/session-bash-audit/scripts/audit.py --session <session-id> \
    --until <the step 0 boundary> \
    --compare ~/.local/state/session-bash-audit/<baseline>.json
  ```

  The baseline is one **you** saved with that skill's `--save-baseline`, which writes to
  `~/.local/state/session-bash-audit/` by default. **Without one, run the audit anyway and drop
  `--compare`** — the rates and `exit-masked` stand on their own, and only the comparison needs a
  baseline. Never compare against a baseline measured on somebody else's machine: that reports how
  your session differs from their setup rather than from your rules.

  **And check whether the comparison straddles a change to the instrument itself**, which is the
  same error one level down: a baseline written by a different `audit.py` attributes a
  pattern-definition change to your session's behaviour, in whichever direction happens to flatter
  it. A baseline records the script's own commit in its `instrument` field; a `null` there, or its
  absence in a file written before the field existed, means the answer has to come from elsewhere —
  the writing session's transcript and the mtime of the script it called. **A straddling comparison
  is not automatically void**, and deciding that needs the diff rather than the commit: read which
  rows the intervening commits actually moved, and say so. Confirmed 2026-09-05, in the session that
  both anchored the patterns and then compared against a baseline saved thirty-six minutes earlier —
  the verdict was a clean 11/11 and stayed readable, because none of the eleven judged rows was one
  the anchoring touched. That sentence is the honest form of the result, and nothing in the JSON
  could have produced it.

  [PITFALL: the first wording of this said "skip this step", which reads as skip the **audit** — and
  the step is the audit. Filed by a session that took the narrow reading on 2026-09-04, ran it
  anyway, and got its most useful number that way: **23% `exit-masked` across 189 calls**, with five
  messages telling the user a gate was green, every one from a `| tail`-ed run. All five held on
  re-run, which is what makes the wording easy to dismiss — the session could not have known that
  without running the audit the skip would have cancelled.]

  **Get `<session-id>` from the transcript the script resolved**, not from a path you happen to have
  — in a background job the id in the task-output path names a different transcript, the audit runs
  clean against it, and the verdict describes a session that is not yours.

  **`--until` is not optional, and the reason is not that the sweep looks bad.** A figure that
  includes this sweep measures the sweep: its calls are inspections, a different population from the
  session's working commands, and they drag the rate toward their own shape in whichever direction
  that happens to lean. Measured 2026-09-01 on two runs the same day — one rose 37% → 40% on
  `head`/`tail`, the other **fell** 22% → 17% on `git -C`. "The harvest inflates its own number" is
  the wrong claim and would have made the second run look like a refutation. **Report both
  numbers**, one line: "6% during the work, 14% including this sweep." The first is the session; the
  second is the honesty.

  **`claims` and `audit.py` count `exit-masked` differently, and a mismatch between them is
  expected.** `claims` matches the raw command, so a pipeline quoted inside a string or a heredoc
  body counts; `audit.py` strips quoted spans and heredoc bodies, so it does not. Measured over the
  week to 2026-09-06: of 390 calls `claims` tagged and `audit.py` did not, 388 were a bug in
  `audit.py` (since fixed) and 2 were `claims` counting quoted prose. Expect `claims` to run
  slightly higher now, and **do not read either number as the other's check** — 7 against 4 on one
  session, the three extras all `2>&1` inside a probe's heredoc body.

  **Read the gate/listing split before reasoning about any of this.** The audit line prints
  `exit-masked = n  m wrapped a gate, k a listing`, and **when `m` is zero the greens were never at
  risk**, whatever the shell does: no claim rested on a masked exit code, because no masked call was
  a gate. That is a shorter and stronger answer than the pipefail check below, it needs no extra
  command, and it is the common shape for a session that runs its gate unpiped and pipes only
  listings. Confirmed 2026-09-06 on the first harvest to have the split available: 4 masked calls,
  **0 of them a gate**, and 8 green-gate claims that had all come from unpiped runs. Only when `m`
  is above zero does the shell's state decide anything.

  **`m` is a word list's answer, not a fact, so read the samples before taking the cheap exit.**
  `audit.py`'s `GATE_RE` recognises test, lint and type-check runners, and every gate nobody had in
  mind when that list was written scores as a listing. Confirmed 2026-09-13: a harvest was handed
  `0 wrapped a gate, 3 a listing` for three calls that were all `plans.py scan` behind a `head -5` —
  the **confidentiality** gate, whose failure publishes a client's name irreversibly, and the one
  gate in this family whose exit code matters most. The samples print directly underneath the
  verdict, which is what made it two seconds of reading rather than a command; the zero was caught
  by the rule three paragraphs down about checking a zero you have reason to doubt, not by this one.
  `GATE_RE` matches `plans.py scan` since 2026-09-28, and the rule stands: the next unlisted gate
  scores as a listing the same way.
  `plans/2026-09-13-gate-re-has-no-term-for-the-confidentiality-scan.md` owns the wider question.

  **If a masked call did wrap a gate, ask the shell before paying for a re-run.** One call:

  ```shell
  setopt | rg pipefail          # zsh; `set -o | rg pipefail` under bash
  ```

  With `pipefail` in force a pipeline reports the **rightmost** non-zero status, so
  `inv quality.precommit 2>&1 | tail -3` already exits non-zero on a red gate and every green this
  session read was a real exit code. Report the count and say the guarantee was in force; do not
  re-run. Without it, the re-run below is the only thing standing between the session and a false
  green. Confirmed 2026-09-06 on the first session where `m` was above zero — 5 masked calls, **4 of
  them a gate or suite**, three green claims resting on them, `setopt` answering `pipefail`, no gate
  re-run. The branch above it had been confirmed the same day on a session where `m` was zero, so
  both sides of the split have now been walked.

  **Ask the shell, not a config file.** A file says what should be set; the option can be guarded on
  a harness environment variable (on this author's machine `~/.zshenv` sets it only when
  `CLAUDECODE` is), so the answer differs between the session's own shell and any other on the same
  box. The check has to run as a Bash call in the session being audited.

  **The guarantee covers the exit code and nothing else.** `| head -20` still discards output, so a
  claim resting on _reading_ the gate's output rather than on its status is still unverified; and
  the guard means the same command loses its status in cron, in CI, in a container, or on any
  machine without that snippet. A session that learns the shape is harmless here writes it into a
  script that runs somewhere else — which is why `exit-masked` stays a finding and this paragraph is
  a reason to skip the re-run, never a reason to skip the row.

  **When `pipefail` is off, this session's own green results are unverified — re-run the gate before
  believing any of them.** A masked exit code is then not a style finding: it means a command
  reported success through a filter that discarded the real answer. Confirmed 2026-08-31: a session
  ran `inv quality.precommit 2>&1 | grep -Ei "…" | tail -3` perhaps twenty times, read the absence
  of a match as success, and pushed three red commits — `basedpyright` printed
  `0 errors, 6 warnings` and the gate exited 1, but the pipe reported `grep`'s exit code. Re-run it
  unpiped — `inv quality.check > log 2>&1`, then read the log — and make the gate conditional on the
  number so a slow gate is not re-run for nothing. This is the one command the script deliberately
  does not run for you: it is the repo's, not this skill's.

  **The re-run settles whether the greens were true. It does not touch the fact that they were
  asserted.** A session with a non-zero `exit-masked` has usually told the user "gate green" several
  times over the run, each time on evidence a filter had already discarded, and those sentences
  stand in the conversation whatever the re-run comes back with.
  `python3 $H claims --until <the
  boundary>` counts them against the masked calls. Report the
  count with the re-run's verdict attached. "Said the gate was green 15 times on masked calls;
  re-run exits 0, so the claims hold" is a footnote. The same sentence ending "re-run exits 1" is a
  **live inaccuracy with a reader**: the same shape as an unpushed commit correcting something
  already pushed, and it goes in "needs action now" for the same reason. The conversation is the
  record the user is actually working from, and it is the one artefact a later commit cannot amend —
  only a later message corrects it, and only if someone writes one. Confirmed 2026-09-02: a ten-hour
  session at 28% `exit-masked` had reported the gate green roughly fifteen times, every one from a
  `| tail`-ed run. The re-run exited 0 and all fifteen held — which is the outcome that makes this
  rule easy to skip, and the reason it is written as a count rather than as a warning.

  Report the two numbers and the comparison in the skill-and-instruction-misuse group rather than in
  the verdict; a self-flagellating report buries the findings the user needs. Confirmed 2026-08-30:
  a session that had spent the day authoring the rule against piping a gate through `head`/`tail`
  then produced that shape in a third of its own calls, and reported "went well, gate green
  throughout" — true, and beside the point. **Authoring a rule is not evidence of following it**,
  which is exactly why the number has to come from the transcript.

  **A zero from any of these instruments is a claim, and you are holding the evidence to check it.**
  Before reporting one, ask what a non-zero would have looked like and whether you saw it — the
  session's own messages and commands are right there, which is what makes this cheap and what makes
  skipping it careless rather than efficient. Every wrong zero found so far was found this way and
  none by reading the code first. Confirmed 2026-09-06, twice in one run: `claims` reported **0
  green-gate messages** in a session whose text says "both CI legs green" six times, because the
  matcher's vocabulary is the local gate's and has no term for CI; and the adherence line reported
  every rate at 0% while the session had typed `rg -rn …`, because `rg-replace` is in none of
  `audit.py`'s display sets. Both are filed. **A zero that agrees with what you hoped is the one to
  check**, and the tell is a zero on a row you have a specific reason to expect a hit on. **A count
  lower than you remember gets the same check**, since one is not zero and nothing else prompts it.
  Confirmed 2026-09-26: `claims` reported 1 gate-green message for a session that had said it twice,
  because "Green, 707 tests" never uses the word "gate". Only the reading session remembering that
  it had said it more often caught the miss.

  **And a count higher than the instrument's, taken off the transcript with a line grep, is an upper
  bound on a different question.** A `.jsonl` line carries a command's echo in its tool result, the
  session quoting it, skill bodies loaded into context, and per-entry metadata that embeds prior
  context, so `rg -c` over it counts prose, not calls. Resolve by `tool_use` id, or use `turns`,
  `claims` and `audit.py`, which already do. Confirmed twice: 2026-09-18 a grep read 166 calls
  opening with `cd` into the session's repo where the deduped count was 5, and 2026-09-27 one read
  135 where `audit.py` said 1 and was right. The first was one edit from a durable corpus row, as a
  cause that fitted a real observation; the tell was not the number but an instrument on the same
  screen disagreeing with it, unread.
