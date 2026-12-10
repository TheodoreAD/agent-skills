# The script

Read when SKILL.md's script section sends you here.

`scripts/harvest.py` carries every mechanical step: the boundary, the installed-vs-checkout
comparison, resolving this session's transcript, extracting the turns and answers, the live-state
sweep, the green-claim count, and what an earlier harvest in this session already filed. **Run it
rather than composing the commands by hand** — measured 2026-09-02 across 24,429 Bash calls in 1,134
transcripts, those commands were re-invented every run and drifted, so answers that ought to be
comparable across harvests were not. Six documented failures are now code the script cannot repeat
(the upstream branch is read rather than typed, nothing runs through a shell so no pipe can eat an
exit code, CI is read as JSON, `depends_on` is anchored, a job's transcript comes from its
`state.json`, answers are matched by tool-use id).

```shell
H=~/.agents/skills/session-harvest/scripts/harvest.py   # or <checkout>/skills/session-harvest/scripts/harvest.py
python3 $H boundary                                     # step 0, first command of the run
python3 $H transcript --expect '<a command this session ran>'
python3 $H turns                                        # step 4
python3 $H skills-state                                 # step 0 — needs a checkout, see below
python3 $H sweep --boundary <instant>                   # step 5
python3 $H claims --until <instant>                     # step 5, the exit-masked rule
python3 $H filed --until <instant>                      # step 8, every harvest — see below
```

**The bare `turns`, `sweep` and `claims` lines resolve the transcript from
`$CLAUDE_CODE_SESSION_ID`**, which Claude Code exports into every Bash call and which is the
transcript's own filename stem; a background job's `state.json` still takes precedence, and
`--session <id|path>` is for a harness that exports no id. Until 2026-09-05 they resolved from
nothing — `transcript --expect` printed the right path and the next line exited 1 with
`no transcript resolved` — and three harvests in two days re-typed `--session` by hand before the
script was taught to read the variable that had been in its environment all along.

**`skills-state` resolves its own `--since`, and prints the value it used.** Until 2026-09-08 the
block above read `--since <session start>` — a placeholder with no stated source. The value exists
(`transcript`'s `started:` line) but nothing said to take it from there, and the two commands are
independent, so a session batching its calls had to supply the flag before `transcript` had
answered. Six harvests substituted a guess; one was ninety minutes early and got the right verdict
anyway, which is how a placeholder survives. Too early prescribes the procedure's most expensive
step on evidence that does not support it; **too late drops a genuinely superseding commit out of
the window and fails closed behind a clean report**. The flag remains, as an override for a harness
exporting no id or to audit a window that is not this session's — and the `since:` line says which
it used either way, because the harm was never the wrong window but that a wrong one was
indistinguishable from a right one. A supplied value now also says how far it sits from the real
start and which way the window moved, since a guess and a deliberate audit look identical until the
two instants are printed side by side.

**`transcript` prints the session's longest idle gap, and one over a day means a resumed session.**
Every window anchored at `started:` then spans the gap, so `skills-state`, `filed` and `sweep` fill
with rows correctly attributed to other sessions — measured 2026-09-27, ~190 store commits to find
this session's 3, and a re-read prescribed on nine commits of which seven were not its own. Read
each row's attribution before its prescription there. The anchor itself stays at session start,
since a same-day session, the case every other measurement here came from, gains nothing from moving
it.

**The moved-since check baselines each skill on when its own body entered context, not on session
start.** Those differ by hours for a skill invoked late, and a harvest is loaded last by
construction — so session start gives this skill a false positive on itself every run, in the step
whose whole purpose is deciding whether to trust its own instructions. Confirmed 2026-09-07: a
harvest invoked in a session's last minutes was told its held copy might be superseded by three
commits that landed before the copy was ever read. The load instant comes from the session's own
`Skill` calls; a skill with no such call falls back to session start, and each row says which of the
two it used.

**`skills-state` compares the install against a checkout, and finds the checkout itself.** In order:
`--checkout <path>`, `$SESSION_HARVEST_CHECKOUT`, the repo above the script it is running from, and
then the one git checkout under `plan-conveyor`' configured `projects_root` (default `~/projects`,
walked three levels deep, symlinks never followed) that holds `skills/session-harvest/SKILL.md`.
That config is read at `~/.config/plan-conveyor/config.toml` on every OS; on Windows, a config
written before 2026-11-08 sits at `%APPDATA%\plan-conveyor\` instead and is read there while the new
path is absent — look there before concluding none is configured. So the installed copy answers step
0 on any machine that has the source somewhere, whatever the repo layout; a fork counts, and two
candidates make it ask rather than pick. It also prints the command step 6 files a skill fix with,
checkout path included, so no skill body has to name where any author keeps repos. **With no
checkout on the machine it exits 1 saying so** — the reader's normal case, an installed copy with no
source repo — and the right report line is that the comparison was unavailable, not that nothing had
moved. Until 2026-09-05 the install-side copy could never answer this without `--checkout`,
confirmed by a harvest that ran the block above verbatim and got the error on its first step-0
command.

Every subcommand is read-only and takes `--json`. Two things are deliberately **not** in it: the
gate re-run (that is the repo's own command, and hard-coding one would be wrong in every repo that
spells it differently) and anything that writes — a script that both measures and writes is one an
agent runs without reading. The judgement below is the rest of the skill, and none of it moves.
