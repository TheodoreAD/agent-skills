# Steps 1 to 4: what to keep and where

Read when SKILL.md's steps 1 to 4 sends you here.

## Contents

-
  1. Significance test first
-
  2. Routing filters
-
  3. There is no memory tier
-
  4. Loose-ends pass

### 1. Significance test first

Re-read the conversation for candidates. For each one, before anything else: _if this were lost,
would a future session go wrong?_ Anything that fails this is dropped (optionally noted in the
report as "considered, not worth persisting"), not proposed. This is the actual noise filter — apply
it upstream of routing, not after.

**Then, for anything shaped like a convention — "always do X", "never do Y" — check it is actually
true before proposing it.** Every filter below assumes the candidate is correct and only decides
where it goes. A convention inferred from what this session happened to do, or from a sample of one
or two sibling repos, is a hypothesis: check it against the tool's own documentation and real
community practice first, and say which you checked. Losing a candidate costs one rediscovery;
writing a wrong one into a shared doc costs every future reader, and the shared doc is exactly where
nobody re-derives it. Confirmed 2026-08-27: a harvest proposed recording "don't make `tests/` a
package" from two sibling repos that happen not to — pytest's own docs say the opposite for the
default `prepend` import mode ("highly recommended to arrange your test modules as packages"), and
the session had actually backed out of `__init__.py` to satisfy a shared type-checker config. The
true finding was a different claim with a different destination, and only the user pushing back
surfaced it.

### 2. Routing filters

For what survives the significance test:

- **Plan-specific content → `plans/*.md`, never memory.** If the session touched or produced work
  that the `plan-conveyor` skill would track — a design, an idea, in-progress implementation — it
  does not get a memory entry. Check whether the relevant `plans/YYYY-MM-DD-*.md` already captures
  it; if the repo uses `plan-conveyor` and it doesn't, say so and offer to create/update the plan
  file instead of saving to memory. Memory has no retirement mechanism, so a plan snapshot parked
  there would just rot silently — `plans/` already owns that lifecycle. **If a plan file already
  exists but its `status` is now stale** (e.g. `planned`/`in-progress` when the session just
  finished landing and verifying the work), invoke the `plan-conveyor` skill directly to apply its
  own status-bump/retirement procedure — don't improvise an `AskUserQuestion` about whether to
  retire it. Confirmed as friction 2026-08-23: asked the user a retirement judgment call that
  `plan-conveyor`'s own retirement procedure (`plans.py guide retire`) already answers (default:
  preserve unless the rationale is already covered elsewhere in the repo); the user's correction was
  "why isn't the plan docs skill kicking in?"
- **Repo-specific durable knowledge → `AGENTS.md`/`docs/`/`contributing/`, never memory.** Use this
  split, not a flat "put it in AGENTS.md":
  - `AGENTS.md` (or equivalent instructions file) — only operating instructions an agent needs on
    _every_ task in that repo (commands, conventions, gotchas that change behavior). Keep it
    minimal: it's loaded into every session unconditionally, so this is the actual bloat-avoidance
    lever, not a place to write everything learned.
  - `docs/*.md` — usage-facing reference material, linked from `AGENTS.md`, read on demand.
  - `contributing/*.md` (or a skill's own `references/*.md`, if the knowledge is about a skill
    itself rather than the repo) — design rationale, prior art, implementation gotchas, also on
    demand.
- **Cross-repo/personal preference (not tied to one project) → `~/.agents/AGENTS.md`, never memory
  either.** Same logic as the repo-specific split above, one level up — version-controlled via its
  real source. A harness that reads its own path instead (Claude Code's `~/.claude/CLAUDE.md`) holds
  a copy or symlink of that file, never a second home to write to. If `~/.agents/AGENTS.md` is
  generated (assembled from fragments, deployed by a dotfile manager, symlinked out of a repo), the
  source is what changes, never the deployed file — that copy is silently overwritten on the next
  run, so an edit there is lost and reaches no other machine. And the source changes **only from a
  session in the repo that holds it**; from anywhere else the candidate is filed for that repo with
  `plans.py new --for`, per the write set at the top of the procedure. On this author's machine the
  source is a fragments directory in a separate setup repo, whose own `README.md` says which
  fragment owns what. **Read the canonical source before drafting an addition — the deployed copy
  loaded into a session's context can be structurally stale against it.** Confirmed 2026-08-24: a
  session held a ~20 flat-section `~/.agents/AGENTS.md` while the source had been restructured to 7
  clustered ones, so an addition drafted against the section names in context would have targeted
  headings that no longer existed. `grep -n '^## ' <source>` first. **A candidate that's a _variant_
  of a rule already there extends that rule's existing section — it doesn't get a new one.**
  "Already covered → skip" (below) is for an exact duplicate; this is the near-miss case, where the
  principle is written down but this particular shape of it isn't. Default to appending a short
  paragraph to the section that already frames it, because that file is loaded into every session in
  every repo, so a new heading costs context everywhere and a reader who sees three instances under
  one principle generalizes better than one holding three unrelated rules. Reach for a new section
  only when the trigger and the detection signal are both genuinely different from anything already
  there. Resolved 2026-08-23: "don't characterize a multi-file diff from one sampled file" was
  folded into "Verify what actually happened, not what output looks like" — which already covered
  clean-stdout-vs-exit-code and test-suite-vs-throwaway-script, both the same "the convenient
  surface signal isn't the real signal" shape.
- **A skill that already owns the topic beats a new always-loaded rule.** `~/.agents/AGENTS.md` is
  not the default home for every cross-repo finding. Whatever document states that file's admission
  criteria is the gate (on this author's machine,
  `power-user-linux-setup/contributing/global-agents-md.md`'s "Admitting a new rule"); where no such
  document exists, the tier test below still applies — a rule whose miss is _silent and expensive_
  belongs in the always-loaded file, while one with a sharp trigger whose miss is _cheap and
  recoverable_ belongs in a skill. Check the file's current size against its own reference points
  (`grep -c '^### '`, `wc -l`; ≤15 rules / ≤200 lines) before proposing, and say the numbers out
  loud when asking — admission is a real cost once it is over them, and the user should decide with
  that in view. Resolved 2026-08-25: `pgrep -f` matching the harness's own `zsh -c … eval` wrapper
  (a false positive that reads as a real process) went to `session-bash-audit` — which already
  invites newly noticed Bash anti-patterns and can _measure_ the rate — rather than becoming a 34th
  rule in a file already at 33 rules / 390 lines. Counter-example, resolved 2026-08-28 the other
  way: a non-terminating CI-poll loop went to the always-loaded file _despite_ it standing at 37
  rules / 446 lines, because the tier test is decided by the miss, not by the budget — this miss is
  silent by construction (a loop that cannot fail emits nothing, so "still waiting" and "will never
  finish" look identical) and it had already made a session report a result it could never observe.
  Size pressure argues for a skill; it does not overrule "silent and expensive". Two levers keep the
  cost honest when the always-loaded file wins: extend an existing section instead of adding a
  heading (rule count unchanged), and end the rule on the command that replaces the habit rather
  than on the warning. Report the before/after line count either way.
- **Destination mid-restructure → the plan reshaping it, not the file.** When a candidate's correct
  home is currently the subject of an open `plans/*.md` that is reshaping it — especially one that
  defines its own criteria for what may be added — record the candidate _in that plan_, as a
  `[NEEDS CLARIFICATION: ...]` item stating its trigger, rather than appending to the file.
  Appending bypasses the criteria that plan exists to enforce, risks the addition being restructured
  away unread, and conflicts with whatever session is doing the restructuring. Applies to any
  destination with an open plan owning its shape, not just `~/.agents/AGENTS.md`. Resolved
  2026-08-23: two cross-repo rules routed to `~/.agents/AGENTS.md` while the (since retired)
  leanness pass was actively cutting it from 30 sections and adding admission rules of its own; both
  candidates were parked in that plan instead of appended, and were decided at its close.
- **A candidate belonging to another repo is _filed_ there, not queued here.** As of 2026-08-29
  `plan-conveyor` has `plans.py new <topic> --for <repo>`, which writes the plan into that repo's
  store mirror outside every working tree: no commit crosses, and the session that next works in
  that repo is offered it by `plans.py absorb`. Prefer it over a `depends_on` plan in the current
  repo, which was the workaround before the mechanism existed and leaves the candidate somewhere the
  owning repo never looks. Commit the filed plan in the store immediately — a dirty store forces
  every other session into the add-a-new-file fallback for as long as it lasts. `depends_on` keeps
  its own, different meaning: **this** work cannot land until that repo changes, which is a
  dependency rather than a delivery.
- **A skill or an instructions file that was misused, misread or ignored → filed immediately,
  against the repo that owns it.** Not held for the report, not described in prose at the end: use
  `plan-conveyor`' own routing — `plans.py new <topic>` when this repo owns the skill,
  `plans.py new <topic> --for <repo>` when another does, committed in the store straight away — and
  then have the report name the finding and the plan filename. The rule is "file first, report
  second", because a finding that exists only in the report dies with the terminal.

  This covers three shapes, and all three are easy to mistake for narration rather than findings:
  - a rule that was **followed and still produced the wrong outcome** — the rule is wrong or aimed
    at the wrong case;
  - a rule that was **reasoned around** — the wording explains a mechanism rather than stating a
    constraint, and a mechanism can be argued with;
  - a rule that was simply **not followed**, repeatedly — the wording is fine and something else is
    failing, which is a measurement question rather than a rewording one.

  Say which of the three it is, since each has a different fix, and attach whatever the session can
  count. Confirmed 2026-08-30: one session produced all three — a `~/.agents/AGENTS.md` memory rule
  reasoned around, a status gate bypassed by editing frontmatter instead of calling `set-status`,
  and a `head`/`tail` prohibition violated in 28% of the session's own Bash calls. Each became a
  filed plan against the repo owning the rule; none would have survived as a paragraph.

  **Check whether the misuse is already filed before filing it, and search the store as well as the
  repo.** On a machine running parallel sessions the likeliest explanation for a rule being broken
  is that somebody has already noticed — the same reasoning as step 5's already-owned bullet, which
  is written for the live-state sweep and is easy not to apply here. When it is owned, the session's
  numbers are _evidence for that plan_, and where they go depends on whose plan it is. **A plan of
  this repo's own takes them directly** — in its `plans/`, or in its store mirror when the repo
  keeps its plans there — as ordinary work in the session's repo; `plan-conveyor` prefers one plan
  per topic, and a second one splits the corpus the first is accumulating. Confirmed 2026-08-30: a
  session measured its own Bash calls, found 36% piped through `head`/`tail` and was about to file
  it — two plans already owned the contradiction, one of them citing "25–36% for two other sessions
  the same day". What survived as genuinely new was one row nobody had measured, and it landed in
  the existing plan as a fourth sample.

  **A plan filed for another repo, which this session did not write, is never edited: file the
  evidence `--for` that repo as a new plan whose opening line names the plan it belongs to.**
  `absorb` pairs a filing with the plan it cites, and the session working in the owning repo merges
  the two there. Confirmed 2026-09-13: a `repo-tasks` session filed a second occurrence this way,
  asking to be merged, and the absorbing session folded it into its owner in one commit. Editing in
  place was the earlier rule, and it cost twice over: it wrote into a directory several sessions
  share, where `absorb --apply` could take the file between the edit and the commit (confirmed
  2026-09-04, 76 deletions and 0 insertions recorded under a message announcing an addition), and it
  made the skill able to change durable files it had not written, which a filing gets for free by
  other means.

  **Correcting a plan this session wrote is still an edit, and still races absorption**, so commit
  it in the same breath. `commit` names where the file went when that happens, so a `(removed)`
  result is information rather than an investigation, but the interval is yours to keep short.
- **Already covered → skip.** If an existing doc already says this, don't write a duplicate — check
  first.
- **Meta-conventions about how to build things in this ecosystem (e.g. "skills should do X by
  default") → the relevant existing skill's own docs, not a feedback memory** — even though on the
  surface "how to approach work" sounds like the `feedback` bucket. Resolved via `AskUserQuestion`
  during this skill's own design: a preference about how _new skills_ should be authored belongs in
  the skill-authoring-taudelta skill (durable, version-controlled, visible to every
  contributor/tool), not this harness's private memory store. Use that as the default for similar
  cases rather than re-asking each time.

### 3. There is no memory tier

**Every survivor lands in a plain file, and step 2 is the whole of the routing.** A harness's own
memory store is never a destination — not for durable content, not for perishable content, not as a
staging area, not "just this once".

[DECISION: stated by the user 2026-08-29 — no memories, for any harness, for any project, for any
reason, because project data and user-wide practices must not be vendor-locked. The carve-out is
harness **configuration** (`settings.json`, hooks, keybindings), which is expected to differ per
harness because it describes the tool rather than the work. The sorting rule: configuration
describes the harness; anything describing the work is a plain file any agent can open.]

**State the ban, not the mechanism.** Earlier versions of this step sent "genuinely temporary"
survivors to the harness's memory store, and explaining _why_ that store is a poor home is precisely
what let a session reason its way to an exception — see [`rationale.md`](rationale.md), "Why no
memory tier at all".

If a candidate fits no filter in step 2, that is a signal to add a filter there (step 6's
self-update) — never a reason to reach for a harness feature. The gap is usually smaller than it
looks: an `in-progress` plan is already sorted above everything else by `plans.py list`.

### 4. Loose-ends pass

Separate from the memory scan: is there in-progress state in _this_ conversation that isn't
memory-worthy (failed step 1) and isn't covered by a plan file either, that compaction would still
lose track of? Surface it explicitly — recommend a `plans/*.md` entry if it's real design/idea work
worth resuming, or say plainly that it's fine to let go if it's genuinely ephemeral task state.

**Read the conversation, not only the summary.** A compacted session hands you someone else's
précis: intermediate summaries drop exactly the loose ends this step exists to catch, and their
confident tone reads as completeness. `python3 $H turns` prints the real user turns and every
`AskUserQuestion` answer from the transcript, in order — re-read the original instructions rather
than the recap of them. Confirmed 2026-08-28: the brief's own "this needs a full tier run
afterwards, only one common cause was established" survived into no summary, and neither did an
explicitly-declined consumer sweep.

**Confirm the transcript is yours before reading anything into it.** In a background job the session
id is not the transcript id, and every guess at it lands on a real file belonging to someone else —
confirmed 2026-09-01, when a harvest read a stranger's session and reported 386 calls, none of them
the job's, without a single sign anything was wrong. The script resolves this from the job's
`state.json` and prints the path it settled on; `--expect '<a command this session definitely ran>'`
is the check that costs nothing, selecting the transcript by content when no id is to hand and
verifying it when one is. **Never reconstruct a path from an id you inferred** — a wrong id that
names nothing errors out, while one that names the wrong file cannot be told from a right one by
reading the output.

**The brief arrives in three ways, and a run that finds two has not been told so.** A user turn is
one; an `AskUserQuestion` answer is the second; the third is a message the user sends **while a turn
is still running**, which the harness records as a `queue-operation` rather than as a user turn.
`turns` prints all three, labelled, with the harness's own noise (task notifications, subagent
hand-backs, interruption markers, slash-command wrappers) counted separately so "six user turns"
cannot mean three. A subagent's report arrives in the mid-turn population and is not the user: it
was counted as one until 2026-09-29, 6 of 6 "mid-turn" entries across two filed sessions. Confirmed
2026-09-02: a session's richest instruction — new scope, roughly its last third, two plans and six
commits — was sent mid-turn and appeared in none of the six turns the extraction reported. **The
miss is invisible exactly where it costs most**, because a mid-turn message is what a user sends
when they think of something while the agent is working, so it is disproportionately new scope with
no earlier trace to recover it from.

**The answers are half the brief, and on a tool-driven session they are most of it.** A user turn is
`type == "user"` with text; an answer to an `AskUserQuestion` is not, so a scan written for the
first finds none of the second. Confirmed 2026-08-31: a five-hour session's extraction returned ten
"user turns", of which most were slash-command wrappers and one was `/clear` — while every
substantive instruction in the session had arrived as an answer and appeared in none of them. A
harvest reading only the turns would have concluded the user said almost nothing and harvested
against its own summary. The two populations differ in content, which is why an incomplete filter is
worse than a miscount: a listed option is a word or two a harvest could infer from what the session
then did, while a typed answer is the user writing prose about what they want, which is exactly what
this step exists to recover.

[PITFALL: **this filter has been wrong in both directions, and both times the wrong version looked
right.** First a heuristic looking for "question" and "answers" anywhere in a tool result, which
returned `Read` outputs alongside real answers. Then a narrowing that named
`Your questions have been answered:` as _the_ marker and missed every typed answer — those open
`The user answered:` — on a session where three typed answers carried the whole second half of the
brief. The narrowing's own confirming note predicted its successor's failure without recognising it:
"harmless here because both real ones were found, and precisely the shape that returns a plausible,
incomplete set on a session with more of them". `turns` now matches by **tool-use id** — it asks the
transcript what the tool was, rather than what its output looks like — and prints a raw preamble
count beside it so a disagreement is visible rather than silently resolved. A disagreement is
normal: this skill's own text quotes both markers, so any transcript that loaded it counts itself.]
