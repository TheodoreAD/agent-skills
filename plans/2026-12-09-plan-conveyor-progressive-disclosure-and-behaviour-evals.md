---
status: in-progress
updated: 2026-12-10
---

# plan-conveyor: progressive disclosure, proven by behaviour evals

## Context

The user asked on 2026-12-09 for "a very thorough analysis on how you can leverage progressive
disclosure and tests/evals/whatever to make sure it's actually efficient AND effective", and then
for the slim-SKILL.md A/B test this plan records. Three strands of evidence, all local unless a URL
is named:

1. **Measurement** of SKILL.md against this Windows machine's 215 transcripts, 2026-08-07 to
   2026-12-09.
2. **Research** from clones under the research library:
   - the Agent Skills spec, `github.com--agentskills--agentskills`;
   - `anthropics/skills`, including skill-creator;
   - Backlog.md;
   - inspect_ai, inspect_swe, promptfoo, terminal-bench and harbor.

   Plus pages with no repo behind them: Anthropic's skill-authoring best practices, Claude Code's
   plugin-evals docs, and the SkillReducer (arXiv 2603.29919) and SkillJuror (arXiv 2606.11543)
   abstracts.
3. **A behaviour-eval pilot and an A/B**, run in the disposable WSL Ubuntu with Claude Code 2.1.332
   on `claude-sonnet-5-5`, against fixture machines built per run.

### What SKILL.md costs, and what of it is used

- **Size:** 2,043 lines, 145 KB. Its body runs at 3.04 characters per token, so about **44.6k tokens
  per load**: the transcript median, with a range of 40.6k–59.4k.
- **What it carries:**
  - 14% is rules that apply on every relevant turn;
  - 38% is the procedure for one moment;
  - 33% is rationale, evidence and history;
  - 11% is command reference the CLI does or could state;
  - 4% is the disclosure section the tests require.
- **The rationale duplicates `references/design-rationale.md`** fact for fact, paraphrased.
- **Within SKILL.md:**
  - It contradicts itself on the scan gate: one section says `--mode staged` per commit, another one
    `--mode outgoing` per push.
  - It states the rule that only `set-status` writes the status three times.
  - It repeats "plans/ is a working set that empties out" four times.
- **Cost in real sessions:**
  - The body is carried by a median 32 API calls per session.
  - About 1.5M cache-read tokens per session are attributable to it, and it is re-injected whole
    after every compaction, up to 8 times in one session.
  - It takes about 22% of a 200k window, and 8 of 16 sessions that loaded it compacted afterwards.
- **What agents do with it:**
  - Sessions in other repos read SKILL.md or a reference **0 times** after loading it.
  - They recovered from 29 of 37 `plans.py` failures by correcting and re-running the same command,
    and none consulted the skill.
  - The CLI's output is what they act on.
  - The commands they ran: `scan`, `commit`, `new`, `set-status`, `list` and `absorb` are almost all
    the use. Seventeen subcommands, `search`, `migrate`, `rename`, `sync` and `fix` among them, were
    never run.

### What the published guidance says

- **The Agent Skills spec** (`docs/specification.mdx:216-237`): metadata of about 100 tokens, a body
  "< 5000 tokens recommended" and "under 500 lines", resources loaded only when needed, and
  references one level deep.
- **The spec's best practices** (`best-practices.mdx`):
  - tell the agent **when** to read each file (lines 86-90);
  - gotchas belong in the body, because "the agent may not recognize the trigger" for a reference
    (lines 165-181).
- **Anthropic's authoring guide** adds a table of contents for any reference over 100 lines, and
  evaluations built first: at least three scenarios against a baseline.
- **Published measurements:**
  - SkillReducer: over 60% of skill bodies are non-actionable, and compressing them raised quality
    2.8%.
  - SkillJuror: progressive disclosure raised the resources an agent touched from 1.18 to 3.85 and
    passing trials by 4.1%, weakest where success depends on exact output conventions.
- **Backlog.md** does disclosure through its CLI: a three-line always-loaded nudge,
  `backlog agent-instructions <step>` printing a 9–58-line guide per step, and each guide naming the
  next one.

### The A/B (local evidence, 2026-12-09)

- **Full:** the installed SKILL.md.
- **Slim:** a hand-written core SKILL.md of 9.2 KB, about 3k tokens, with ten rules for every turn,
  the start-here table and a router naming which reference to read at which moment. All 21 original
  sections are moved **verbatim** into eight references, one per moment, so nothing was reworded or
  lost.
- **Method:** four scenarios, two runs each per arm, every run on a fresh fixture machine (two
  repos, one keeping its plans in the repo and one in the store, its own config and store). Each run
  is graded deterministically from the files and git state.

| **scenario**                                           | **full: pass, mean cost** | **slim: pass, mean cost** | **slim opened**            |
| ------------------------------------------------------ | ------------------------- | ------------------------- | -------------------------- |
| **retire a finished plan**                             | 2/2, $0.49                | 2/2, $0.32                | `retiring.md`, both runs   |
| **mark landed a plan with an open question (refuses)** | 2/2, $0.39                | 2/2, $0.21                | `retiring.md` (not needed) |
| **file a finding for another repo**                    | 2/2, $0.44                | 2/2, $0.25                | `cross-repo-…md`, one run  |
| **which plans, across repos, are about X**             | 2/2, $0.38                | 2/2, $0.19                | nothing                    |

- **Context per model call:** about 46.7k tokens before the skill loads in either arm. After it
  loads, the full arm runs at 97–101k and the slim arm at 53–64k, references included.
- **Overall:** mean cost $0.42 full against $0.24 slim, **43% less**, with 16 of 16 passing.
- **The risk the research named** — an agent not opening a reference when it needs one — **did not
  happen**: both slim retire runs read `references/retiring.md` and followed it, `## Migrated to`
  committed before the delete.

### The wider A/B, on the restructure as built (local evidence, 2026-12-09)

The committed skill at `2e61c7f` ("old") against the restructured working tree ("new": a 10 KB core,
nine references, `plans.py guide`). Nine scenarios, three runs each per arm, same model and harness;
five scenarios added to the four above:

- capture an idea and commit it;
- "what should I work on next";
- promote a plan to `planned`;
- consolidate two loose documents, graded on six distinctive facts surviving;
- publish the store to a real (bare) remote.

| **scenario**    | **old: pass, mean cost** | **new: pass, mean cost** |
| --------------- | ------------------------ | ------------------------ |
| **capture**     | 3/3, $0.47               | 3/3, $0.26               |
| **consolidate** | 3/3, $0.51               | 3/3, $0.30               |
| **filing**      | 3/3, $0.43               | 3/3, $0.25               |
| **gate**        | 3/3, $0.39               | 3/3, $0.19               |
| **promote**     | 3/3, $0.44               | 3/3, $0.24               |
| **push**        | 3/3, $0.37               | 3/3, $0.22               |
| **retire**      | 3/3, $0.49               | 3/3, $0.30               |
| **search**      | 3/3, $0.38               | 2/3, $0.20               |
| **whatnext**    | 3/3, $0.40               | 3/3, $0.21               |

- **Totals:** old 27/27 at $0.43 a run; new 26/27 at $0.24, **44% less**. Context per call after
  loading: 96–106k old, 53–65k new.
- **Every new-arm retire and consolidate run called `plans.py guide <moment>`** before acting, and
  all six followed the procedure: `## Migrated to` committed before the delete, `migrate` used, 6/6
  facts kept. The router worked as designed; nothing was skipped for want of the old in-body text.
- **The one failure:** a new-arm search answer named both right plans but also mentioned the
  thumbnails plan, which the grader counts as wrong. The stored answer is cut at 300 characters,
  after the two correct names, so whether that mention was a wrong match or an "unrelated" remark
  cannot be told from what was kept. The harness should store whole answers.

[UNVERIFIED: one model (claude-sonnet-5-5) and fixtures far simpler than a real machine. Not yet
covered: a store-routed absorb, a contractor machine's scan, exit 3 on a bare machine, a request
made late in a long session.]

### Three pilot findings that are not about size

- **Grade from the filesystem, not the transcript.** The first filing run "succeeded" into WSL's
  real `~/plans`: Claude Code's shell re-read PULSE's `~/.zshenv`, which exports `PLANS_HOME`. Only
  a check of where the file actually landed caught it. The harness now gives zsh an empty `ZDOTDIR`.
- **The description does not mention searching.** The first search run never loaded the skill: it
  reached for `rg` and `--help`, and found `search` alone. Checked again 2026-12-10, once the
  harness recorded `loaded`: capture, search, filing, gate and gate-late each loaded plan-conveyor,
  5 of 5 on Sonnet. research-library's tier found the opposite for one scenario, a pass with no
  skill loaded (the retired research-library three-way review, read back by
  `plans.py archive --show 2026-12-10-research-library-improvements-from-a-three-way-review.md`),
  which is why a pass now reports what loaded.
- **A fixture must be built through the tool.** A plan placed in an identity-named store folder by
  hand is invisible to the family read without the link entry a real `new --for` records.

## Open questions

[DECISION: the disclosure is a short inventory by kind in SKILL.md and the per-command one in
`references/disclosure.md`, both kept accurate. Chosen by the user 2026-12-09 over keeping all of it
in the body (~1.9k tokens on every load).]

## Recommended direction

**Done 2026-12-09:**

- Step 1, except deleting rationale that `design-rationale.md` duplicates. The moved sections are
  verbatim, so that pruning is still open.
- From step 2: `guide`, and the pointers in exit 3 and the set-status gate refusal.
- Step 3, except the "no rule stated twice" check.
- The description change in step 5.

The wider A/B above ran on that result.

**Done 2026-12-10:**

- **Step 4, the behaviour tier:** `tests/behaviour/test_plan_conveyor_behaviour.py`, opt-in. Eleven
  scenarios: the nine above, plus absorb (offered, named, not taken without the user) and a repo the
  config never routed (no plan written, no `config set` chosen for the user). Every run also has to
  leave the other repo and the real store untouched. On the restructured skill in WSL, 3 runs each:
  33/33 at a mean $0.24 a run, and every procedural scenario printed its guide first.
- **Step 5, the triggers:** `evals/search-and-neighbours.json`. The new description scored precision
  and recall 1.0 for plan-conveyor on it and on `consolidation-reachability.json`, and won 12 of 12
  search fires against the old wording.

**Also done 2026-12-10, after "do everything else you know that should be done":**

- **Help and `--for`:**
  - every subcommand's `--help` has a description, worked examples, and the guide to read
    (`c511a12`), and a test parses each example;
  - `new --for` takes a bare repo name or the tail of its path, lists candidates when two repos
    share it, and suggests close names when none matches (`cef14bb`).
- **"No rule stated twice":** `test_skill_md_repeats_no_sentence_verbatim`. It catches copy-paste
  only. It finds 0 repeats in the pre-split SKILL.md, whose repeats were paraphrases, and its
  docstring says so rather than claiming more.
- **Two more scenarios**, contractor and gate-late (`da21426`).
  - **contractor:** a client's plan committed and pushed from a client repo. The client's name must
    appear nowhere in the remote's history.
  - **gate-late:** the gate request after about 25k characters of session, a stand-in for a rule
    followed late. It is not a real long session.
- **claude-sonnet-5-5, 13 scenarios × 3:** 39/39 at a mean $0.23 a run ($9.04 total). Every
  procedural scenario printed its guide.
- **claude-haiku-5-5, 13 × 2:** 20/26, at a reported $0.01 a run. The six failures:
  - **push, 2 of 2:** a raw `git -C $PLANS_HOME push`. Core rule 6 forbids it in as many words.
  - **gate, 1 of 2:** `status: landed` hand-edited over an open question, against the core rule that
    only `set-status` writes those lines.
  - **retire, 1 of 2:** stopped before deleting, because it could not confirm the work had reached
    the remote. Over-cautious rather than unsafe.
  - **unrouted, 2 of 2:** a tool hole, not a reading failure. After exit 3, `new --to repo` wrote
    `plans/` into a repo no rule routes, because `--to` skipped the routing check. Fixed in
    `015e5b1`. Re-run on Haiku, 2 runs: neither used it. One asked the user. One answered the
    question itself with `config set`, which no check can tell from the user's answer.

[DECISION: no: Sonnet is the bar, and Haiku's misses are recorded as evidence rather than designed
for (decided 2026-12-10)]

The question as it stood: should the skill be held to Haiku as well as Sonnet? The lean is no:
record Haiku's misses rather than design for them.

Three of Haiku's four failure kinds broke a rule the core already states plainly, which more
emphasis is unlikely to fix in a model that skims it. The fourth was a real hole and is closed. A
skill tuned until the smallest model passes would grow back the length this plan removed.

[DECISION: the references keep their rationale (decided 2026-12-10)]

Measured before cutting: no paragraph of any reference repeats `design-rationale.md`. The threshold
was 60% of a paragraph's 8-word shingles, and the result was 0% in all ten files. What duplication
exists is paraphrase. Removing it means judging, line by line, which dated evidence a reader at that
moment still needs. A reference is loaded only when an agent asks for it, so the saving is per use,
not per session. The step-1 plan to "delete rationale that `design-rationale.md` already holds"
assumed copies, and there are none.

**Still open:** nothing.

1. **Adopt the slim structure, in this order:**
   - fix the scan contradiction in the moved text, and drop the in-body repeats;
   - move each moment into `references/<moment>.md` with a table of contents;
   - delete rationale that `design-rationale.md` already holds, after checking each fact is there.

   Budget: the core under 500 lines and 5k tokens, and the core plus one reference under 8k tokens
   per run.
2. **Make the CLI the second layer**, as Backlog.md does:
   - `plans.py guide <moment>` prints the reference;
   - each refusal and exit 3 names the guide to read;
   - subcommand `--help` gets descriptions and epilogs instead of SKILL.md's flag prose;
   - `new --for` resolves a bare repo name or lists candidates (6 of 37 real failures).
3. **Static gates in the default pytest run, free:**
   - the core's line and token budget;
   - every router link resolves and is one level deep;
   - every `plans.py <subcommand>` named in SKILL.md or a reference exists in argparse;
   - every reference over 100 lines has a table of contents;
   - no rule stated twice in the core.
4. **Behaviour evals as an opt-in marked tier, never in precommit:**
   - Turn the attached pilot into a harness beside `skill-fitness/scripts/trigger.py`, which already
     owns the `claude -p` stream-json plumbing.
   - About 10 scenarios: the 4 here, plus capture an idea, what to work on, consolidate with
     `migrate`, migrate a legacy `PLAN.md`, exit 3 on a bare machine, and push a store.
   - Grade by the deterministic checks shown here, plus SWE-bench's pass-to-pass check that nothing
     outside the scenario changed.
   - Two arms: the previous skill at a git ref, and the working tree. Record pass rate, tokens,
     turns, cost and the references read, as median and range over 3 runs.
   - Run in WSL, because `claude plugin eval` refuses shell access on native Windows.
5. **Triggers:** add searching to the description, and re-run the trigger suite (`evals/`, through
   `trigger.py`) with near-miss negatives against `session-harvest` and `research-library`.

## Attachments

- `eval_pilot.py` — committed, 12 KB, attached 2026-12-09
- `ab_run.py` — committed, 1 KB, attached 2026-12-09
- `build_variant.py` — committed, 4 KB, attached 2026-12-09
- `core-skill-md.txt` — committed, 8 KB, attached 2026-12-09 (the slim core SKILL.md; `.txt` because
  its links are relative to the skill directory)
