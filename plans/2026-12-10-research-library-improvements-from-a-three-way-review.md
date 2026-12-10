---
status: in-progress
updated: 2026-12-10
---

# research-library: improvements from a three-way review

## Context

The user asked on 2026-12-10 for the treatment plan-conveyor had that day: better UX, better
testing, fewer tokens, better data organisation and querying, easier updating of what the library
holds, and the community's best practice for similar tools. Lessons from either skill are to flow
back to the other where they apply.

Where the skill stood at the start:

- `SKILL.md` is 51 KB, about 13k tokens, loaded whole on every use. plan-conveyor's was about 46k
  tokens before its split, and the split cut a session's cost by 43% with no loss of behaviour
  (`plans/2026-12-09-plan-conveyor-progressive-disclosure-and-behaviour-evals.md`).
- `scripts/library.py` is about 5,000 lines with 20 subcommands. `scripts/package_health.py` judges
  packages from their registries.
- The real library holds about 670 entries: 320 clones, 235 pages, 111 asset entries and a docs
  folder. `library.py check` takes 53 s over it.

Three reviews ran in parallel: prior art read from cloned source, a correctness audit reproducing
each bug in a sandbox library, and a measured pass over tokens, CLI, querying, updating, onboarding
and how real sessions use the skill.

## What carries over from plan-conveyor

Each of these was proven on plan-conveyor on 2026-12-09 or 2026-12-10, and is a candidate here:

- **A slim core plus one reference per moment**, and a `guide <moment>` subcommand that prints a
  reference, so an agent never has to know where the skill is installed.
- **A behaviour tier** driving a real agent against a fixture, graded from what it left on disk. The
  shared harness landed first: `tests/behaviour/agent_harness.py`.
- **Disclosure tests:** a size cap on `SKILL.md`, a check that the router names only references that
  exist, `--json` on every read command, and examples in every `--help`.
- **`doctor`/`fix`** to bring what an older version wrote up to the current standard, with a dry run
  first and a rehearsal against a copy.
- **UTF-8 and LF** for everything the tool writes, on every OS.
- **Count-first listing** with a footer naming the exact command that shows the rest.

## Findings

The three review agents were stopped part-way on 2026-12-10 to save tokens; what they left (the
audit's reproductions, a `cProfile` of `check`, transcript mining over 33,716 tool uses, and ten
prior-art clones in `$RESEARCH_HOME/repos/`) was finished in the main session.

### Done on 2026-12-10

- **Correctness:** ten audit findings in `library.py` (entry names escaping the store, a dry run
  that deleted, IPv6 hosts, UTF-16 pages, a resume across svn revisions, …), `browser_download.py`
  keeping every download inside the library, and `package_health.py` comparing versions the way each
  ecosystem does (`~` pre-releases, tag pre-releases, partial node ranges). Each has a regression
  test.
- **UTF-8 and LF:** every script write passes `newline="\n"`. `fix` converts what older versions
  wrote; `check` counts it. 840 files on this machine, rehearsed on a copy: 0 left, 688 of 688
  provenance files parse identically.
- **Speed:** `check` 53 s → 10 s (git calls on a thread pool, one origin read per clone, profiled
  first). `update` refreshes in parallel and prints each entry as it finishes.
- **Tokens:** SKILL.md 50.9k → 10.5k characters, a core plus six references by moment,
  `guide
  <moment>`, and examples plus the guide's name at the foot of every `--help`.
- **Testing:** `tests/unit/test_skill_disclosure.py` holds one disclosure standard for every routed
  skill; a research-library behaviour tier (five scenarios, Sonnet, 5 of 5, $0.97) shares
  `tests/behaviour/agent_harness.py` with plan-conveyor's. The agent ran `guide maintain` unprompted
  where the core did not carry the answer.
- **UX, from the transcript mining:** `add` of a repo already present answers instead of failing
  (three loops broke on it); `add` falls back to a full clone on a dumb-HTTP host; a browser URL
  (`/tree/main/…`, GitLab's `/-/blob/…`, `?tab=…`) names and clones the repository it views.

### Measured and left alone

- **The GitLab subgroup collision** (`group/sub--proj` and `group--sub/proj` share a name): needs an
  ambiguous separator in a real repo name, and changing the separator renames every entry.
- **A path Windows cannot hold** (`:` `?` `"`): Git for Windows refuses the whole index, sparse or
  not; `add` already says so and names WSL. The only bypass, `core.protectNTFS=false`, is a security
  protection.
- **The 403s in the mining** came from `page` before its browser fallback existed; later samples
  show the fallback route.
- **The `package_health` NoneType traceback** was the cp1252 decode fixed on 2026-11-27.

### Prior art, read from the clones

- **opensrc** (vercel-labs) resolves a package name through its registry, shallow-clones the source
  at the matching version tag, and caches it per version. research-library already resolves a
  package's repo in `package_health.py`, but `add` takes only a URL.
- **ghq** treats `get` on an existing clone as a no-op unless `-u`: the shape `add` now has, short
  of the flag.
- **gita** runs a command over several repos asynchronously by default, with a setting to turn it
  off: the shape `update` now has.

### Learnings applied back to plan-conveyor

- The disclosure checks became one parametrised module, so plan-conveyor's standard and
  research-library's cannot drift apart.
- The behaviour harness is shared, and a new skill's tier is a fixture and a dict of scenarios.

## Open questions

- [DECISION: apply `fix` to the real library — yes. 840 files converted, 0 left. The now-uniform
  library let `check` show two unrelated pages reported as each other's duplicate because both
  `page.txt` files were empty; `602784f` reports an empty extraction as its own finding. (decided
  2026-12-10)]
  - The question as it stood: run `fix --apply` on the real library (840 files, rehearsed clean on a
    copy)?
- [DECISION: package-name `add` — yes, pinned versions too. `add pypi:|npm:|crates:<name>` clones
  the repository the registry names; `@<version>` makes a separate entry per version at that
  version's tag, recording `version:`, which `update` skips and `check` treats as intended. Built in
  `4251e49`. (decided 2026-12-10)]
  - The question as it stood: should `add` take a package name, resolving its repo from the registry
    as opensrc does, given that a version-pinned entry is the pinned-tag refresh trap
    `references/rationale.md` warns about?

## Recommended direction

Remaining, in order of value per token:

1. **The trigger, measured.** Three runs per scenario passed 15 of 15 on Sonnet (2.03 USD), but the
   harness's new `loaded` field shows the lookup scenario ("do we already have anything about token
   bucket rate limiting?") **never loaded the skill**, 0 of 3: the agent found the entry only
   because the global instructions name the library's variable, and it ran `rg` over the whole
   library, which on the real one is gigabytes of clones. **It is not the description**: the same
   prompt in `skills/research-library/evals/library-lookup.json` selects research-library 7 of 7 in
   a cold `trigger.py run` (2 runs each, plus 3 of 3 with the library variable set), and the tier's
   `name` and `disk` scenarios load it. What differs in the tier is
   `--permission-mode bypassPermissions`, a fixture working directory and an empty `ZDOTDIR`; which
   of them sends the agent straight to `rg` (it searched `~/vaults` too, following the global notes
   rule) is not isolated. **Isolated 2026-12-10, and none of them is the cause**: one setting
   changed at a time, three runs each (1.59 USD), the first call was `rg` over the library in 9 of 9
   runs, and the skill loaded afterwards in 0 of 3 (default permissions), 2 of 3 (no `ZDOTDIR`) and
   3 of 3 (home directory as cwd). What sends the agent to `rg` first is the global instruction
   "Check `$RESEARCH_HOME/repos/` first", which power-user-linux-setup owns; a plan is filed there
   to route it through `library.py index --grep`. On this machine's real library that `rg` took 95 s
   against 3.8 s for the index. Nothing in this repo changes: the tier's lookup grade stays
   answer-based, and its `loaded` field is what will show the fix landing. **Resolved the same day
   the other way round**: the user's aim is that skills work with no global rule pushing them, so
   the rule was retired rather than reworded (power-user-linux-setup `70d6fb5`). The description was
   rewritten to claim "how does this library behave" (`90e0fb5`), and `init` (`f3ef55e`) removed the
   last setup step. As a stranger (no global file, no `RESEARCH_HOME`), the tier passed 11 of 12 and
   lookup loaded the skill 2 of 2. With the trimmed global file, lookup and the new `learn` scenario
   passed 4 of 4, all loading the skill.
2. ~~Package-name `add`~~ — done 2026-12-10, pinned versions included (`4251e49`).
3. ~~`add --update`~~ — done 2026-12-10 (ghq's `get -u`).
4. ~~CRLF in the real library~~ — `fix --apply` run 2026-12-10, 0 left.
