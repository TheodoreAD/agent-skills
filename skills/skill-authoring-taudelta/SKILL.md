---
name: skill-authoring-taudelta
description: "Use when writing a new Agent Skill, editing an existing SKILL.md, or getting a skill change actually deployed — where the source lives versus the installed copy, why editing the installed copy silently does nothing, the edit → gate → commit → push → re-install → verify sequence, how to publish a skill repo so `skills add` finds it, how to word a `description` so it triggers on real requests without stealing another skill's, and when something should be an instructions-file rule instead of a skill at all."
compatibility: Node (npx) for the skills CLI install commands; the skill-fitness skill's scripts for the measurements it asks for. Its own scripts/names.py is stdlib Python 3.11+ and reaches skills.sh over the network unless run with --offline.
---

# Authoring and updating Agent Skills

A skill is a directory with a `SKILL.md` at its root: YAML frontmatter and markdown instructions.
`references/` holds anything read on demand, `scripts/` anything the skill runs. That is the whole
format, and it is read by every agent that speaks the Agent Skills convention.

The frontmatter is the specification's six keys and no others: `name` and `description`, which every
agent matches on; `license`; `compatibility`, up to 500 characters of **environment requirements** —
the product a skill is meant for, the system packages it needs, whether it reaches the network;
`metadata`, a string-to-string map for what the spec does not define; and the experimental
`allowed-tools`. Use `compatibility` on any skill that ships a script or instructs a write outside
the session's repo, and leave it off a pure convention skill — the spec's own note is that most
skills do not need it. A key under `metadata` is yours to explain, so it is a decision recorded in
the repo's instructions first; `metadata: family:` was added in passing here, read by nothing, and
removed.

This skill covers writing one and — the part that actually goes wrong — getting a change to one to
take effect.

## What this skill reads, runs and writes

It ships one script, `scripts/names.py`, which reads skill directories and queries a public search
endpoint. Everything else it touches, it touches through the commands it tells you to run.

- **Reads**: `scripts/names.py` reads the `SKILL.md` of each skill under the roots you give it — by
  default the loader's own scopes, `~/.agents/skills/` and a project's `.agents/skills/` — taking
  the name and a digest of the file, nothing more. No transcript, no process, no git state.
- **Runs**: `npx skills add`, `skills update`, `skills ls`, `skills remove`; `skill-fitness`'s
  scripts for the measurements below. `names.py` shells out to nothing at all.
- **Writes**: `skills add --global --agent universal --agent claude-code` copies skills into
  `~/.agents/skills/`, links each one from `~/.claude/skills/<name>`, and records it in
  `~/.agents/.skill-lock.json`; `skills update --global` rewrites what moved upstream. Without
  `--global`, and standing in a repo, `add` writes `.agents/skills/`, `.claude/skills` entries and
  `skills-lock.json` into that working tree — which is why the flag is not optional here. Another
  installer the machine declares writes its own copies and record instead. Nothing else.
- **Network**: `skills add <owner>/<repo>` clones the repo you name. `names.py` queries
  `skills.sh/api/search` — one GET per name, sending only the name — unless `--offline`, which makes
  it network-free.

## Updating a skill and redeploying it

**The copy under `~/.agents/skills/<name>/` (or an agent-specific directory, or a project's
`.agents/skills/`) is not the source.** It is a plain file copy made at install time. Editing it
looks like it works, and then: the next install overwrites it, no other project or machine ever sees
it, and there is no diff, no commit, and no review of what changed. Every skill edit starts by
finding the source repo.

1. **Find the source.** Its README or the skill's own footer normally names it. If not, the
   installer's record says where it came from (`skills ls` for the `skills` CLI,
   `~/.apm/apm.lock.yaml` for APM), and the repo is a normal `git clone` away. If you cannot
   establish which repo owns a skill, ask rather than editing the installed copy as a fallback.

2. **Edit the source — if your session is in the repo that owns it.** Keep it additive and small — a
   bullet under the rule it refines, not a rewrite. Reasoning for _why_ goes in `references/`, not
   the body (see "What goes in the body" below).

   **From a session working in a different repo, this sequence stops here.** Editing and committing
   in a checkout that is not your session's is a commit in someone else's working tree, and on a
   machine running parallel sessions it looks routine in `git log` — the session that owns the repo
   may push it without knowing it was not theirs. File the change instead, against the skill's own
   repo, and let the next session working there apply it. Confirmed 2026-08-30: a run made two
   correct, gate-green edits to a skill from an unrelated project and committed them there, which is
   how this clause came to exist.

3. **Run the repo's quality gate.** Markdown is not exempt: a formatter that reflows prose will
   rewrite a `SKILL.md`, and a doc-only change that skipped the gate is the most common way to
   schedule a red CI run for someone else.

4. **Commit, and ask before you do** unless the repo's own conventions say otherwise. A skill is a
   shared convention; a change to it is a change to how every future session behaves.

5. **Push.** This is the step that gets skipped, and it is the one that matters: the installer
   **clones from the remote**, so an edit that is committed but not pushed is invisible to the
   install. A local commit changes nothing about what any agent loads.

   [PITFALL: **Pushing is necessary, not sufficient — `skills add <owner>/<repo>` takes the remote's
   _default branch_.** From a feature branch the push succeeds, the re-install succeeds, and nothing
   new is installed; step 7 then compares the installed copy against a checkout that was never
   published, and every command in the sequence exits 0. Merge first, or install from the local path
   while iterating (below).

   **A linked worktree is where this bites without anyone choosing a branch**, because a worktree is
   always on one — that is what it is for — and nothing in the working tree says so. Claude Code's
   `EnterWorktree` puts one at `.claude/worktrees/<name>` inside the repo; VS Code's worktree
   support puts one in a sibling `<repo>.worktrees/` by default, with no setting to change it.
   `git rev-parse --git-common-dir` pointing somewhere other than this checkout's `.git` is the
   direct test.]

6. **Re-install.** Nothing watches the source. **Where the machine installs skills declaratively**
   (a setup repo, a dotfile manager, APM), run that mechanism, never the CLI beside it, so its own
   record of what is installed stays true. **Use its update command**: one that keeps the commit in
   a lock file, as APM does, installs that commit again and reports success. Such an installer may
   also keep a file edited by hand and refuse to update it, so read what it printed. Only where
   there is no such mechanism, refresh a skill the CLI installed, or add a new one:

   ```shell
   npx skills update --global <name>      # one installed skill (omit the name for all of them)
   npx skills add <owner>/<repo> --global --agent universal --agent claude-code --skill <name>  # a new one
   ```

   [PITFALL: **`--yes` on `skills add` and `skills update` also goes past a critical security
   rating.** Leave it out. An agent does not need it: the CLI sees that an agent is running it,
   answers its own prompts and still refuses a **critical** rating with `SKILLS_AUDIT_BLOCKED`. **A
   high or medium rating stops nothing**: `update` prints it and installs (seen 2026-12-26), so read
   what was printed. A person at a terminal is shown the rating and asked. Use `--yes` or
   `--bypass-audit` only when nothing is flagged, or when the user has read the audit page the
   refusal links and said so: **a flagged skill is the user's to decide.** (`npx --yes skills …` is
   another flag, npx's own, and is harmless.) Read in the source of CLI 1.12.2 on 2026-12-26, and
   `update` seen to refuse. That morning an `add … --yes`, passed to get past the prompts, had
   installed a skill that was rated critical by the afternoon.]

   **Name both agents on `add`, and no others.** Since CLI 1.9.0 the install mode depends on how
   many skills directories the targets span: with Claude Code alone it copies straight into
   `~/.claude/skills/` and leaves `~/.agents/skills/` — the directory every other agent reads —
   empty; with `universal` beside it, it writes the one real copy there and links Claude Code to it
   per skill. Naming further agents only adds links, since nearly all of them read
   `~/.agents/skills/` themselves. Measured 2026-11-25 on a throwaway `HOME`. Without `--agent`, run
   non-interactively, the CLI installs for every agent it detects. Seen 2026-11-08: one skill was
   installed for seventeen agents, and on a machine with an agent keeping its own directory, a later
   declarative install never removes those copies.

   [PITFALL: **`-g`/`--global` is not a default — without it the scope depends on where you are
   standing, silently, with a green summary either way.** The flag is documented as "install skill
   globally (user-level) **instead of project-level**"; omitted, the CLI resolves project-level in a
   project and global outside one. Run from inside a repo it therefore writes `.agents/skills/`, a
   `.claude/skills` symlink and `skills-lock.json` into that working tree, while the user-scope copy
   you meant to update stays stale. Worst inside a skills repo itself: it deposits a consumer copy
   of a skill that repo authors, plus a harness-specific directory a vendor-neutral repo may refuse
   on principle, and none of the three is gitignored, so the next `git add` sweeps them in.

   **Standing somewhere else is not the fix; the flag is.** `skills-lock.json` is a _project_
   artifact — `skills experimental_install` restores from it — so a scope-by-cwd run still drops one
   wherever you ran it, listing only the skills that invocation touched. Confirmed 2026-08-30, both
   halves in one session: the first run, from the repo, installed into the repo and updated nothing
   global; the second, from `$HOME`, installed correctly and left a `~/skills-lock.json` naming one
   of the machine's ten skills, which reads as a manifest and is not one. Pass `-g` and the answer
   stops depending on cwd. Check `git status` afterwards if the session's cwd was a repo.]

7. **Verify, don't assume.** The installer's record lists what it installed (`skills ls -g --json`
   for the CLI, with the agents that can see each). **If the skill ships a `scripts/` directory, run
   one of its documented commands from the installed path** — the listing says a skill is installed,
   not that its files arrived. Confirmed live 2026-08-29: a skill whose `SKILL.md` (and a rule
   deployed into the always-loaded instructions file) told every session to run
   `python3 ~/.agents/skills/<name>/scripts/<file>` was installed from a commit that predated
   `scripts/`, so the documented path did not exist on the machine while both documents insisted it
   did. Nothing failed until something ran it.

   **To check that a change arrived, diff the installed copy against the checkout — never grep it
   for the sentence you added.** `diff -r ~/.agents/skills/<name> skills/<name>` prints nothing when
   they match. A phrase grep answers a different question: a markdown formatter reflows prose, `rg`
   matches lines, and a sentence wrapped mid-phrase returns nothing, which reads as a failed deploy.
   Confirmed 2026-09-27: `rg -c 'move state that lives outside'` against a freshly installed
   `SKILL.md` found nothing while the rule sat there, wrapped between `state` and `that`.

   [PITFALL: **That listing is not sufficient evidence on its own — check what Claude Code will
   actually read.** Claude Code reads `~/.claude/skills/`, never `~/.agents/skills/`, so the
   installed skill must appear there as `~/.claude/skills/<name>`: the CLI puts a link into the hub
   there, and an installer that copies (APM) a second real copy, so compare both. From the CLI, a
   plain directory there means it was installed for Claude Code alone and every other agent lacks
   it. Nothing there means Claude Code gets nothing while every report looks healthy. Re-run the
   install with both agents named. **Never replace `~/.claude/skills/` with one link to the whole
   hub**: Claude Code keeps skills synced from a claude.ai account in `~/.claude/skills/synced/`,
   which would then land in the directory every other agent reads.]

8. **Reload, when the change is meant to take effect in the session that made it.** A re-install
   fixes the file on disk; the copy the running session loaded at start is still the old one, so a
   session that edits a skill and then follows it is following what it replaced. In Claude Code,
   `/reload-skills`, then invoke the skill again to pick the new body up. In GitHub Copilot CLI, use
   `/skills` to reload it. Confirmed 2026-09-01: a session rewrote a step of `session-harvest`,
   pushed, re-installed, verified the installed copy matched the checkout, and still held the
   superseded wording until the user supplied the reload. Say which of push, re-install and reload
   is outstanding rather than reporting "re-installed" as though the loop were closed. Moved here
   from `session-harvest` 2026-09-13, which reports install state and no longer carries this
   sequence.

**An agent other than Claude Code reads `~/.agents/skills/` itself** (seen 2026-12-27 on Windows in
Codex 0.179.0, Copilot CLI 1.0.129 and Antigravity CLI 1.6.4, each of which opened a skill from it
on a request that did not name one). **Codex gives its model the names alone unless
`features.omit_skill_descriptions` is `false`**, and with that default it did not open the skill the
others did. Before blaming a description for not triggering in another agent, ask that agent what it
was given.

**Renaming or deleting a skill needs a second step.** Installing is additive: the CLI adds and
updates what the source publishes and never removes what it no longer does, so a renamed skill stays
installed under its old name indefinitely, alongside the new one. Measured 2026-08-28 renaming one
skill — a reinstall of the whole repo reported eleven skills for ten sources, and the stale one was
still loadable, with its old description still competing for triggers. That is worse than clutter:
the duplicate is precisely the trigger contention the section below says to design against. After a
rename or deletion, run `skills remove -g --skill <old-name> -y` and re-check the count.

**And when a rename moves state that lives _outside_ the skill directory, move that state after the
install, never before.** A config directory, an environment variable name, an installed path cited
in an always-loaded instructions file — each is named by the skill and not contained in it, so
renaming one splits the change into two events with an interval between them. During that interval
the code running on the machine is the **old installed copy**, which knows only the old location,
while the state has already moved to the new one. Every other session on the machine is pointed at
that copy by the very instructions file that names it, and none of them has a reason to look.

[PITFALL: **a compatibility fallback shipped with the rename cannot close this, and reads as though
it does.** Confirmed 2026-09-27, renaming `plan-docs` to `plan-conveyor`: the rename moved
`~/.config/plan-docs/` to `~/.config/plan-conveyor/` and shipped a fallback reading the pre-rename
path, in two scripts, with four tests — then moved the directory **thirty minutes before the push**.
A parallel session in another repo hit the gap ten minutes in. The fallback lives in the new code,
so it protects the upgrade; the failure is the mirror image, old code looking for state that has
already moved, and no amount of care inside the repo reaches it. The renaming session even verified
the right invariant in the wrong direction — the same 61 private terms through the fallback and
after the move — a check that would have passed identically while the damage was happening.]

**Verify the failure mode before assuming the gap is loud.** The same instance is the argument: an
unconfigured `plans.py new --for <repo>` did not error, it **succeeded** and filed into the
sensitive store, because with no config every root defaults to non-shareable. That one call refuses
since 2026-09-28; the next rename will move state some other quiet path reads. A path that errors is
a session stopping; a path that writes to the wrong place is a session continuing with a plausible
result. So the order is push → install → move the state, and the check afterwards is that the state
is readable from the **installed** copy, not from the checkout.

**Iterating without a push per edit.** The CLI accepts a local path as a first-class source, so
`skills add ../my-skills --skill <name>` installs the working tree as-is. Use it while drafting;
push before treating the change as done, or the next install from the remote silently reverts it.

Installs are copies in both directions — there is no mode where an agent live-reloads from your
checkout. Whatever the loop, an edit takes effect only after an install.

## Publishing a skill repo

Put skills at `skills/<name>/SKILL.md` in a public repo. No manifest, no marketplace entry, no
vendor directory — the CLI discovers skills up to three levels deep in the standard locations, and
anyone can then install them:

```shell
npx skills add <owner>/<repo> --global
```

A skill that documents a repo's _own_ interface is authored in that repo under `skills/<name>/`, the
same layout as a skills repo, and installed per clone with
`npx skills add ./skills --agent universal claude-code --skill '*' --yes` (repo-tasks'
`dev-env.setup` runs it as `agents.install-skills`; `--yes` passes over no rating here, since a
local path is not audited). The install targets — `.agents/skills/`, `.claude/skills/` and
`skills-lock.json` — are gitignored, so nothing installed is ever committed, no symlink is committed
(a Windows checkout without Developer Mode turns one into a text file), and a developer can try
another skill in the project with a plain `skills add` without changing anything git tracks. A
cross-project convention skill belongs in a dedicated skills repo instead. Both are installed by the
same CLI.

**Such a skill drifts from its tool as soon as the two are installed from different versions.** Let
it name a few entry points and send the reader to the tool's own `--help`, or generate it from the
command tree and let CI fail on a difference. Written by hand, it gets a test that every command it
names exists. Where the tool is pinned, pin the skill to the same release, `<owner>/<repo>#<tag>`:
`skills update` keeps the ref it was installed with (read in its source, 2026-12-27).

## The name is a primary key, and nothing warns you

Pick a name however you like — but **check it is free before you adopt it**, because the name is an
identifier first and a label second, and every mechanism that uses it fails silently.

```shell
python3 <path>/names.py check <candidate>     # before adopting it
python3 <path>/names.py audit --mine <you>    # every skill you already have
python3 <path>/names.py audit --offline       # local duplicates only, no network
```

Exit 0 clean, 1 a collision, **3 indeterminate** — an unreachable registry is reported as unknown
and never as clean, because a check that silently passes when it could not run is worse than no
check.

What the script is defending against, each verified in the installer's own source:

- **A duplicate name is dropped without a message.** `vercel-labs/skills` skips a skill whose name
  it has already seen — first-seen-wins by traversal order. Installing somebody else's repo can
  therefore remove one of yours from the listing, and nothing anywhere says so.
- **The lockfile is keyed by name**, so a rename does not read as a move. It reads as a **delete**,
  and the new name reads as a skill nobody installed.
- **Names are normalized before comparison** — case folded, whitespace and underscores mapped to
  hyphens — so `My Skill`, `my_skill` and `my-skill` are one identity, not three.
- **Skills have no escape hatch, and plugins do.** Anthropic shipped both a `displayName` and a live
  `renames` map for plugins precisely because a slug change breaks installs; the skill format has
  neither, so the name is identifier and label at once.

Measured 2026-09-12 against the public index: **five of this corpus's fifteen names were already
published by other repos** — `skill-authoring-taudelta` by six of them, including two vendor repos.
None of that is visible from the authoring side, and all five predate the check.

[PITFALL: **a local collision is always _across scopes_, and a source checkout is not a scope.** Two
rival skills cannot share one hub — the second overwrites the first — so the real clash is the user
hub against a project's own `.agents/skills`, where the spec says the project wins and a warning is
expected. Auditing a source `skills/` alongside the hub instead reports every skill whose source is
merely ahead of its install, which is what authoring looks like every day. Confirmed while writing
this section: editing this file made the check flag `skill-authoring-taudelta` against its own
installed copy. So the default roots are the loader's scopes, `--root skills` is the deliberate
authoring call, and a digest decides whether two copies are the same file or two different ones.]

**Renaming a published skill is a breaking change.** It strands every existing install, and the old
slug stays in the public index forever: this repo renamed one skill and the pre-rename slug is still
listed, with its own install count, beside the live one. Treat a rename as a deprecation, not an
edit — and prefer getting the name right while nobody has it.

**There is no style convention to follow, and that is a finding rather than a gap.** The
specification's authoring pages carry none; no published eval varies skill names; the documented
selection procedure is description-only. The one community rule that exists — prefer verbs and
gerunds — is contradicted by the corpus roughly six to one, which is noun-led. So spend the effort
on the description, which selection actually uses, and spend on the name only the two seconds this
check costs.

[`references/naming.md`](references/naming.md) has the corpus (1,043 skills, 40 repos), what the
spec requires and how little of it binds, the one harness that renders names with no descriptions at
all under budget pressure, and the adjacent ecosystems whose naming rules do and do not transfer.

## Cut a skill by responsibility, with triggers that don't contend

Before writing a new skill, settle two things — the same decision seen from the authoring side and
the retrieval side:

- **One clear responsibility.** Not a theme, not a bundle of things that happen to be needed
  together. A skill covering two responsibilities has to describe both in one `description`, which
  is the field selection actually matches on, so the dilution is paid on every prompt.
- **Trigger conditions that don't contend with any other installed skill's.** Non-contention is a
  requirement, not a nice-to-have. A description that wins against a prompt meant for a sibling
  skill is a defect even when its own cases pass — the failure is invisible, because the wrong skill
  loading looks exactly like the right one loading.

When a new skill's trigger overlaps an existing one, the fix is redrawing the boundary between them,
not wording the description more carefully. Worked example: this skill and `mcp-server-shipping`
were one skill until 2026-08-28, described as "developing or distributing an MCP server or skill
repo" — two responsibilities in one description, and any prompt about editing a skill had to beat a
description half-about MCP servers. Split on the responsibility, and each description got shorter
and sharper.

Write the `description` from the **request side**: the words someone would actually type, not the
topic's own vocabulary. A description built from internal jargon is a structural under-trigger, not
bad luck — a real measured case is a testing-conventions skill whose description said
`test structure (DAMP vs DRY, fixture scope)`, the skill's own words about itself, and so failed to
trigger on "write tests", "pytest", "fixtures", "parametrize".

**Request-side means the words for the _problem_, not for the tool that solves it** — the sharper
version of the same rule, and the one a careful author still gets wrong. Measured 2026-08-31: a
skill whose description named `tasks.py`, `inv` and "namespace" fired on every request using those
words and selected **nothing at all**, three runs of three, for "our automation scripts have grown
messy and inconsistent, where do I start cleaning them up?" — the way the problem is actually felt.
It did not lose to a competitor; it lost to silence, which no contention check can see.

**Don't settle any of this by reading. Measure it with `skill-fitness`**, which owns the mechanics
this section only states:

```shell
python3 <skill-fitness>/scripts/fitness.py overlap        # ranked pairs, and directional shadowing
python3 <skill-fitness>/scripts/trigger.py run <cases>    # which skill a real request actually selects
python3 <skill-fitness>/scripts/trigger.py candidate ...  # score a proposed description before adopting it
python3 <skill-fitness>/scripts/trigger.py split ...      # how requests distribute across a proposed split
```

Two results from that tool change how this section should be applied. Its static overlap flag is a
hypothesis generator and **not a verdict** — its one testable prediction was refuted by the live
run, so a redrawn boundary should be justified by `trigger.py`, not by an overlap score. And a
candidate description's score is an **estimate that errs in both directions**: a proposal is
registered as a command file and a real skill is not, so a wording that improves without reaching a
clean pass is still worth adopting — but **the `run` after it ships is the figure, not a
formality.** Called a lower bound here until 2026-09-01, when a skill measured 12/12 as a candidate
and 11/12 once installed, on the same cases.

Corollary when a finding needs a home: prefer extending the skill that already owns the topic over
adding a new one. Skill count is itself a context tax, and each added description is one more thing
for selection to confuse.

## When it should not be a skill at all

A skill loads conditionally, on a trigger. If the behaviour has to apply **unconditionally, in every
session, across every agent tool**, it belongs in `AGENTS.md`, not in a skill — the always-loaded
instructions file is read by every harness with no trigger to miss.

Confirmed by a reversal worth remembering: a terse-communication-style skill was installed, then
also copied into `AGENTS.md` for cross-tool always-on reach. Once both existed the skill was
redundant, and its only remaining distinguishing feature (switchable intensity levels) was more
complexity than the behaviour warranted. The skill was uninstalled and only the `AGENTS.md` copy
kept, trimmed to one always-on mode.

The inverse test is the useful one: a rule whose miss is **silent and expensive** wants the
always-loaded file; a rule with a sharp trigger whose miss is **cheap and recoverable** wants a
skill.

## What goes in the body, and what goes in `references/`

The body is what an agent must follow. Everything else — prior art, measurements, rejected
alternatives, the story behind a rule — goes in `references/`, loaded only when needed.

- Cite evidence with a date when a rule came from something that actually happened ("Confirmed live
  2026-08-23: …"). A rule with a story attached survives review; a bare assertion gets softened by
  the next editor who disagrees with it.
- When a rule is observed being missed in practice, **strengthen its language rather than lengthen
  its explanation.** A longer justification does not raise adherence; a sharper imperative does.
- Keep machine-specific facts out, or declare them. A rule that depends on one machine's setup — a
  particular dotfile, a locally-installed task runner, a repo that exists on one box — either states
  that dependency plainly or does not belong in a published skill.
- **Pilot a rule before shipping it, and expect the pilot to _sharpen_ it, not merely pass or fail
  it.** The familiar reason to try a convention on one real repo first is to catch rules that are
  noise or footguns. The more valuable outcome is a rule that comes back decidable. Confirmed
  2026-09-01: the stated position going in was that `NamedTuple` is "very cheap and increases
  readability tremendously"; applying it to one 3,200-line module produced a rule that is neither
  yes nor no — a bare tuple becoming a `NamedTuple` is an upgrade, a frozen dataclass becoming one
  is a downgrade, because the benefit and the hazard are the same property seen from two sides. No
  amount of reading would have produced that, and the version that shipped is a test an author can
  apply rather than a preference. So a pilot that only confirms what you already believed is a pilot
  worth being suspicious of.

## Anything the skill can derive deterministically goes in a script, not in prose

**If a competent script could produce the answer, the skill ships that script and the body says
which flag to run.** A `SKILL.md` is instructions for a model that re-reads them from scratch every
time, so a paragraph explaining how to spell a command is a rule that has to be followed correctly
on every single run, while a script is followed once and then only invoked. The cost of getting it
wrong is not evenly spread either: prose fails silently and plausibly — a wrong branch name, a
dropped flag, a filter that eats an exit code — and the output still looks like an answer.

This is sharpest for the interfaces with real syntax: **a CLI's flags and subcommands, an HTTP API's
request and response shape, a SQL query, a JSON traversal, a parser over some tool's output.** Those
are deterministic, they are non-trivial, and a model gains nothing by re-deriving them. Anything
multi-step is the same case one level up: "run this, read that, then run this other thing depending
on what it said" is a program, and writing it as prose asks the agent to be the interpreter.

The measured case, 2026-09-02: `session-harvest` was 967 lines of prose whose mechanical half was
re-derived per run — 24,429 Bash calls across 1,134 transcripts on this machine included 568
plans-store status calls, 498 hand-written ahead-counts and 164 bespoke Python heredocs over a
transcript, no two alike. Six of its rules existed because a specific mistake kept recurring, each
had already been sharpened as prose, and each recurred anyway. They stopped recurring when they
became code: not because the wording improved, but because there was no longer a wording to follow.

**What legitimately stays in prose**, so this doesn't read as "no commands in a `SKILL.md`":

- a fixed literal a reader runs once, with no parts assembled from context
  (`npx skills add <owner>/<repo> --global`);
- a single call into the skill's own script — that _is_ the delegation, placeholders and all;
- a one-off emergency procedure nobody runs twice a year (a history purge), where the script would
  be read less often than the prose;
- the command that names the consuming repo's own tooling, which a portable script must not
  hard-code — a skill cannot know whether a repo's gate is `inv quality.precommit` or something
  else, so it says "run the repo's gate" and stops there.

**Audit it rather than trusting it, because this is exactly what drifts.** A skill improves one
sentence at a time, and each added command line looks harmless.
`python3 <skill-fitness>/scripts/fitness.py derivable` splits every fenced command in a corpus into
delegated, derivable and fixed, tags what kind of derivation each one is, and diffs against a saved
baseline — a rise in a skill's derivable count is the finding. Save a baseline when a skill is in
good shape; compare after a run of edits.

## A script in `scripts/` declares its own dependencies, or has none

**Standard library only is the default, and it is not a limitation to apologise for.** A skill is
installed by copying files; nothing runs an install step afterwards, so a script that needs anything
resolved before it runs is a script that does not work for whoever installed the skill.

1. **Stdlib only.** `python3 <skill>/scripts/foo.py` works on any machine with Python, with zero
   declaration and zero resolution. Two real tools in this repo are built this way —
   `plan-conveyor/scripts/plans.py` and `session-bash-audit/scripts/audit.py`, the latter parsing
   every `~/.claude/projects/*.jsonl` — Claude Code's own transcript store, so that one reads
   nothing on another harness — on `argparse`/`json`/`re`/`dataclasses`/`pathlib` alone. Simple YAML
   frontmatter does not justify PyYAML.
2. **PEP 723 + `uv run`** once a dependency is genuinely necessary, or once a skill's code has grown
   to where hand-rolled stand-ins for libraries are a maintenance cost of their own —
   research-library moved on 2026-12-10, at about 7,500 lines across three scripts. A `# /// script`
   TOML block inline in the file keeps it single-file. The skill then commits to it whole: every
   script gets a block (an empty `dependencies = []` included, because `uv run` on a script
   **without** one runs it in whatever project the reader is standing in), every command in the
   skill is spelled `uv run <path>`, `compatibility:` names uv, and a script that declares a
   dependency ships `<script>.lock` from `uv lock --script`, so `skills update` moves the code and
   the versions it was tested with together. Import the third-party module inside the command that
   needs it, so a bare `python3` still runs the rest. `tests/unit/test_script_floor.py` gates all of
   it. Measured on the day: about 0.35 s per call once uv's cache is warm, and about 4 s and the
   network on the first.
3. **A venv, a `requirements.txt` or a `pyproject.toml` inside a skill — no.** It makes the skill
   un-runnable until someone performs an install step the `skills` CLI does not perform.

Reference a script by **path relative to the skill directory root**, which is what makes it work
identically for everyone who installed the skill.

**Whatever it is written in, a script here is run by an agent, not by a person at a terminal**: no
interactive prompts (an agent's shell is non-interactive and a TTY prompt hangs forever), a real
`--help` because that is how an agent learns the interface, structured output on stdout with
diagnostics on stderr, documented exit codes, and bounded output because harnesses truncate.

## A skill's output is for whoever ran it

**Before your skill prints a finding, ask who can act on it.** If the answer is somebody else — the
skill's author, another repo's session, a machine the runner does not own — the skill either routes
the finding to where it can be acted on, or does not print it by default. A report of things the
reader cannot change is not information; it is a cost they pay on every run, and what it teaches is
to stop reading the output.

The three shapes this takes, in the order they are worth checking:

| the finding's remedy belongs to | what the skill does                                        |
| ------------------------------- | ---------------------------------------------------------- |
| the person who ran it           | print it                                                   |
| a different repo or session     | **route** it — file it where it can be acted on            |
| the skill's own author          | **opt-in** — behind a named subcommand, never in a default |

[PITFALL: **your own machine cannot show this bug, which is why it needs checking rather than
noticing.** On an author's machine the install hub and the source checkout hold the same names, so a
report about "installed skills" is also a report about files that author can edit, and it looks
correct. It is wrong on every machine where the two differ — that is, all of them but one. Confirmed
2026-09-02: an audit run the way a stranger would type it returned **34 findings, none of which the
reader could act on**, naming neither of their two real routes. Reproduce under a fake `HOME` before
believing a report is reader-safe.]

**Say which population a measurement describes.** A count is a statement about a specific set of
files, and a tool can usually be pointed at several that disagree — a working tree, what is
published, what is installed. Measured on one machine 2026-09-03, with a clean tree and nothing
unusual happening, all three differed. Print the corpus in the header, and remember that a fix which
is committed and not pushed is fixed for nobody.

## Where a skill may put things, and what it may assume about the machine

**No script hard-codes a local path, least of all one from the author's development environment.**
Not even as a guarded last-resort fallback: those are the ones that survive review, because they
only ever help one machine and are invisible everywhere else — right up until someone else's
directory happens to match. Asking (`--checkout <path>`, an error naming the flag) is the honest
failure.

Six destinations, each with one meaning, keyed by the **skill's own `name`**, **with the same layout
on every OS** — `~` is `Path.home()`, which is `%USERPROFILE%` on Windows:

| destination                                   | what belongs there                                   |
| --------------------------------------------- | ---------------------------------------------------- |
| `$HOME/<name>`                                | the user's own material: browsable, often a git repo |
| `$XDG_CONFIG_HOME` → `~/.config/<skill>/`     | configuration a human edits                          |
| `$XDG_STATE_HOME` → `~/.local/state/<skill>/` | history, stats, baselines, last-run records          |
| `$XDG_DATA_HOME` → `~/.local/share/<skill>/`  | data the tool needs and cannot regenerate            |
| `$XDG_CACHE_HOME` → `~/.cache/<skill>/`       | regenerable, safe to delete at any moment            |
| `tempfile.mkdtemp()`                          | transient work — never a fixed `/tmp/<name>`         |

**One layout everywhere, not the platform's own convention.** Decided by the user 2026-11-08: backup
and restore is one procedure across machines only when every skill's config and state sit in the
same place on all of them, and that beat Windows' roaming/local split, which was this table's
Windows column until then. Three lines per script, duplicated — `platformdirs` would reintroduce the
per-platform split and cannot be taken anyway, because these scripts run under a bare `python3` with
nothing installed and a `--global` skill install runs no install step at all.

**A script that shipped before 2026-11-08 looks at the old Windows location first while the new one
is empty** — `%APPDATA%\<skill>\` for config, `%LOCALAPPDATA%\<skill>\` for state — uses it while it
holds the only copy, and prints a one-line notice naming the move. Reading past it would answer with
nothing, which reads as a machine where nothing was ever saved. A skill written after that date has
no old location and needs no fallback.

Confirmed 2026-12-12: `research-library`'s `roots.toml`, added a month after that decision, still
defaulted to `%APPDATA%` on Windows, because the skill was written without this one loaded. The
user's reply: "all of our configs should follow xdg conventions, regardless of os". It moved, with a
`roots migrate` command that copies the old files and deletes nothing, and
`tests/unit/test_locations.py` now fails when a script names a platform directory it has not been
declared a legacy fallback for.

The axis is **the user's material or the tool's bookkeeping**. Material a human opens, greps and
version-controls belongs in a visible `$HOME` directory — XDG's base directories are for what an
_application_ manages, which is why the companion user-dirs spec exists at all; nobody puts
`~/Documents` under `~/.local/share`. The concrete test: **would a human ever `cd` here?** If yes it
is not bookkeeping, and a git working tree never goes under an XDG base directory.

Four rules that follow, each cheap and each learned the hard way:

- **Resolve in one order, everywhere**: explicit argument → the skill's own environment variable →
  `$XDG_*` → default. And an XDG destination needs **no new variable** — it inherits one the user
  already controls, so using it removes a setting rather than adding one.
- **Never write inside your own installed directory.** It is the artefact a re-install replaces.
  Confirmed 2026-09-03: a skill told readers to save their baseline into
  `~/.agents/skills/<name>/references/baselines/`, so the one piece of genuinely per-machine state
  it asked anyone to keep was kept in the one place designed to be overwritten.
- **Another tool's directory is read-only, always** — and when it is absent, report **unavailable**
  rather than zeros, or a machine that has never run that tool reads as a machine where nothing ever
  happened.
- **Set `0700` at creation when the content is private, and do not check it afterwards.** Passing
  the mode is free: a umask can only narrow it, Windows ignores it, so there is no branch and no
  capability test. Set it on the root, since `parents=True` does not apply it to intermediates and a
  `0700` root blocks traversal to everything beneath. **Checking it is not free** — on Windows
  `st_mode` is synthesised from file attributes, so a directory reads as world-accessible and the
  warning fires on a concept that does not exist there, with a remedy the reader cannot run. A free
  default is worth keeping; a warning nobody can act on is the thing this file spends most of its
  words against.

**Skills cannot depend on each other.** They install individually, and the installer's record
(`~/.agents/.skill-lock.json` for the CLI, `~/.apm/apm.lock.yaml` for APM) holds each one's source
and nothing about what it needs — so importing a sibling means hard-coding the hub path this section
forbids, across an unversioned boundary, with behaviour that changes depending on what else the
reader happens to have installed. Share a **location** as configuration both read (an environment
variable, a config file); duplicate ten lines of resolver rather than depending on anything; and
where one skill genuinely should invoke another, let the **agent** do it and say out loud when it
skipped because the sibling was not installed.

## Say what the skill reads, runs and writes — and scrutinise every write

**A skill that ships a script, or tells its reader to run a command that writes outside the
session's repo, carries a section headed `## What this skill reads, runs and writes`**, with four
lines: **Reads**, **Runs**, **Writes**, **Network** — the last two even when the answer is
"nothing", because "writes nothing" is the most useful line in the file for a reader deciding
whether to trust it. Name what it mutates by **kind** (the session repo's `plans/`, a store, a
config it owns), not by a path list that drifts, and say which subcommands write and which do not.
Put the environment half — the product, the tools it shells out to, network access — in the
`compatibility` frontmatter field, which is where a reader looks first. A pure convention skill
carries neither.

**It is a disclosure, not a permission manifest, and the word matters.** Nothing checks that it is
true and nothing can; a statement a skill makes about itself is not a control. MCP's own annotations
carry the caveat that clients must treat them as untrusted, and it applies here unchanged. The
disclosure's value is that it is checkable by hand against the code — a sceptical reader can confirm
"no network client" with one grep — and a layout test can gate that it exists and has its `Writes`
line, which is all a test can honestly gate.

**Scrutinise each write by what recovers it, not by whether it is allowed.** Nobody is granting
permission, so "allowed" is the wrong question; recoverability is the one that separates "dangerous
even without bad intentions" from routine. A write inside a git repo has a diff, a revert and a
history. A write to an unversioned file outside every repository has none, and that is the one to
justify in the disclosure or drop. Four writes are routine under that test, and every one is
declared rather than assumed:

1. **Its own config, through its own command** (`plan-conveyor`' `config set` over
   `~/.config/plan-conveyor/config.toml`) — never a hand edit the skill tells the reader to make.
2. **The destination its declared purpose names** (`research-library` cloning into `$RESEARCH_HOME`,
   a scaffolder stamping a new repo) — stated as a criterion rather than a list, because the second
   instance was found by looking.
3. **The plans stores**, both tiers, through `plan-conveyor` — with that skill's own condition, that
   a dirty store gets a new file rather than an edit to one another session may be holding.
4. **The session's own repo.** Everything else — another repo's tree, a deployed instructions file,
   an installed skill copy — is out, and `session-harvest` states the set once at the top of its
   procedure as the worked example.

The rule is about file writes and commits. Non-file side effects — killing an orphaned process,
pruning a cache — are governed by the skill that proposes them, and are proposed, not done.

## Auditing a corpus before it ships, and after a run of edits

The loop that took this corpus from thirty-four reader-unactionable findings to zero, 2026-09-02 to
2026-09-05, generalises. Run it on the working tree before publishing, and again after any run of
edits to a `SKILL.md`; every step is a `skill-fitness` command, so nothing here is re-derived:

1. **`portability`** — every bare reference is one of four things, and the fix is chosen per
   finding, never by rewording in bulk: **declare** it ("on this author's machine", naming the
   harness that owns a location, a dated measurement quoting what a machine had); **generalise** it
   (the repo's own gate, `<owner>/<repo>`, a detected path instead of a named one); **make it an
   example** ("the worked examples name the author's servers — substitute your own"); or **delete**
   it, which is the only fix for a script hit, since code cannot declare. A description cannot carry
   a declaration, so it inherits one from the body — write the sentence there.
2. **Reproduce as a reader before believing it.** Your own machine cannot show reader-facing bugs,
   because the hub and the checkout hold the same names there. A fake `HOME` with two of your skills
   installed is the test, and this repo's `tests/unit/test_audience.py` is what it looks like as a
   permanent gate.
3. **`derivable --compare <baseline>`** — a rise in a skill's derivable count is the finding; read
   the samples, since the legitimate residue (an external CLI's own one-liner, the consuming repo's
   own gate) prints alongside the drift.
4. **`--ref origin/main`** before saying anything is fixed for readers. A fix that is committed and
   not pushed is fixed for nobody, and the header line says which population a number describes.
5. **Retire the plan** that drove the edits with its `## Migrated to` naming the sections above, so
   the next audit starts from the rules and not from the story.

What stays judgement, and is not in the loop because a script would get it wrong: which of the four
fixes a finding wants, whether a description's trigger vocabulary may be trimmed (measure with
`trigger.py` first), and whether a disclosure is true.

## Convention skills should self-update on friction

A skill that encodes a convention (rather than performing a one-shot task) should improve itself
from real usage instead of only being read and followed. The default pattern: when using it produces
a genuinely ambiguous call its own rules don't resolve, or the user corrects a decision it made, ask
rather than guessing — then fold the resolution back into the source as a small additive edit and
redeploy it through the sequence above. `session-harvest`'s "On friction, ask" and "Self-update
mechanics" sections are the worked example to copy.

## A skill's follow-up checks are procedures it runs, not chores it hands back

When a skill's own research ends in "re-measure after a week", "verify X live", "compare against the
baseline", that list is the skill's job, not the user's: encode each item as something the skill
executes on the next invocation — a script flag with pass/fail output (`--compare <baseline>` with
per-expectation verdicts), a stored baseline the skill diffs against, a printed probe plan with
expected outcomes the agent walks through. What genuinely cannot be automated (a human watching for
a permission prompt) is reduced to one yes/no question, not left as a numbered to-do. Stated by the
user 2026-08-24 about a skill whose first version closed with a manual "open / to re-measure" list:
"i don't want to do this manually, the skill should do this for me." `session-bash-audit`'s Measure
/ Compare / Probe split is the pattern.

## Full rationale

[`references/rationale.md`](references/rationale.md) — why self-updating generalizes rather than
being one skill's quirk, and why a skill about shipping skills must describe the portable mechanism
rather than its author's automation.
