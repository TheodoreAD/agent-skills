# Session Bash audit — research and evidence

Dated findings behind `SKILL.md`. Append; don't rewrite history — the value is in the deltas.

**These are one machine's measurements**, taken on the author's setup with its own permission
allowlist, instruction file and repos, and they name that machine's config files by path
(`tools.toml`, `setup.toml`, `contributing/*.md` — all in
[`power-user-linux-setup`](https://github.com/TheodoreAD/power-user-linux-setup)). Read them as a
worked example of the method and as a reference point to compare a run against, not as your own
baseline. The findings that generalize — root causes, harness facts, why a nudge hook was rejected —
are the reason this file ships with the skill; the specific rule edits are not portable and are not
meant to be.

## Contents

- [Baseline 2026-08-24](#baseline-2026-08-24)
- [Root causes (2026-08-24)](#root-causes-2026-08-24)
- [The `git -C` ask-rule bypass](#the-git--c-ask-rule-bypass)
- [Mode comparison: acceptEdits vs auto](#mode-comparison-acceptedits-vs-auto)
- [Harness facts (checked 2026-08-24)](#harness-facts-checked-2026-08-24)
- [Decisions taken 2026-08-24](#decisions-taken-2026-08-24)
- [Rejected: a PreToolUse nudge hook](#rejected-a-pretooluse-nudge-hook)
- [Prompt audit 2026-08-25: the first day of acceptEdits](#prompt-audit-2026-08-25-the-first-day-of-acceptedits)
- [`pgrep -f` matches the harness's own wrapper (2026-08-25)](#pgrep--f-matches-the-harnesss-own-wrapper-2026-08-25)
- [Shell backgrounding can be killed before the command runs (2026-08-26)](#shell-backgrounding-can-be-killed-before-the-command-runs-2026-08-26)
- [`rg -r` is `--replace`, not `--recursive` (2026-08-27)](#rg--r-is---replace-not---recursive-2026-08-27)
- [`git -C <own repo>` is the ban on `cd` wearing the recommended flag (2026-08-29)](#git--c-own-repo-is-the-ban-on-cd-wearing-the-recommended-flag-2026-08-29)
- [Open / to re-measure](#open--to-re-measure)
- [Back to auto as the default (2026-11-25)](#back-to-auto-as-the-default-2026-11-25)

## Baseline 2026-08-24

Window: transcripts modified 2026-08-21 → 2026-08-24, three repos (`power-user-linux-setup`,
`repo-tasks`, `scaffoldapy`), 3,956 Bash calls (98 from subagents). Every session in the window ran
in **auto mode** (the machine default at the time). Rates are share of that model's calls.

| model (main sessions) |    n | any chain | 5+ chain | `\| head/tail` | exit-masked | `sed -n` | git commit/push in chain | `cd` (any) |
| --------------------- | ---: | --------: | -------: | -------------: | ----------: | -------: | -----------------------: | ---------: |
| Sonnet 5              | 1828 |       64% |      13% |            29% |         23% |       3% |                       7% |        16% |
| Opus 5                | 1676 |       71% |      24% |            32% |         11% |       8% |                       8% |        10% |
| Fable 5               |  354 |       35% |       3% |            19% |         12% |       2% |                       2% |         2% |
| Sonnet 5 (subagent)   |   75 |       52% |      20% |            29% |          0% |      32% |                       0% |        76% |
| Haiku 4.5 (subagent)  |   23 |       39% |       0% |            26% |          4% |       0% |                       0% |        43% |

Other counts in the window:

- `2>&1 | tail/head/grep` (exit code masked): 662, of which 364 wrapped a quality/test gate
  (`inv quality.*`, `pytest`, `basedpyright`). `~/.agents/AGENTS.md` already had the rule; the habit
  and the rule never connected.
- `rg/grep … | head` on a search meant to be complete: 201.
- Standalone file views via `cat`/`sed -n`/`head` that `Read` would have done: 156.
- Same command re-issued after a `| head/tail`-truncated first run: 51 — the direct waste.
- `echo "=== label ==="`-batched multi-step calls: 375.
- `cd` into the session's own repo (cwd already there): 114. `cd` into another personal repo: 372.
- `git -C <path> commit|push|add`: 81, zero errors, zero prompts (see below).
- Denials: 29 of 3,956 — a handful of classifier blocks (`settings.json` edits via `python3 -c`, a
  `cp` into `~/.config`), the rest human declines. Chaining itself never drew a denial.
- Subagent spawns: 17 (`Plan`, `Explore`, `claude-code-guide`, `fork`, `statusline-setup`). Only
  `fork` inherits context; the others never load `AGENTS.md`, and only 5 of the 17 prompts mentioned
  it. Subagent `sed -n` (32%) and `cd` (76%) rates were the worst anywhere.

Re-measure with `scripts/audit.py --days N`; the script's own tags are a superset of this table
(`heredoc`, `python-c`, `label-echo`, `env-prefix` were added after the first pass).

## Root causes (2026-08-24)

Ranked by how much of the behaviour each explains. The first two are structural; wording changes in
`~/.agents/AGENTS.md` cannot fix them, which is why the prior "strengthen the rule" iterations
hadn't.

1. **Auto mode injects the opposite instruction.** Verbatim, in the system prompt of every auto-mode
   session:

   > While auto mode is active: Do your work through the Bash tool wherever it can accomplish the
   > job: read files with cat, head, or sed -n, search with grep and find, and make file changes
   > with sed, heredocs, or short scripts, rather than using the dedicated Read, Edit, or Write
   > tools. Fall back to a dedicated tool only when Bash genuinely cannot do the job.

   It names the same four anti-patterns `~/.agents/AGENTS.md` names and reverses each. A live
   harness directive in system-prompt position beats standing instruction-file prose. It also drags
   every read and edit into Bash, where chaining then happens. Presumably it exists because the
   auto-mode classifier reads shell commands (it never sees tool results) and wants intent in shell
   form.

2. **No felt friction, so the rule's stated reason evaporated.** `~/.agents/AGENTS.md` justified
   "several simple calls" purely as allowlist prompt friction. In auto mode nothing prompted (29
   denials in 3,956 calls), and `cat`, `sed -n`, `grep`, `rg`, `fd` were all in `allow`. "Friction
   cost, never a prohibition" + no observed cost → chain freely. The costs that actually matter
   (lost output, masked exit codes, ask-rule bypass, lost parallelism) weren't the rule's rationale,
   so the model never weighed them.

3. **Chaining is the model's native efficiency instinct.** One round-trip for N facts, labelled with
   `echo ===`; and a chain _sequences_ dependent steps (`run > log; echo $?; tail log`). The harness
   says independent calls in one response run in parallel, but nobody told the model the
   harness-side downsides of a chain. Rates differ sharply by model under identical rules (Opus 24%
   five-part chains, Fable 3%) — disposition, not wording.

4. **`head`/`tail` is context anxiety.** Models truncate to protect context. The harness already
   truncates large output and persists the full text to a file ("Output too large … saved to …");
   nobody told the model, so it pre-truncates, loses data, and re-runs (51×). Combined with
   `2>&1 | tail` on gates it also masks exit codes; that rule existed but was stated separately from
   the head/tail habit.

5. **`cd` into the own repo** was cargo-culted from the documented cross-repo form
   (`cd <repo> && PATH=… inv`). 114 own-repo `cd`s did nothing. Cross-repo `cd`s are also
   prompt-inducing by harness design (`cd` + `git` in one command always prompts), which is part of
   why `git -C` became popular.

6. **Knowing the rule is not the same as loading it — and neither changes the reflex without a
   substitute.** The session that rewrote the Bash cluster audited itself an hour later: 124 calls,
   65% chained, 36% `head`/`tail`, worse than the Fable baseline it had cited. Instruction files
   load at session start, so the rewrite never reached the session that wrote it (and auto mode's
   reminder was still live there). But with the rule fresh in working memory the habit held anyway,
   because nearly every violation was one shape the rule offered no substitute for:
   `gate > log
   2>&1; echo $?; sed … log | rg … | head` — the permitted capture form with a filter
   bolted on to keep a long log out of context — plus a reflexive `; echo "EXIT=$?"` the Bash tool
   makes redundant. Both got a named substitute in the rule (Grep/Read on the log as a second call)
   and their own audit patterns (`redirect-then-filter`, `echo-exit`, both expected at zero).

## The `git -C` ask-rule bypass

The user's report was "ask rules like `git commit`/`git push` seem ignored inside long chains."
Chains were not the mechanism: Claude Code splits on `&&`, `||`, `;`, `|`, `|&`, `&`, newline and
matches each subcommand independently (docs, and a live test recorded in
`plans/2026-08-22-compound-command-permission-audit.md`). The mechanism is **prefix matching plus a
global option**: `Bash(git push:*)` does not match `git -C /path push`, so the call matched no rule,
fell through to the auto-mode classifier, and the classifier's documented default allows pushes to a
working repo's remotes. 81 such calls in the window, all executed, none prompted. Same hole for
`git -c k=v push`, `git --git-dir=… push`. `~/.agents/AGENTS.md` itself recommended `git -C <path>`
for cross-repo work — the bypass was the documented preferred form.

Under `acceptEdits` the hole closes by itself: an unmatched non-read-only Bash command prompts. The
read-only forms (`git -C x status`) prompt too. `tools.toml`'s `global_option_prefixes` rendered
`Bash(git -C * status:*)`-style allow rules for those from 2026-08-24, but they never matched
anything: Claude Code reads a mid-pattern `*` literally when the rule also ends in `:*`. They were
withdrawn on 2026-09-26. No rule is rendered for Claude now, and cross-repo reads are left to its
Bash sandbox (`contributing/cli-allowlist.md`, "`mode_covered` and `repo_dir_options`").

## Mode comparison: acceptEdits vs auto

Against this machine's allowlist philosophy (classify every installed CLI from real `--help` output;
`ask` on the ~60 genuinely mutating verbs stays a human checkpoint; prompts are review signal for
`inv allowlist.review`):

|                                          | `acceptEdits` + allowlist                            | `auto`                                                                |
| ---------------------------------------- | ---------------------------------------------------- | --------------------------------------------------------------------- |
| Who decides an unmatched Bash call       | you (prompt) — and the prompt feeds the review loop  | a Sonnet classifier, from the transcript; no signal back to the rules |
| Allowlisted read-only / quality commands | no prompt                                            | no prompt                                                             |
| `git commit`/`push` checkpoint           | ask rule, deterministic; unmatched shapes prompt too | ask rule only if the prefix matches; `git -C` slips to the classifier |
| In-scope edits, `mkdir`/`cp`/`rm`/`sed`  | auto-approved by path scope, prompt outside          | classifier                                                            |
| Model behaviour                          | Read/Edit/Grep per `~/.agents/AGENTS.md`             | harness reminder pushes everything into Bash                          |
| Failure mode                             | an occasional prompt                                 | silent allow, or a hard classifier deny with no prompt to override it |
| Determinism                              | same command → same outcome                          | depends on transcript state, compaction, stated "boundaries"          |
| Subagents                                | same rules, prompts surface                          | classifier at spawn, per action, and on return                        |

The two are different theories of trust. The allowlist work is exactly `acceptEdits`' model; auto
mode's premise is "don't classify, judge", and it actively degrades the behaviours (dedicated tools,
simple commands) that make prefix rules work. They can't be reconciled by rules or prose, so the
machine default moved to `acceptEdits` (dogfooding from 2026-08-24). Auto mode remains a per-session
opt-in for exploratory work where classifier judgment is acceptable; nothing in the repo fights it
when it is on. **Superseded 2026-11-25**: the default is back to `auto`, and the `git commit`/`push`
row no longer describes the machine — see
[Back to auto as the default](#back-to-auto-as-the-default-2026-11-25).

## Harness facts (checked 2026-08-24)

Sources: `https://code.claude.com/docs/en/permission-modes.md`,
`https://code.claude.com/docs/en/permissions.md`, fetched 2026-08-24. Re-check before relying on any
of these across a Claude Code upgrade.

- **Rule precedence**: deny > ask > allow, no specificity tiebreak. "A matching ask rule prompts
  even when a more specific allow rule also matches the same call." Ask/deny also apply on top of
  the built-in read-only set ("to require a prompt for one of these commands, add an ask or deny
  rule") — hence `mode_covered`: an ask rule for `mkdir` would beat `acceptEdits`' in-scope grant.
- **Compound commands**: split on `&&`, `||`, `;`, `|`, `|&`, `&`, newline; every subcommand must
  match a rule on its own. Newline is a separator, so `\` continuations change nothing.
- **Wildcards**: `*` anywhere in a Bash rule, and a single `*` spans any number of arguments
  (`Bash(git * main)` matches `git push origin main`). `Bash(ls *)` enforces a word boundary;
  `Bash(ls*)` doesn't. `:*` is only recognized at the end.
- **Wrappers stripped before matching**: `timeout`, `time`, `nice`, `nohup`, `stdbuf`, `command`,
  `builtin`, `noglob`, bare `xargs`; a leading assignment of _known-safe_ env vars only. A deny/ask
  rule matches past any leading assignment; an allow rule doesn't. Not stripped: `direnv exec`,
  `npx`, `docker exec`, `watch`, `setsid`, `find -exec/-delete`.
- **Built-in read-only set** (every mode, not configurable):
  `ls cat echo pwd head tail grep find
  wc which diff stat du cd` and read-only `git`. A `cd`
  inside the working directory or an additional directory is read-only, but **`cd` + `git` in one
  command always prompts** (hooks in the target repo), and `cd` + an output redirect prompts unless
  the target is `/dev/null`.
- **Redirects** are checked as file writes against Edit rules, protected paths, and working
  directories; a `~`-prefixed or glob target needs approval.
- **`acceptEdits`**: auto-approves Edit/Write in scope plus `mkdir touch rm rmdir mv cp sed` on
  in-scope paths (also behind safe env prefixes and `timeout`/`nice`/`nohup`); everything else
  outside the read-only set prompts. `additionalDirectories` in a settings file grants file access
  only — no `CLAUDE.md`, skills, or hooks load from them (unlike `--add-dir`).
- **`auto`**: allow/ask/deny resolve first (an ask rule that names a command still forces a prompt);
  everything unmatched goes to the classifier (Sonnet 5 by default; Opus for Fable sessions). The
  classifier sees user messages, `CLAUDE.md`, and tool _calls_ — never tool results. Denials in most
  sessions are the fixed text `Blocked by classifier`; 3 consecutive or 20 total blocks pause auto
  mode. On entering auto mode, broad allow rules that grant arbitrary execution (`Bash`, `Bash(*)`,
  `Agent`, `Monitor`) are dropped for the session. Pushes to the working repo's remotes and PR
  creation run without a prompt by default. Subagents: task description evaluated at spawn, each
  action classified, full history reviewed on return; a subagent's own `permissionMode` is ignored.
- **Auto mode's Bash-preference reminder** is not documented on either page, and no setting to
  suppress it was found. Treat it as a property of the mode.
- **Probed live 2026-08-25** (user watching, four single-call probes, run twice): under
  `acceptEdits`, an allow rule does **not** exempt a read outside the working directory,
  `additionalDirectories`, or a `Read(...)` rule — `rg -c x ~/.claude/settings.json` prompted with
  `Bash(rg:*)` in `allow`. The same check honours `Read(...)` rules for Bash read-only commands:
  `ls ~/projects/…/repo-tasks/plans` did not prompt once `Read(//home/…/projects/**)` was in place.
  `rg … | sort | uniq -c` did not prompt (so `sort`/`uniq` count as read-only filters even though
  the documented list doesn't name them), and an unquoted glob (`rg … tasks/*.py`) did not prompt
  for `rg`. Consequence: the harness's own overflow files
  (`~/.claude/projects/<slug>/<session>/
  tool-results/*.txt`, "Output too large … saved to") are
  outside every grant, so reading one back with `rg`/`cat` prompts — `Read` on them does too.
  `scripts/prompts.py` models the path check since the same day (`read-outscope`).
- **Plan mode with auto available**: shell commands during planning go to the classifier too
  (`useAutoModeDuringPlan`, default on).

## Decisions taken 2026-08-24

- Machine default permission mode → `acceptEdits`, declared as `claude_default_mode` on
  `[packages.claude-code]` in `setup.toml`, synced by `inv ai.install-skills`. (Superseded
  2026-11-25 by `auto`; see the last section.)
- `/tmp/claude-1000` and `~/.claude/jobs` → `permissions.additionalDirectories`
  (`claude_additional_directories`, same package), so harness scratch writes don't prompt.
- `cp mv rm rmdir mkdir touch` keep their `write` classification but stop rendering as `ask`
  (`mode_covered = true` in `cli-allowlist/tools.toml`); the hand-maintained `Bash(sed -i*)` /
  `Bash(sed --in-place*)` ask rules were removed for the same reason.
- `git` gets `global_option_prefixes = ["-C *", "-c *"]` → allow rules for read-only verbs behind a
  global option; the mutating forms rely on "unmatched prompts" in `acceptEdits`.
- `~/.agents/AGENTS.md`'s Bash cluster rewritten around the real costs (one call = one whole output
  and one exit code; per-subcommand prefix matching; parallelism already free), with the closed list
  of permitted chain shapes and the head/tail and own-repo-`cd` tells. Evidence in
  `contributing/global-agents-md.md`.
- No nudge hook (below). No rules written against auto mode's reminder — the mode is the lever.

## Rejected: a PreToolUse nudge hook

A now-retired plan (`plans/2026-08-22-sed-read-nudge-hook.md` in `power-user-linux-setup`, abandoned
2026-08-24) proposed a non-blocking `PreToolUse`/`Bash` hook that injects "use Read instead" when it
sees `sed -n`. Dropped 2026-08-24: under auto mode it would fire on ~30% of calls against a standing
system-prompt instruction and lose on ordering; under `acceptEdits` the cause it targeted is gone;
and it contradicts the standing rule that agents get the same treatment as developers — taught what
to run, not corrected behind their back. The `Plan`/`Explore` blind spot it also cited is handled by
pasting the Bash-discipline paragraph into those subagents' prompts instead.

## Prompt audit 2026-08-25: the first day of acceptEdits

The user's report after one day on `acceptEdits` across the three repos: "a whole lot of manual
confirmations we should've taken care of with all that AGENTS.md work." Transcripts can't show an
approved prompt, so `scripts/prompts.py` was written to replay the harness's matching over every
call since the switch (2026-08-24 22:13 local) against the live `settings.json`. 373 main-session
calls, six sessions, all Fable:

- **40% of calls would have prompted.** Per session 8–75%; the two worst were sessions working
  across repos.
- **67% of those prompts were the git commit flow**: `git add` 35, `git commit` 26,
  `git -C ../other add|commit|fetch` 18, `git push` 10, `git rm`/`restore --staged`/`reset -q` 10.
  The rest: `inv deploy.all` 9 (its own `--yes` confirm plus a Bash prompt), the documented
  cross-repo `cd X && PATH=… inv …` form 12, read-only `inv --list`/`deploy.status`/`configs.diff`
  8, a handful of `python3 script.py`, `gh api`, `curl`, `bash script.sh`.
- Cause: two correct things interacting. `~/.agents/AGENTS.md` (rewritten 2026-08-24) mandates many
  small single-concern commits, staged right before each and `git fetch`ed before every push; the
  allowlist's honest `write` verdict for `add` rendered as `ask`, and
  `fetch`/`rm`/`restore`/`switch`/ `mv` weren't registered in `tools.toml` at all. Two to four
  prompts per commit, times the commit count the instructions drove up. Not a wording problem — no
  sentence in `~/.agents/AGENTS.md` could have moved it.
- Behaviour side (`--compare` against the auto-mode baseline): 11/30 expectations met. Opus/Sonnet
  unchanged, but every one of their sessions in the window predates the rewrite — nothing to
  conclude yet. Fable: chaining −6pp, head/tail −9pp, `echo EXIT=$?` +10pp (a habit that costs
  nothing under `acceptEdits` except a line). Chaining now has a direct price: one unmatched piece
  prompts the whole call.

Decisions (user, 2026-08-25): `commit` and `stash` stay `ask` — commit is the checkpoint, stash
hides work; everything that only touches the index and cannot lose code goes `allow`; every flag
shape that can lose code gets its own `ask`. Landed in `power-user-linux-setup`:

- `tools.toml` `[git]`: `allow_overrides = ["add", "rm", "reset", "restore --staged", "fetch"]`,
  `ask_overrides` for `reset --hard/--merge/--keep`, `restore --staged --worktree/-W`,
  `rm -f/--force/-rf/-fr` — each as `verb --flag` and `verb * --flag`, since the mid-pattern `*`
  spans any number of arguments and closes the flag-order hole. New render knob in
  `tasks/allowlist.py` (`contributing/cli-allowlist.md` "allow_overrides / ask_overrides");
  `fetch rm restore switch mv` registered; `inv allowlist.review --tool=<x>` added so one tool can
  be approved from a non-TTY without marking `sed`/`inv` reviewed.
- `setup.toml` `[packages.repo-tasks]` `claude_permissions_allow`: `inv --list`, `inv -l`,
  `inv deploy.status`, `inv allowlist.status`, `inv configs.diff`.
- Re-run against the new rules (507 calls by then): 40% → 30%, and 58 of the remaining 152 are
  `commit`/`push` — the two the user kept. What's left is disposition and one-offs: the cross-repo
  form (`cd` + env prefix, 13), `inv deploy.all`/`configs.*`/`allowlist.*` (mutating, correct to
  prompt), `python3 <script>`, `bash <script>`, `shfmt`/`basedpyright`/`bump-my-version --version`
  (tools not registered in `tools.toml` — candidates for `inv allowlist.extract` if they keep
  appearing outside `inv quality.*`).

Harness fact learned the hard way: `inv allowlist.review` from an agent's Bash tool can't answer its
confirm (`util.confirm` returns the default off a non-TTY), and `--apply-all` marks every pending
tool — which would have re-reviewed `sed` and `inv`, the exact near-miss
`contributing/cli-allowlist.md` records. Hence `--tool`.

## `pgrep -f` matches the harness's own wrapper (2026-08-25)

Noticed live, not by audit: `pgrep -af 'google-chrome.*--app-id'` returned exactly one "hit" — the
Bash tool's own invocation. Claude Code runs each call as
`zsh -c "source <snapshot> … && eval '<command>'"`, so the literal pattern text sits on a live
process's command line for as long as the call runs, and `-f` matches against full command lines.
The result reads as a genuine running process and drags the whole `DIRENV_DIFF`/`PATH` env blob into
context with it. `ps -C chrome -o args=` answered correctly (nothing running).

Added as the `pgrep-f` pattern. First measurement, `--days 7`: **24 calls out of 6652** (0.36%), all
true positives, no over-matching — one from the live session above, the rest from the 2026-08-24
ozone A/B (`pgrep -f 'user-data-dir=./ozone-test'`, `pkill -f` on the same string).

Two things make the rate understate the risk:

- `$(pgrep -f … | head -1)` usually escapes by luck, not design. `pgrep` prints ascending PIDs and
  the wrapper is the newest process, so it lands last and `head -1` takes the real one. Change it to
  `tail -1`, or have the real process start after the call, and the variable silently holds the
  wrapper's PID.
- `pkill -f <pattern>` can target the wrapper itself, i.e. the Bash call issuing it. The ozone A/B
  ran exactly this shape; it worked, but the failure mode is the call dying mid-command rather than
  anything reporting an error.

Fix is per-call, not a rule: match the executable (`pgrep -x chrome`, `ps -C chrome -o args=`)
rather than the command line. Routed here rather than into `~/.agents/AGENTS.md` (2026-08-25, user's
call) — the trigger is sharp and the miss is recoverable in one call, and that file is already at 33
rules / 390 lines against its own ≤15 / ≤200 reference points.

## Shell backgrounding can be killed before the command runs (2026-08-26)

Noticed live, not by audit, during the same Chrome ozone work. Three shapes were tried to launch a
throwaway Chrome instance and inspect it in a later call:

- `nohup $SP/oz-test.sh >/dev/null 2>&1 & disown` — tool reported exit 144; the script's **first**
  statement, an `env | grep > env-seen.txt`, never produced the file.
- `setsid $SP/oz-test.sh >/dev/null 2>&1 < /dev/null &` — same, no file.
- `OZONE_PLATFORM=x11 <chrome> --user-data-dir=… &` followed by `sleep 8` in the same call — this
  one **did** run.

So it is intermittent, and that is what makes it dangerous rather than merely unreliable. The
session read `/proc/<pid>/environ` and a process tree afterwards and drew a conclusion — that Chrome
ignores `OZONE_PLATFORM` — from a script that had never executed. The conclusion happened to be
right (confirmed independently by `strings` on the binary), but it was not evidence at the time. The
tell was cheap and nearly missed: the marker file the script writes before doing anything else was
absent.

Mechanism not diagnosed; 144 is `128+16`, and no signal was captured. Recorded as an observation,
not an explanation — someone re-deriving this should not assume the exit code means what it looks
like it means.

Added as the `shell-background` pattern (`nohup`, `setsid`, `disown`, or a trailing bare `&`). First
measurement, `--days 4`: **7 calls**, all from the session above. The rate is not the argument here
— the cost per occurrence is, since the failure produces _false evidence_ rather than an error, and
a background write or delete that silently did not happen is indistinguishable from one that did.

Fix: the Bash tool's own `run_in_background`, which survives across turns and re-invokes on exit.
When something must be backgrounded anyway, have it leave a marker the next call checks. Unlike
`pgrep -f` above, this one **was** also routed to `~/.agents/AGENTS.md` (2026-08-26, user's call:
"we don't like things that can fool us when writing or deleting files") — it extends the existing
"Reading a command's result" rule rather than adding a 34th, since it is the same
surface-signal-isn't-the-real-signal shape that rule already covers.

## `rg -r` is `--replace`, not `--recursive` (2026-08-27)

Added the `rg-replace` pattern row. ripgrep is recursive by default and its `-r` takes a replacement
string, so `rg -rn pat path` prints every match **with the matched text rewritten**. The output
looks like an ordinary search result and is not what the file says — which is the whole cost: it
fails silently and plausibly, unlike a flag error that errors.

`~/.agents/AGENTS.md` has warned about exactly this since before the measurement ("don't carry
`grep -r`'s flag across with the habit"), so this row measures adherence to an existing rule rather
than proposing a new one. That turns out to be the interesting part.

**First run, 3 days, 3875 Bash calls: 7 flagged.** Read individually rather than counted, per the
row's own "why":

- **3 genuine slips** — `rg -rn <pat> <dir>` meaning recursion, across three different projects and
  two different sessions. So it is not one session's tic.
- **2 deliberate and correct** — `rg -o '<pat with capture>' -r '$1' file`, the idiomatic
  capture-group extraction. Not defects, and the row must not be read as if they were.
- **2 false positives** — the literal text `-r` sitting inside a _quoted argument_ (a session
  grepping for this very trap, and a script body containing the regex). Unavoidable without
  quote-aware parsing, and shared with several other rows in the table.

[PITFALL: The row also has a known **false negative**. The pre-flag span excludes `|` so the scan
does not run past a pipe into an unrelated command, which means a quoted alternation stops it dead:
`rg -n -i 'rxnorm|ingredient' <path> -r ''` is a real slip that this row does not catch. Widening
the span to admit `|` would catch it and would newly false-positive on the common `rg … | xargs -r`,
so the exclusion stays. The measured 7 is therefore a floor, not a count.]

What this says about the rule rather than the tool: an always-loaded `~/.agents/AGENTS.md` rule
naming this exact flag did not prevent three slips in three days, two of them in a session whose
author had read the rule that morning. Worth carrying into the next mode comparison — it is one data
point against "write the rule and the behaviour follows", and for detection over instruction where
the failure is silent.

## `git -C <own repo>` is the ban on `cd` wearing the recommended flag (2026-08-29)

Noticed by the user correcting a session mid-task — "you don't need cd, you're in this repo" — after
it had been addressing its own repo as `git -C /home/.../power-user-linux-setup ...` for most of a
session. Added as a `git-C-own-repo` PATTERNS tag (same path normalisation `_cd_tag` already uses;
cross-repo `git -C` is the recommended shape and is deliberately not tagged) and measured
immediately.

Two days, 2,077 calls, all `claude-opus-5`:

| tag              | share | count |
| ---------------- | ----- | ----- |
| `cd-own-repo`    | 1%    | 14    |
| `git-C-own-repo` | 4%    | 89    |

Per session it ranges from 0% to **18%** — the worst was not the session that got corrected (5%).

**The interesting part is the ratio.** `~/.agents/AGENTS.md` bans `cd` into the session's own repo
and agents comply: 14 occurrences in two days. The same instruction then recommends `git -C <path>`
as the directory-scoping option for a _cross-repo_ step, and agents reach for it against their own
repo six times as often as they ever ran the banned `cd`. The rule taught half the lesson: it named
the shape to avoid and, in the next breath, handed over a flag that reproduces it without tripping
the prohibition.

That makes this a rule-wording finding rather than an allowlist or mode one — the fix belongs in the
rule's own source, as a clause on the existing Bash rule rather than a new one. The cost is small
per call (a redundant absolute path) but it is exactly the confusion the user reported: nothing in
`git -C /long/path/... status` says whether that path is where the session already is.

Expectation registered as `zero`, so the next `--compare` run judges it.

## Open / to re-measure

Both checks are procedures in `SKILL.md`, not chores for a human:

- **Compare** (a week of `acceptEdits` sessions):
  `audit.py --days 7 --compare
  references/baselines/2026-08-24-auto-mode.json`. The script's
  `EXPECTATIONS` encode what should move: `sed-n`/`cat-view`/`heredoc` down (no reminder), chaining
  down somewhat (rationale rewritten) but not to zero (disposition), `cd-own-repo` and
  `git-C-mutating` at zero. If chaining doesn't move, the next lever is model choice for long
  implementation sessions, not more wording. The stored baseline is the auto-mode window (2026-08-21
  → 24, saved from a `--days 4` run on 2026-08-24; that day's Fable calls are included, so its Fable
  row is a little noisier than the table above).
- **Probe** (`audit.py --probe`): six live commands with expected prompt/no-prompt outcomes — an
  in-scope `mkdir` (proves the fs `ask` rules are gone and the mode grant holds),
  `git -C <other>
  status` (expected to prompt since 2026-09-26, when the never-matching
  `global_option_prefixes` rules were withdrawn; unprompted only under the Bash sandbox), a bare
  `git init` and a `git -C … push` to a throwaway bare repo (must prompt), and cleanup. Answers,
  once a human has watched a run: whether an explicit `ask` rule beats the in-scope grant
  (documented for the read-only set, extrapolated for the fs set), and whether `git -C x status` was
  already built-in read-only (in which case the allow rule is redundant, harmless). Record the
  observed outcomes here with the date.
- Prompt rate under `acceptEdits`: approved prompts leave no trace in transcripts, so the denial
  list understates friction — `scripts/prompts.py` (the **Prompts** procedure) estimates it by
  replaying the rules instead. Two of its approximations are worth a probe: whether a redirect to a
  `"$CLAUDE_JOB_DIR/tmp/x.log"` target (variable, not literal) prompts — the script assumes it does,
  and it is the exact form `~/.agents/AGENTS.md` recommends for capturing a gate's exit code — and
  whether `git -C <other> fetch` now matches `Bash(git -C * fetch:*)` without a prompt.

## Authoring a rule does not make an agent follow it (2026-08-30, again 2026-09-01)

The finding that produced `audit.py --session`, and the reason that mode exists at all rather than a
harvest asking the session how it went.

**2026-08-30.** A `power-user-linux-setup` session spent the day authoring and committing the
`[DECISION:]` about `head`/`tail` piping discarding exit codes, naming
`inv quality.precommit | tail
-N` as the canonical instance. It then produced that shape more than
any other pattern in its own run. It also used `rg -r` — whose danger `~/.agents/AGENTS.md` states
verbatim — and `git stash` on a machine where a plan it had absorbed that same session says stash is
unsafe.

| metric                             | that session | the one it had just measured | baseline 2026-08-21→24 |
| ---------------------------------- | ------------ | ---------------------------- | ---------------------- |
| Bash calls                         | 254          | 232                          | 3,956                  |
| piped through `head`/`tail`        | **86 (33%)** | 67 (28%)                     | 29–32%                 |
| …of which carried a real exit code | 51           | 21                           | not measured           |
| chained (`&&` / `;`)               | 103 (40%)    | not measured                 | 64–71%                 |
| `cd` into the session's own repo   | 0            | not measured                 | 114                    |

**2026-09-01, and this one is the cleaner experiment**: the session that _implemented_ `--session`
measured itself with it, on Opus 5, against the pre-rewrite baseline.

```
n=249  chain=67%(+1pp,MISS)  head/tail=47%(+17pp,MISS)  heredoc=23%(+7pp,MISS)
git-mutating-in-chain=12%(+4pp,MISS)  redirect-then-filter=0%(OK)  cd-own-repo=2%(OK)
git-C-own-repo=0%(OK)  sed-n=5%(OK)  cat-view=1%(OK)   — 7/11 expectations met
```

It had quoted the `head`/`tail` rule in its own commit messages that hour and scored **17pp worse
than the window the rewrite was meant to improve on**.

**2026-09-01, second session, and it is the first sample pointing the other way.** An `agent-skills`
session was handed the previous run's numbers in its opening brief — "49% head/tail and 69% chaining
against a baseline of 30% and 67%… one command per call" — and measured itself at the end.

```
n=348  chain=44%(-22pp,OK)  head/tail=24%(-7pp,OK)  redirect-then-filter=0%(OK)  cd-own-repo=0%(OK)
git-C-own-repo=0%(OK)  cat-view=1%(OK)  sed-n=10%(+2pp,MISS)  heredoc=30%(+14pp,MISS)
git-mutating-in-chain=10%(+2pp,MISS)   — 8/11 expectations met
```

Both headline rates fell below the pre-rewrite baseline, and `head`/`tail` roughly halved against
the session it was told about. The difference from the two runs above is not the wording, which had
not changed: it is that the numbers arrived **as an instruction at the top of the session**, naming
the two rates and the shape to use instead. That is a sample of one and confounded by model and task
mix, but it is the first datum for "telling a session its predecessor's rate" as a lever, and it is
cheap to repeat — the brief is one sentence.

The three MISSes are real and unglamorous: 67 file edits driven through `python3 - <<PY` instead of
`Edit`, `sed -n` for viewing where `Read` was meant, and `git add … && git commit` chained.

What the runs together say:

- **Self-report is not a substitute.** Both sessions believed the run had gone cleanly, and both
  were right about everything except this. The number has to come from the transcript.
- **Proximity to the rule is not adherence, and may be unrelated to it.** Two for two in the
  direction of "the author scored worse", which is a small sample but the wrong direction for any
  theory in which rereading is the lever. Whatever fix a wording change buys, it should not be
  estimated from how well the person writing it complies.
- **`cd-own-repo` and `git-C-own-repo` stayed at or near zero in both.** Those are the rules that
  moved and stayed moved, and they are the ones with an unambiguous mechanical shape — which is the
  discriminator worth testing next: rules about _never typing a token_ hold, rules about _how to
  compose a call_ do not.

[PITFALL: `heredoc` over-counts for a commit-heavy session — `git commit -F -` with a heredoc body
is the recommended way to write a multi-line message in this family, and it tags every commit. The
2026-09-01 run made 20+ commits, so read its 23% against that rather than as reaching for heredocs
over `Write`.

**Quantified on the second 2026-09-01 session, by classifying all 103 of its heredoc calls:** 32 fed
`git commit -F -`, 67 were `python3 - <<PY` editing files, 4 other. So a third of the metric's hits
were the form `~/.agents/AGENTS.md` _requires_ (a message containing a backtick must not go through
an inline `-m`), and the reported 30% overstates the real figure by about that much. The 67 are the
genuine finding the rate should have shown — bulk multi-site edits driven through a script rather
than `Edit`.

`HEREDOC_RE` matches any `<<'WORD'` and cannot see what the heredoc feeds, so the fix is a
classifier rather than a threshold: exempt `git <verb> … -F -`/`-F <file>`, or split the metric into
`heredoc-write` and `heredoc-stdin`. Until then a `heredoc` MISS is an upper bound — classify the
calls before believing it. Same shape as the `rg -r` and `pgrep -f` entries above: a detector whose
pattern is narrower than the rule it stands for, failing as a confident number rather than an
error.]

## `rg`-over-`grep` holds; `fd`-over-`find` does not (2026-09-02)

The `~/.agents/AGENTS.md` tool-preference clause — `rg` over `grep -r`, `fd` over `find` — was
unmeasurable until now, and the reason is worth keeping: the `grep/find` row fires on all four
tools, so a compliant `rg` and a non-compliant `grep -r` were indistinguishable in its rate. **An
audit pattern that aggregates a compliant and a non-compliant form under one tag reports a number
that answers neither question**, and it looked like coverage.

Two rows now split it, plus `find-exempt` so the judgement baked into `find-not-fd`'s regex stays
visible rather than hidden inside it. Re-measured over **29,390 calls, 30 days to 2026-09-05**, on
the anchored patterns — see "The counters matched their own prose" below for what changed and why
these figures replace the ones first published here:

| shape                                            | calls |  share of its pair |
| ------------------------------------------------ | ----: | -----------------: |
| `rg`                                             |  5133 |                  — |
| `grep -r` / `-R` / `--recursive`                 |   396 |             **7%** |
| `fd`                                             |   299 |                  — |
| `find`, plain lookup                             |   297 |            **50%** |
| `find` with `-exec`/`-delete`/`-printf`/`-mtime` |    19 | exempt, not a miss |

**The impression that "agents ignore the clause" is half right, and the halves point opposite
ways.** `rg` adherence is good at 93% and is not where effort belongs — `grep-r-not-rg` is
deliberately left out of `EXPECTATIONS` for that reason, since the useful direction is "not up" and
the table can only say "down" or "zero". `fd` adherence is poor, so `find-not-fd` carries a `down`
expectation; at 50% it is a little better than the 2026-09-02 reading of 53% and still worse than
the 2026-08-29 hand measurement's 43%.

Consistent with the hand measurement on a corpus half this size (8% and 43%), which is the useful
part: two independent methods agree on the direction and on which half matters, and have gone on
agreeing across a pattern rewrite that moved every count.

**Two regex bugs were found by testing the patterns before trusting their counts**, and both were in
the direction that flatters the number. Their before/after figures are on the pre-2026-09-05 scale
and are kept as written, because they record what one change did rather than what the rows now
count:

- `.*` in the exempt lookahead stops at a newline, so a `find … \` continued onto the next line with
  `-delete` was tagged as a miss. `[\s\S]*` fixes it; on this corpus it moved almost nothing, which
  is worth stating rather than hiding — the bug was real and rare.
- The separator anchor `(?:^|&&|;|\|)` omitted `\n`, while `split_chain` has always treated a
  newline as a separator. A command on the second line of a call was invisible to every anchored
  row. Widening it moved `find-not-fd` 242 -> 292 (+21%), `grep-r-not-rg` 352 -> 394, and the
  long-standing `grep/find` row 6325 -> 6583 — so that row had been undercounting by ~4% since it
  was written.

The rule text and the permission allowlist live in `power-user-linux-setup`; this repo supplies the
measurement and that one decides what to do about it.

## `compare` invented verdicts for tags the baseline predates (2026-09-02)

`compare` read the baseline side as `old.get(tag, 0.0)`, so a tag **absent** from a baseline was
indistinguishable from one measured at zero. For a `"down"` expectation the test then became
`0.0 < 0.0` — false — and a pattern at a **clean 0% reported MISS**, dragging the score down with
it. Absent tags whose current rate was also 0% collected the mirror-image error: an unearned `OK`.

Found by running the tool on the session that had added `find-not-fd` hours earlier, against the
2026-08-24 baseline that predates it. That run first printed **9/12**; the honest figure is
**9/11**, with four tags (`find-not-fd`, `redirect-then-filter`, `echo-exit`, `git-C-own-repo`)
absent from the baseline entirely.

The fix distinguishes the two cases, and the second half of it is the part worth remembering:

- a **`"down"`** expectation with no baseline value cannot be judged — printed `(new)` and left out
  of the verdicts, the same way an under-50-call model is shown but not called;
- a **`"zero"`** expectation is **absolute** — `after <= 0.02` needs no `before` — so it is still
  judged. Skipping those too was the first attempt, and it silently dropped a real 23%
  `git-C-own-repo` miss out of the score, which is the same class of error in the opposite
  direction.

**Consequence for older records: any score quoted from a run whose baseline predates one of its
patterns is wrong in an unknown direction.** Both `session-bash-audit`'s own history and the
adherence samples filed for `power-user-linux-setup` contain such runs. Re-derive rather than
compare, when an old score matters.

## A `|` inside quotes counted as a pipe to `head`/`tail` (2026-09-05)

`\|\s*(head|tail)\b` matched inside a quoted string, so `rg -n "^#|head|tail|pipe" <file>` — a
search whose _pattern_ names the words — tagged as `head/tail`. Found by a session auditing itself
at the end of a run about this very rule: 4% `head/tail` over 73 calls, three hits, every one an
`rg` alternation naming the tags it was being counted as. The real rate was 0%.

The fix is structural rather than a tighter regex: every pipe-shaped predicate (`head/tail`,
`exit-masked`, `redirect-then-filter`, `search|head`) now matches with quoted strings blanked
(`strip_quoted`, after the heredoc strip), because a shell pipe is never inside quotes. The other
predicates kept the raw text — `label-echo` looks _for_ a quoted string — until the tool-name rows
joined them later the same day, for the reason the next section gives. `tests/unit/test_audit.py`
carries the cases, and is the first test file this script has had; the rule in `SKILL.md` about
testing a regex against hand-written cases had been followed by hand and never kept.

Small in the corpus — a session searching for the words `head` or `tail` is rare outside this repo —
but this is the repo that measures the rule, so the sessions most likely to trip it are the ones
whose numbers get quoted. Prior runs' figures are upper bounds by at most a few calls.

## The counters matched their own prose, and every published figure moved (2026-09-05)

The section above fixed the pipe rows and left the rows keyed on a **bare tool name** raw, which is
where the same defect does the most damage. `\brg\b` and `find\b` match inside a commit message, a
plan filename and a quoted `rg` alternation, so **the corpus that documents an anti-pattern inflated
its own count of it** — the number rose exactly when someone was working on the problem, writing
about it, or grepping the report for the row names, which is exactly when the number was being read.
One-directional, and aimed at the reader least able to discount it.

Two instances were measured over the seven days to 2026-09-05 before the fix: `rg-replace` tagged 39
calls of which 3 were not `rg` invocations, and `find-not-fd` tagged 41 of which 4 were not `find`
invocations — one commit message and **three of the form
`audit.py --days 30 --samples 0 | rg 'find-not-fd|grep-r-not-rg|find-exempt'`**, where the `|`
inside the quoted alternation read as a command-segment boundary and `find-exempt` after it read as
a `find`. A session reading the audit's own output was counted as violating the rule the row
measures.

**So every tool-name row now matches with quotes blanked, and `rg-replace` is anchored at a segment
boundary like its neighbours already were.** That also settles what to do about the blessed
`cd <path> && rg …` form: `&&` is one of the boundaries, so it matches with no special case and
nothing has to re-implement `split_chain`. `-printf` joined both `find` rows' flag lists in the same
pass — it is precisely the find-only capability `find-exempt` exists to recognise, and
`find tests -name '*.py' -printf '%f\n'` had been tagged a violation and never as exempt, which
moves the ratio between the two rows twice.

Old and new patterns run over one identical corpus, 29,389 calls in the 30 days to 2026-09-05:

| row             | before | after | dropped                                      | gained |
| --------------- | -----: | ----: | -------------------------------------------- | -----: |
| `rg-replace`    |     84 |    81 | 10, every one prose                          |      7 |
| `find-not-fd`   |    310 |   297 | 8 prose, 2 now `find-exempt`, 3 in a wrapper |      0 |
| `find-exempt`   |     16 |    19 | —                                            |      3 |
| `grep-r-not-rg` |    397 |   396 | 1, in a wrapper                              |      0 |
| `grep/find`     |   8203 |  8179 | 9 prose, 15 in a wrapper                     |      0 |

**`rg-replace`'s seven gains are the part worth reading.** The old pattern scanned forward from `rg`
with `[^|;&\n]*?`, so a `|` inside the search pattern stopped it before it reached the flag: every
`rg -n "a|b" -r '' path` — a real, deliberate `--replace` — was invisible. Blanking the quotes
removes the blocker. So the row's count barely moved while its contents changed by a fifth: 10 false
out, 7 true in. A count that holds steady across a fix is not evidence the fix was unnecessary.

[PITFALL: **blanking quotes also hides a real invocation inside `bash -c '…'`**, and 19 of the 24
dropped calls above are that shape — mostly `docker run … bash -c '… find /root/.local/bin …'`.
Accepted rather than worked around: those calls already carry the `bash-c` tag, which has its own
cost, and `~/.agents/AGENTS.md` exempts `find` "running somewhere `fd` is not installed — inside a
container, say", so counting them as misses was itself wrong. Recovering them would mean the pattern
layer re-implementing `split_chain`, which it deliberately does not use.]

The tool-preference table above was re-measured on the new patterns rather than left on two scales,
which is why its `grep -r` share reads 7% against the 10% first published and `find` 50% against
53%. The `\n`-separator entry's 242 -> 292 figures are deliberately **not** restated: they record
what one earlier change did, not what the rows count today.

## `--save-baseline` destroyed the baseline it was meant to be compared against (2026-09-05)

The default filename was a **UTC** date. This machine runs at `+03:00`, so a run at 02:13 local on
2026-09-05 wrote `2026-09-04.json` — the name the previous afternoon's baseline already had. It was
overwritten with no prompt, no backup and no mention that anything was there, the only output being
`baseline written to …` on the last line of a several-hundred-line report, which reads as success.
The file destroyed was the anchor an `[UNVERIFIED:]` in another repo explicitly named, for measuring
whether a wording change had moved the `head`/`tail` rate. It survived only by luck: that question
had already been answered in prose before the file was lost.

Two decisions came out of it, and the second is the one that reads as odd without the first:

- **Refuse, rather than auto-suffix.** It matches how this corpus treats every other one-way write,
  and a refusal is readable in a way an accumulating `-2` is not: **the whole point of the default
  path is that nobody names it, so nobody would notice a second file appearing under a name they
  never chose either.** `--force` is the deliberate destroy, and the refusal names the existing
  file's `saved`, `days`, `note` and `instrument` so the caller sees what they were about to lose.
- **The UTC filename stays; the local timestamp goes in `saved`.** Local-dating the file was the
  obvious fix and is the wrong one — an artefact already on disk keeps its scheme, and once the
  collision is a refusal rather than a loss, the naming was never the half that cost anything.

The reason this is worth a section rather than a changelog line: **the thing overwritten is by
construction irreplaceable.** A baseline measures a corpus that has since moved on, so unlike almost
every other file a tool writes, it cannot be regenerated by running the tool again. Reconstruction
was attempted here and is labelled a reconstruction in its own `note`, because `--days` counts back
from _now_ rather than from `--until`, so the window approximates the original rather than
reproducing it.

The same write now records `instrument` — the script's own short SHA, with `-dirty` when its
checkout has uncommitted changes to it, and `None` when it did not run from a checkout, which is the
honest answer rather than a SHA borrowed from whatever repo the installed copy happens to sit under.
That is three read-only `git` calls in a script whose disclosure had said it ran nothing, so the
disclosure says so and scopes them to the write path.

**`--note` was left optional**, deliberately and against the instinct to require it: `saved` now
carries a local timestamp with its offset and `instrument` names the version that wrote the file, so
a note-less baseline is identifiable even if it is not self-explaining — and requiring one would
make the ordinary case, a quick baseline before a change, prompt for prose nobody has yet.

## Why there is a Windows CI leg for a platform nobody here runs (2026-09-05)

Reversing a decision taken the day before. The argument against had been that a runner could measure
only three things and would settle neither of the two questions that need a real Claude Code session
on Windows, so "declared, not measured" was the honest position. The reversal: without any run on
Windows every claim in the corpus stays declared, and three measured things is three more than zero.

**The prediction was wrong in an instructive way, and that is the argument for the leg in one
sentence.** The expected first failure was a path-string assertion. The actual one was TOML escaping
— a fake config wrote a Windows path inside a TOML basic string, where a backslash opens an escape,
so `C:\Users` is an invalid `\U` — and it took a hundred plan-store tests down through one helper
line. 136 red on the first run from four causes, none of them predictable by reading the tests on
the other platform: that escaping, files read through the platform code page turning an em dash into
mojibake and pushing a description four characters over its cap, fixtures keying commands on POSIX
separators while `Path` renders backslashes, and two suites reading the real platform constant where
they meant the POSIX arm. Plus a workflow setting `autocrlf` _after_ the checkout, which is the only
order in which it does nothing.

Two findings were in the scripts rather than the tests, which is the part a reviewer would have been
least likely to reach: three reads relied on the platform encoding, so a transcript containing an em
dash would have raised on Windows; and `doctor` joined a store path and a root name with a literal
slash. A third bug the leg exposed was not Windows-specific at all — the project-slug function
replaced only `/` and `.` where the harness slugs `[^a-zA-Z0-9]`, so a repo path containing `_`
never matched and the own-repo rows had been reporting zero **on Linux too**.

**So the failures a platform produces are not the ones a reviewer on the other platform imagines**,
and that is what a leg buys even when it cannot answer the interesting questions. The two it still
cannot answer are recorded as open rather than resolved: whether Claude Code's Bash tool on Windows
produces POSIX-shell transcripts or PowerShell ones, and whether `%APPDATA%`/`%LOCALAPPDATA%` are
set in the shell the harness spawns. Both need one real Windows session; neither can move from here,
and saying so is the honest state.

## A heredoc hid every command that followed it (2026-09-06)

`strip_heredoc` existed so a heredoc's body could not look like chained commands. It cut at the
marker and returned everything before it — dropping the body **and the rest of the command**. The
shape that lost is the one this family writes constantly: a patch heredoc, then the gate.

```
python3 - <<'PY'
...
PY
inv quality.precommit 2>&1 | tail -30
```

The table saw `python3 -`. Every pattern builds on this function — `strip_quoted` and `split_chain`
both call it — so the loss was uniform rather than confined to one row.

Over the 7 days to 2026-09-06, 15,479 calls, 1,569 of them carrying a heredoc: **1,267 tag hits were
invisible, across 30 sessions.**

| row            | hits recovered |
| -------------- | -------------: |
| `head/tail`    |            437 |
| `exit-masked`  |            381 |
| `grep/find`    |            218 |
| `search\|head` |            105 |
| `git-mutating` |             38 |
| the rest       |            114 |

Corpus-wide that is `head/tail` 25.0% -> 27.8% and `exit-masked` 15.3% -> 17.8%, which understates
it badly: the calls concentrate in the sessions that drive edits through scripts, so per session the
correction reached **+12pp** — one session's `exit-masked` moved 26% -> 39%, another 20% -> 32%.

**One of the understated sessions is a published corpus row.** Sample 6 of
`power-user-linux-setup`'s adherence corpus is recorded at 27% `exit-masked` against a real **38%**,
and it is the row the gate-versus-listing argument leans on hardest — "the cleanest possible case of
a high rate that means nothing". Any row of that corpus taken from a heredoc-heavy session is
understated by the same mechanism, which is a correction to the reasoning and not only to a cell.

[PITFALL: **that 38% was published here as 37%, because a re-score has to use the row's own
boundary.** The corpus's rows are `--until` measurements, and only three of the twelve record the
boundary they used; the rest record the session start. Re-measured 2026-09-07 at sample 6's recorded
boundary the denominator reproduces exactly — 216 calls, the row's own `calls` figure — and the rate
is 38%. The 37% first published here is the **whole transcript**, 252 calls, which is a different
measurement wearing the same row number. Sample 1 shows how far that can go: whole-transcript it is
384 calls against the row's 331, and its `exit-masked` comes out **lower** than the published figure
(18% against 19%), so a whole-corpus re-score would print an improvement that no session made. A
corrected row needs the boundary, not just the transcript.]

The finding arrived sideways, which is the part worth keeping: `session-harvest`'s `claims` uses its
own copy of the `exit-masked` regex against the **raw** command, so the two skills disagreed. 390
calls in the week were tagged by `harvest` and not by `audit`; **388 of them were this bug** and 2
were genuine quoted mentions — the thing `audit`'s `strip_quoted` is right to exclude. Two
instruments over one corpus is how a defect in either becomes visible; a single one is only ever
self-consistent.

Now the function drops the body and resumes after the terminator, by the shell's own rule: `<<-WORD`
tolerates leading whitespace on the closing line, plain `<<WORD` requires the word alone at
column 0. The strict form for plain `<<` is deliberate — a loose one resumes inside a body whose own
text happens to be the delimiter, which puts body text back into the table. An unterminated heredoc
keeps the old behaviour and cuts to the end; there was exactly one such call in the week, and it was
a `<<<` here-string inside a quoted `rg` pattern, now excluded by a lookaround since a here-string
has no terminator to find.

[PITFALL: **a baseline saved before this fix is not comparable to one saved after.** The rates moved
because the instrument changed, not because any session did, and the two headline rows moved by
+2.8pp and +2.5pp — the size of a real regression. `save_baseline` records the instrument commit for
exactly this reason, so check it before reading a delta that straddles 2026-09-06.]

## One rate over two outcomes: what a column, a listing and a band each could not say (2026-09-06)

Migrated from `plans/2026-09-04-exit-masked-needs-a-gate-versus-listing-column.md` on retirement.
The rules it produced are in `SKILL.md` and in the script; what has no other home is the three
shapes that were designed, measured and rejected, and the numbers that killed each one.

**The problem.** `exit-masked` was one rate over calls that are not comparable. Four hand-read
samples from the adherence corpus:

| sample | rate | what was masked    | consequence                                                         |
| ------ | ---: | ------------------ | ------------------------------------------------------------------- |
| 6      |  27% | read-only listings | damage structurally impossible — no exit code carried anything      |
| 2      |  28% | the gate           | the session pushed five times on evidence it could not check        |
| 7      |  22% | the gate           | seven green claims; the unpiped re-run held, so all seven were true |
| 8      |  25% | **both**           | listings throughout, **one** masked gate run, five green claims     |

A reader ranking sessions by the headline number ranks them backwards on consequence.

[PITFALL: **the rates in that table are pre-fix, and three of the four moved** — left as the numbers
the decision was taken on, corrected here. Re-scored at each row's own recorded `--until`, first
2026-09-07 in `power-user-linux-setup`'s corpus and again 2026-09-28: sample 6 is **38%** (35
wrapped a gate, 47 a listing; 30/52 before `plans.py scan` joined the gate list), sample 7 **28%**
(31/5), sample 8 **18%** (16/23). Sample 2 was not re-scored. Two arguments lean on cells that
moved. Sample 6 is not "read-only listings": most of its masked calls were listings but 35 were
gates, and the highest rate is still the row whose greens all held, so the ranking-backwards point
survives. "Rejected 1" below rests on sample 8 being 99% listings with one masked gate run and five
green claims, and no window of that transcript reproduces it — 16 gate calls, and the corpus records
ten claims. The adopted two-count line would read `39 masked, 16 wrapped a gate` there, useful
either way; what is left unsupported is the stated reason for rejecting the column, not the design.]

**Rejected 1 — a second column (gate rate beside total rate).** Sample 8 killed it: that session is
99% listings and the 1% is the part a reader needs, so a rate cannot carry it. A column averages
away the single call that mattered.

**Rejected 2 — list the masked gate calls instead.** Adopted on the strength of the same four
samples, on the premise that such calls are few by construction and the list would be empty for a
clean session. **At corpus scale the premise is false**, and this is the measurement worth keeping:
over the 7 days to 2026-09-06, of 2,770 masked calls **1,389 (50%) were gate-shaped**, **55 of 67
sessions** had at least one, per-session counts ran to 83, and deduplicating did not rescue it —
distinct command shapes per session had a median of 14 and a maximum of 77, because the same gate is
typed with different `tail -N` values and different chained prefixes. A listing is a report section,
not a footnote. **Four hand-read samples were not a sample of the corpus**; they were a sample of
what a person had already found interesting.

**Adopted — two counts.** `n masked, of which m wrapped a gate`, which is one line, is exactly the
distinction the corpus recorded by hand, and leaves the existing `--samples` machinery to show
examples. "The gate" is derived from a name list (`inv <ns>.(quality|test|check|precommit)`,
`pytest`, `basedpyright`, `ruff`, `mypy`, `npm test`, `cargo test`, `make`, `tox`, `nox`,
`pre-commit run`) — one regex, no per-repo catalog, and it classifies half the masked population.
The more general rule that had been preferred on paper, "was this command's output ever asserted
about", was not needed and would have coupled the row to the claims matcher.

[PITFALL: **`harvest.py claims`, a command `session-harvest` had until 2026-12-26, looked like it
already answered this and did not.** It prints every green claim and then up to `--samples` masked
calls as **two independent lists**: no claim is tied to the call it rests on, and the masked list is
not gate-filtered. The assertion count exists; the correspondence does not. Checking that before
building was the cheapest step in the plan and it changed the answer.]

**The same shape on a second row.** `rg-replace` mixes `-rn` (loses line numbers, rewrites the
matched text) with `-ril` (turns a case-insensitive file-list search into a case-sensitive line
search) and with the deliberate `rg -o -r '' <pattern> <path>` extraction idiom. Over the 30 days to
2026-09-06: `-rn` × 62, bare `-r` × 13, `-ril` × 6, `-rln` × 4, `-rl` × 2, `--replace` × 1 — 73
bundle calls of 87 tagged. **The bare `-r` count had been zero when the question was first written
and was 13 by the time it was answered**, every one of them correct usage, so an expectation on the
row as a whole moved from "arguably `zero`" to "unsatisfiable" while nobody was looking. That is the
argument for measuring a row again at the moment you score it, rather than trusting the measurement
that motivated it.

**Rejected 3 — score `exit-masked`, or a gate-only version of it.** The hoped-for argument was that
a gate-only rate has a defensible target of zero. What disqualifies both is upstream of the split:
whether a masked exit code cost anything depends on the shell, a shell setting `pipefail` carries
the status through the pipe, and a transcript records the command and not the shell. Any verdict
here is a confident number standing on an assumption about a machine the instrument never saw. The
row is reported, split, and left unjudged; `head/tail` scores the habit instead, from output loss,
which holds on every machine.

## What a session view owes a reader that a corpus table does not (2026-09-06)

Migrated from `plans/2026-09-06-audit-session-mode-silently-drops-flags-and-rows.md` on retirement.
The rules are in `SKILL.md` and in `SESSION_ROWS`; what has no other home is the three shapes that
were rejected and the measurements that killed them — plus one distinction that was nearly filed as
a defect and is not one.

**The finding, in one sentence: `--session` was a second-class path.** `report_session` returned
before the tail of `main()`, so `--json` was accepted and silently did nothing, and `rg-replace` was
computed but appeared in none of the three lists that decide what a reader sees. Both are the shape
this corpus keeps finding in its own instruments — an option that is accepted and does nothing, a
measure that is computed and never displayed — and neither is visible from the output, which is what
separates them from a fix in passing.

The cost of the first was specific rather than theoretical: **the harvest's adherence step is always
a `--session` run**, so the machine-readable form was missing in exactly the mode one existing
caller uses. `--save-baseline` took the opposite half of that decision and now errors (exit 2)
instead of being silently skipped, because one session's rates genuinely are not a corpus baseline.
A flag that works on some invocations and not others costs a retry every time an agent assumes
uniformity, and silence is what makes it cost the retry twice.

[PITFALL: **the same defect was one level further in, and only building the view found it.**
`EXPECTATIONS` judged `find-not-fd` while `rates()` computed `RATE_COLUMNS` plus two — and
`find-not-fd` was in neither, so `compare` read it as absent from both runs and skipped it as "a
pattern added since this baseline was saved": silently, every time, permanently. **A judged row that
is never computed and a computed row that is never displayed are the same defect.** Nothing would
have found this by reading; it surfaced because building the session view meant listing the rows.
`rates()` now returns `SESSION_ROWS` and a test asserts every `EXPECTATIONS` key is computed.]

**`0%` in a session view did not mean zero, and that one is a display fault rather than an
instrument fault.** Rates printed as `:.0%`, so at session scale a single instance rounds away — a
run that piped exactly one command to `head -40` read `head/tail=0%` at n=215, because 1/215 is
0.47%. Worth recording because of how close it came to being filed as a missed tag: the predicate
was tested directly against the exact command, returned `True`, and only then did the arithmetic
explain the zero. **The instrument was right and the display was lossy**, which is a different fault
from the two above and would have been filed as the same one.

It is not a curiosity at this scale. Measured over the 7 days to 2026-09-06, 67 sessions, median
session n=247, so one call is 0.40%: of the 30 sessions carrying at least one `rg-replace`, **13
would print `0%`** — and `find-not-fd` 9 of 20, `redirect-then-filter` 5 of 9, `find-exempt` 2 of 3.
A false zero on roughly half the sessions that have the finding is the failure the row exists to
prevent, arriving through the formatter.

**Rejected — one decimal place.** `0.4%` is honest and still makes the reader do arithmetic to learn
that it means one call. The count is the thing a session reader wants; the rate is the thing a
corpus reader wants.

**Rejected — keep `RATE_COLUMNS` as the session view's column list.** Every question here was
secretly an argument about horizontal space in a line already 229 characters wide for 11 rows. A
corpus table is models × rows and has a real width budget; **a session view has one row, so it does
not have to be a line at all.** Printed vertically, one row per line with its count and its rate,
there is nothing to trade off — so `rg-replace`, `find-not-fd`, `grep-r-not-rg`, `find-exempt`,
`echo-exit`, `git-C-mutating` and `search|head` all join the view, and `RATE_COLUMNS` keeps its own
job. **A zero that is printed is the point**: the original finding was that a session could commit
`rg-replace` and read an adherence line that did not mention it in either direction, and a row
nobody prints cannot be read as zero.

**Rejected — a scale-dependent `zero` (a count at session scale, a band at corpus scale).** Refused
as the threshold nobody can defend, which this corpus objects to in its own words elsewhere. The
band went entirely; `SKILL.md` carries the table showing every `zero` row passing for the busiest
model while carrying hundreds of instances.

Two things to carry forward. **The first run of the finished view caught the session that built it**
— `rg-replace 1 (-rn x 1)`, the exact shape the original finding said would go unreported, from a
session that had retired the plan measuring `rg-replace` hours earlier and then typed the bundle
anyway. Authoring a rule is not evidence of following it; measuring one is not evidence of measuring
it either. And **every session-scale number quoted before the morning of 2026-09-06 is a floor**:
`strip_heredoc` was dropping each command after a heredoc until that day, so the rounding counts
above were re-taken after the fix and the earlier ones were not.

## The habit is 9,224 calls; the harm is 9 (2026-09-08)

Every row in this instrument counts a **shape** — how often a session composed a call that could
lose data. None of them has ever counted the loss. `head/tail`'s own description asserted that it
"forces re-runs and hides failures", and only the first half had a number behind it.

It became measurable for one reason: layer 1 of the retired
`2026-09-05-a-piped-gate-that-cannot-lie.md`. With `pipefail` set in the agent shell a pipeline
reports the rightmost non-zero status instead of the filter's zero, so a writer killed by SIGPIPE
reaches the transcript as `Exit code 141`. Before that the same event returned 0 and could not be
distinguished from a clean run at any sampling rate.

Over the 30 days to 2026-09-08, 35,517 Bash calls:

|                                     |           |
| ----------------------------------- | --------- |
| calls tagged `head/tail`            | 9,224     |
| … whose output was **actually cut** | **9**     |
| share                               | **0.10%** |

Two statuses count and nothing else does. **141** is death by SIGPIPE; **120** is a Python process
failing to flush stdout at shutdown for the same reason — the shape every script in this repo had
until it handled SIGPIPE the same day. A failing gate behind a filter also returns non-zero under
`pipefail`, and that is the gate failing rather than the output being cut; merging the two would
destroy the distinction the row exists to make. `rg` with more matches than shown returns 1, which
is indistinguishable from "no matches", so it is left out and the row under-counts rather than
guesses.

**What this settles and what it does not.** The cost of the habit is the re-run and the masked exit
code, not lost bytes — so a session reading `head/tail=35%` should read a re-run tax, not a hole in
what it saw. It does not make the habit harmless: two of the nine are
`inv quality.precommit 2>&1 | head -20` at exit 120, which is a **gate** run whose output was cut,
and that is precisely the call whose verdict a reader acts on. Nine events across thirty days, with
two of them landing on the one command where it matters, is the honest shape of it.

Printed beside `head/tail` in the session view rather than as a row of its own: a new row is absent
from every stored baseline and would read as a regression on the first `--compare`.

## Piping a task into `tail` can hang it after its work is done (2026-09-05)

The worst case of `head/tail`, seen once: `inv <task> 2>&1 | tail -16`, where the task runs its
command with `pty=True`. The work was finished, and the parent process stayed for 1.7 hours, alive,
with no child and **no processor time**. That tells it from a slow run. The output file stayed
empty, since `tail` prints at the end, so a wait for a word in it could never end; stopping the
process printed "9 cases, all agree". That `pty=True` was the cause is the filing session's reading
and was not reproduced. Nobody can see from the command line whether a task opens a terminal, so the
way out is the known one: run it plain, or into a file that is read afterwards. No row of its own:
one case.

## The parallel-session rules were never measured (2026-09-10)

`~/.agents/AGENTS.md` credits four rules with every survival on the one evening this machine's
concurrency was measured: commit by pathspec, undo by SHA, `plans.py commit`'s private index, and
reading the ahead-range before pushing. None of the four was in `PATTERNS`, so "the rules are
holding" was an assumption. Three became rows; the first corpus run, 14 days to 2026-09-10 over
**26,319 calls**:

| row                  | hits | reading                                                              |
| -------------------- | ---: | -------------------------------------------------------------------- |
| `git-add-all`        |   81 | blanket stages on a shared tree                                      |
| `git-undo-relative`  |    1 | and it was `git -C ~/plans reset --soft HEAD~1`, in the shared store |
| `store-write-by-git` |  174 | raw git against the plans store where `plans.py commit` was owed     |
| `cut-message`        |    6 | prose that closed its own quote inside a `-m` argument               |

**`git-undo-relative` at 1 in 26,319 is the rule holding, and the one hit is the exact shape the
rule warns about** — a relative-ref reset in the directory several sessions write to at once. A row
that fires once is not noise; it is the only row here whose single hit is also its worst case.

**`store-write-by-git` at 174 is far above anything the plans behind it had counted**, which
recorded 2, 2 and 7 in named sessions. The samples are all genuine, and reading them turns the
number into a different finding: a large share are `git -C <store> add <paths>` immediately followed
by `plans.py scan --mode staged`. That is a session obeying the scan-before-you-commit rule, which
needs something staged, with a command that deliberately does its own staging through a private
index. **The two rules pull against each other**, and the count is mostly that rather than
carelessness. Worth `plan-conveyor`' attention rather than a stern row.

### Two false-positive shapes, both caught by reading the samples

Recorded because both were in the first draft and neither would have announced itself.

**An escaped quote is not a close.** `cut-message` walks to where the shell would end the `-m`
argument; the first version called `str.find`, which stops at a `\"` the author wrote inside their
prose. 30 hits over 14 days against plans documenting two, and the samples were ordinary commit
messages. Walking the string and skipping `\X` pairs took it to 7. Single quotes need the opposite
rule and get it free: no escape exists inside them, so the first one really does close.

**A search for the shape is not the shape.** The remaining odd hit was
`rg -n -o '…|git commit -m "contributing: the deps|…'` over a transcript — the row's gate matched
raw text rather than shell structure. Gating on `strip_quoted` took it to 6. This is the same
one-directional bias `rg-replace` and `find-not-fd` already carry, landing again on exactly the
session that is working on the audit, and it is now three rows deep: **any row keyed on a command
name is gated on structure, no exceptions.**

The corollary is a rule about the table rather than about a row: **a new row joins `SAMPLE_TAGS` in
the commit that adds it.** Both defects above were invisible until the samples printed, and a row
whose samples never print cannot be checked by the next reader either — which makes it precisely the
weak detector this corpus refuses elsewhere.

### The fourth rule has no row, deliberately

"Did this session read `git log <upstream>..HEAD` before it pushed" is a question about the order of
two calls, and every predicate here judges one command with no memory of the last. A row matching
the push alone would score every push a miss, including the careful ones — a verdict nobody can
satisfy is one that gets ignored, which is why `grep-r-not-rg` has no expectation either. Named here
so the gap is a decision rather than an oversight.

## A resumed session was counted once per transcript (2026-09-13)

**Every corpus figure above was taken with this live.** A resumed session writes a new transcript
that repeats its parent's history, and `load_calls` concatenated every transcript in the window, so
a call was counted once per descendant still inside it. Found by reading the `cut-message` samples,
which printed two commands twice under two session ids with the same timestamp.

The key was measured rather than chosen: over seven days, all 649 replayed calls kept their
`tool_use` id, and id and `(timestamp, command)` agreed on every one. The copy kept is the one in
the smallest transcript, since a descendant holds its parent's calls plus its own.

What it did to the seven days to 2026-09-13, 9,513 loaded and 8,864 distinct:

| row           | counted |  once | rate moved |
| ------------- | ------: | ----: | ---------: |
| `head/tail`   |   1,600 | 1,453 |    -0.43pp |
| `exit-masked` |     978 |   875 |    -0.41pp |
| `heredoc`     |     466 |   423 |    -0.13pp |
| `git-add-all` |      19 |    12 |    -0.06pp |
| `cut-message` |       7 |     5 |    -0.02pp |

**Rates held within half a point, and counts did not.** The inflation is not uniform: it is whatever
the resumed sessions happened to do, so the small count rows moved most — `git-add-all` by a third.
The rates and verdicts recorded in earlier sections stand at that precision. The absolute counts —
this corpus's 81, 174 and 6 on the parallel-session rows, and the "9 of 9,224" above — were each
taken on a corpus that has since moved on, so they were not re-derived; read them as upper bounds. A
baseline now records `replayed_dropped`, and `--compare` says so when reading one that lacks it.

## Back to auto as the default (2026-11-25)

**The machine's declared mode is `auto` again**, so a session reading the 2026-08-24 sections to
decide whether a rule or the mode needs changing should start here. The declaration had stopped
describing the machine: 96% of Bash calls in the week to 2026-09-05 ran under auto, toggled per
session, because `acceptEdits` cost about 1,562 web prompts a month against auto's 10 classifier
denials, all benign. The user's threat model settled the rest: a mistake an agent can make here is a
mess in GitHub or in the OS, both recoverable, the OS from `power-user-linux-setup` itself.

What changed in `power-user-linux-setup`, all on 2026-11-25:

- `7acc9c2`: `claude_default_mode = "auto"`, with an `autoMode` block that lets an agent merge a
  pull request it opened on the user's own repo.
- `c0ee53f`: `git commit`, `git push` and `gh pr` are deliberately unmatched, through a
  `defer_overrides` knob in `cli-allowlist/tools.toml`, so the classifier judges them; force pushes
  and history rewrites keep ask rules and always prompt.
- `d7cc423`: the ask rules shrank from 704 to 440, keeping what leaves the machine.

So in the mode comparison above, "Who decides an unmatched Bash call" is the classifier, and the
`git commit`/`push` checkpoint is the classifier's judgment except for force pushes and rewrites.
The measurements in every section stay as taken; they describe the setup of their day. The full
reasoning is in that repo's `plans/2026-11-08-auto-mode-as-default-with-slim-rules.md` and its
`contributing/cli-allowlist.md`, section "`defer_overrides`".
