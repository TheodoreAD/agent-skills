# Steps 6 and 7: improving the skill

Read when SKILL.md's steps 6 and 7 sends you here.

## Contents

-
  6. Improve the skill when a run hit friction
-
  7. On friction, ask — then self-update the skill
- Self-update mechanics

### 6. Improve the skill when a run hit friction

**Only on real friction.** Until 2026-12-10 every run ended by asking what to change here, and the
skill grew with each answer ([`rationale.md`](rationale.md), "Why the skill was split"). Signals, in
rough order of how often they are missed:

- The user's invocation supplied behavior the skill lacks (see the third trigger below).
- A step ran and produced nothing of value, or the run's best finding came from something no step
  asked for. Both mean the procedure is mis-aimed, and the second is the easier to overlook because
  the finding still got made.
- A step was skipped as inapplicable — was that judgment right, or is the step written too narrowly?
- Anything the user had to say twice, or ask about after the fact.
- The skill contradicted itself, or an instruction turned out ambiguous when applied.

Fix it while the evidence is at hand. Keep the change small, and replace wording rather than adding
to it where you can. **A correction that a script can simply not make belongs in the script, not in
a new paragraph** — six of them are already there, each one having been written as prose first and
then recurred anyway. A new paragraph goes in the reference that owns its step, not in `SKILL.md`.

**Where the session is decides whether "act on it now" means an edit or a filing**, and this is not
a preference:

- **In the repo that holds the skill's source** — the checkout `skills-state` named in step 0: edit
  the source and commit it locally without asking — it is reversible, reviewable as a diff, and
  pausing for approval mid-run is what makes the fix get dropped.
- **Anywhere else**, which is nearly every harvest: **do not edit and do not commit.** File it with
  the command `skills-state` printed —
  `file a fix from another repo: python3 <plans.py> new <topic>
  --for <checkout>` — commit the
  plan in the store, and name the filename in the report. Filing is the immediate action, not the
  deferral, so the "do it now" pressure is unchanged.
- **When `skills-state` found no checkout** — an installed copy with no source repo on this machine,
  which is every reader who is not the author — there is nowhere to file, and a plan its reader
  cannot land is a plan that rots. Put the friction in the report under its own heading, one line
  per item, and file nothing. Reporting it back to the skill's author is a separate mechanism this
  skill does not have yet; do not improvise one.

[DECISION: the global rule wins over this skill's own instruction, and it is not close.
`~/.agents/AGENTS.md` says writing to another repo is out entirely, "however much a skill's own
instructions tell you to" — a clause that reads as though written about this exact step. The skill's
justification for committing directly was that a deferred fix does not happen; that was true when it
was written and is not now, because `plans.py new --for` did not exist then and `absorb` gives a
filed skill fix a real trigger in the next session working there. The reasons are also asymmetric: a
silent commit in a parallel session's tree is a correctness problem, a deferred fix is a latency
problem. Confirmed 2026-08-30 by the failure — a harvest run from an unrelated project made two
correct, gate-green edits to this file and committed them in a repo it had no business writing to,
left sitting in `git log` for whichever session pushed next.]

**Deploying the skill edit is not a harvest step.** The push is outward-facing and always asked,
under step 5's rules; installing and reloading the skill afterwards are `skill-authoring-taudelta`'s
sequence, and the report names that as outstanding rather than performing it. Confirmed 2026-08-28:
`Bash(git commit:*)` and `Bash(git push:*)` are both allowlisted on this machine, so no permission
prompt guards the push — the discipline is entirely instruction-side, deliberately (see
`~/.agents/AGENTS.md`, "Proposing an enforcement mechanism for agent behavior"). Do not read the
absence of a prompt as permission.

### 7. On friction, ask — then self-update the skill

**Not just this session.** Three triggers:

- A candidate doesn't clearly fit any routing filter in step 2 (e.g. arguably both plan-specific
  _and_ a durable cross-repo preference), or the significance test itself is a genuine toss-up.
- The user corrects a routing decision this skill just made.
- **The user's own invocation asks for behavior this skill doesn't have.** Arguments like "make sure
  you also check X, not sure the skill does that today" are a spec, not a one-off request. Applying
  them to the current run and stopping there is the failure this step exists to prevent — and it is
  easy to miss, because the run itself goes well. Confirmed 2026-08-28: every live-state check in
  step 5 arrived that way, was executed, produced the session's most valuable findings, and was
  nearly lost because nothing prompted writing it down. If the user has to ask "did you update the
  skill?", this trigger already fired and was missed.

In the first two cases use `AskUserQuestion` to resolve it for _this_ item — never silently pick a
side on a real ambiguity. In the third the user has already told you what they want; just fold it
in. Either way the resolution goes back into this skill's source (see below) so the same friction
doesn't recur. Resolving it for one session only defeats the point of a shared convention skill.

**Do the fold-back before the final report**, not after — which is why both skill steps sit ahead of
it — and say in that report which destination was updated (this skill's source, or the always-loaded
instructions file). A harvest whose whole subject is "what would be lost" should not end by losing
its own lesson.

## Self-update mechanics

Resolving friction (steps 6–7) means editing the skill's _source_, not whatever copy is in front of
the current session:

- The running copy — `~/.agents/skills/session-harvest/` (or a project-local
  `.agents/skills/session-harvest/`) — is a plain file copy dropped there at install time.
  Hand-editing it is silently clobbered by the next install and never reaches any other project or
  machine anyway. Never edit it directly.
- The canonical source is the repo these skills were installed from — for this author,
  [`agent-skills`](https://github.com/TheodoreAD/agent-skills); for you, your own checkout or fork.
  `skills-state` resolves it (`--checkout`, `$SESSION_HARVEST_CHECKOUT`, the repo above the script,
  else the one checkout under `plan-conveyor`' `projects_root` holding this skill's source) and asks
  when two qualify. Nothing about where any author keeps repos is written into the skill.
- **Only a session already working in that repo edits it.** From anywhere else the fold-back is a
  filing, per step 6 — the `--for <checkout>` command `skills-state` prints, committed in the store.
  Do not locate the checkout in order to write to it: an edit there is a commit in another session's
  working tree, which is what the global rule forbids outright. The filing is not a weaker outcome;
  `absorb` hands it to the next session that works there. With no checkout on the machine there is
  no filing either — the friction goes in the report, per step 6.
- When you _are_ in that repo, edit `skills/session-harvest/SKILL.md` (or `scripts/harvest.py`, and
  its tests in `tests/unit/test_harvest.py`): a small, additive change. Rationale for _why_ a
  resolution was made a particular way goes in `rationale.md` instead.
- Run that repo's quality gate, then commit — locally, without asking, per step 7. Its own
  `tests/unit/test_skill_layout.py` is part of that gate and enforces real limits (the description
  cap among them), so run it rather than eyeballing the frontmatter. Then tell the user what
  changed.
- **A `scripts/` edit does not reach this session's calls to the installed copy, and that bites
  during the run rather than after it.** Every `python3 ~/.agents/skills/<name>/scripts/<file>` call
  keeps executing the installed copy, so after committing a script change the session is reading
  output from the code it just replaced. Confirmed 2026-08-30: a session renamed `absorb`'s pairing
  output, committed it, then ran `absorb --apply` and got the old wording back — harmless there, and
  it would not have been if the change had altered behaviour rather than a string. Either call the
  checkout's copy for the rest of the run, or note which results predate the edit; do not re-derive
  the results from the new source and assume they match.
- **Say plainly that a committed edit reaches no installed copy yet**, this session's and other
  projects' on the same machine included, and that deploying it is `skill-authoring-taudelta`'s
  sequence. **Then measure the install state before reporting what the machine runs** — on a machine
  with parallel sessions another one may already have deployed it, so the state is shared. Diff it;
  that is what `skills-state` is for. Confirmed 2026-08-30: a harvest closed with "this one keeps
  running the old copy", the user asked, and the installed copy already carried the fix, deployed by
  another session twenty minutes earlier — a confident, specific, wrong sentence in the zone of the
  report reserved for what needs action.
