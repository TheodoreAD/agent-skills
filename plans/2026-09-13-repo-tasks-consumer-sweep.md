---
status: in-progress
updated: 2026-12-13
depends_on: [repo-tasks]
---

# This repo is as far behind on the shipped configs as the worst consumer, and nobody had looked

Filed 2026-09-13 from a `repo-tasks` session. Nothing was written to this tree — the measurement is
read-only, run from outside the repo, and no `pull`, `ensure-deps` or lock ran here.

**Amended 2026-09-26** by merging in `2026-09-26-bootstrap-pin-decision-and-two-reported-items.md`,
filed from `repo-tasks` session `a9904181-df08-4eb5-945e-8aab9336d457`. That filed plan described
itself as an amendment to this one. It added the stamp step (step 7), corrected step 1's "no pin to
bump", and marked two complement items as reported by `consumers.diff`. The decision behind the
pinning is owned by `repo-tasks`' `plans/2026-08-25-consumer-transitions.md`: read it before
implementing, since it may have moved on since.

**Amended again 2026-09-27** by merging in `2026-09-27-sweep-to-repo-tasks-v0-5-0.md`, filed from
`repo-tasks` session `bcf810d6-38c7-48d3-adfe-2ff30399d4c9` after `v0.5.0` was released. That filed
plan said this one "may fold into this one". It is the same sweep one release later, so it lands
here as the section "What v0.5.0 adds, measured 2026-09-27", and not as a second plan for one job.

**Amended a third time 2026-09-28** by merging in `2026-09-28-sweep-to-repo-tasks-v0-6-0.md`, filed
from `repo-tasks` session `44be2918-1669-4d16-9f77-56535cc6ddeb.jsonl` (moment 2026-09-28T11:15:00Z)
after `v0.6.0` was released. Same sweep, one release later, so it lands as the section "What v0.6.0
adds, measured 2026-09-28". The filed original is in the shareable store's history, removed by its
absorption commit `e61e8ba`.

## Why this arrives now, three days after being recorded as a consumer

`repo-tasks` ships four config files and a `repo-tasks-quality` dependency manifest that every
consumer snapshots and then drifts from. This repo was recorded as a consumer on 2026-09-10, after
an earlier plan there had wrongly stated it was not one — it has had `tasks.py` and
`bootstrap-repo-tasks.sh` since `9e49f39`, 2026-08-27.

Being recorded changed nothing, because measuring still meant somebody deciding to go and look, and
for three days nobody did. What found it was `inv consumers.diff` landing in `repo-tasks` on
2026-09-13: **this repo came out of its first run item-for-item as drifted as a private repo**,
which was the worst of the three consumers measured by hand earlier that day.

That is worth stating plainly here rather than only in the producer's plan: membership and
measurement are different problems, and being on the list is not being looked at.

## What it is behind on (measured 2026-09-13, read-only)

`inv consumers.diff --name agent-skills`, from the `repo-tasks` working tree at `da9b8b7` (reporting
as `0.3.0`):

| what                    | state                                                                          |
| ----------------------- | ------------------------------------------------------------------------------ |
| `ruff.toml`             | behind — the `sys.path` / `site.addsitedir` bans, and the `target-version` pin |
| `pyrightconfig.json`    | behind — derived `pythonVersion`, `extraPaths: ["."]`                          |
| `dprint.json`           | behind — sha256 checksums on all five plugins                                  |
| `pytest.ini`            | behind — derived `anyio_mode`, three `filterwarnings` ignores                  |
| `dependency-groups.dev` | **missing `pytest-socket`, `pytest-timeout`**; `hadolint-py` unconstrained     |

Four files and two missing manifest entries. `scaffoldapy` is behind on three files and no entries;
`invoke-stubs` on two.

**Re-measured 2026-09-26: the table above still holds item for item**, and `inv consumers.diff` now
reports two more lines of its own, `bootstrap unpinned` and no caller for `security-reusable.yml`.
Both used to be complement items that someone had to remember; the tool now reports them. See the
sweep's step 7 and "What no diff can tell you" below.

## What v0.5.0 adds, measured 2026-09-27

`repo-tasks` `v0.5.0` was released 2026-09-27, and this machine's global tool is on it. It was
measured read-only from `repo-tasks`' session with the installed tool, and `git status` here was
clean after. This repo had the largest findings of the five consumers.

- **`inv configs.check-include`: `skills/` holds 34 tracked `.py` files that basedpyright has never
  checked**, plus 1 under `plans/`. The skill scripts are shipped code that other machines run, so
  `skills*` probably belongs in `repo-tasks.toml`'s `[pyright] extra-include`, then
  `inv configs.pull`. `plans*` belongs in `[pyright] unchecked`. How many findings basedpyright
  reports once `skills/` is covered was not measured. Stdlib-only scripts written without the gate
  may carry a real backlog.
- **`inv deps.check-currency`, run after `inv deps.lock`: 7 of 14 manifest entries are behind.**
  `invoke-stubs` is 0.1.0, locked at `c2a1a7c`, while its default branch is at `f70ff01` (0.3.0),
  the same lag `power-user-linux-setup` has. Also behind:
  - `basedpyright` 1.39.10 (latest 1.40.1)
  - `ruff` 0.16.4 (0.16.9)
  - `shfmt-py` 4.0.0 (4.2.0)
  - `dprint-py` 0.56.1.0 (0.57.4.0)
  - `actionlint-py` 1.7.12.24 (1.7.12.25)
  - `zizmor` 1.29.0 (1.30.1)

  A plain lock keeps old pins, so take each one with `inv deps.lock --package <name>`.
- **`pytest-socket` and `pytest-timeout` are still missing from the dev group**, as in the
  2026-09-13 table. `configs.ensure-deps` adds them (step 5).
- Also new in `v0.5.0`, not needed for this sweep: `inv dist.check-isolated`, the pin-comment check
  in `inv ci.check-actions`, `inv repo-tasks.status --latest`, `docker.logout`/`helm.logout`, and
  `venv.sync --extra/--group`.

**Measured 2026-09-29**, `basedpyright --outputjson skills` under this repo's config on the 3.11
venv: 34 files, **1,202 errors and 931 warnings**. About 2,020 are the `Any`/Unknown family
(`reportAny` 1,126, `reportExplicitAny` 214, `reportUnknown*` ~680) — stdlib scripts reading JSON,
where untyped is the nature of the data. 23 are unresolved imports, every one in
`references/snippets/` (illustrative code importing sqlalchemy, duckdb, pydantic and the like).
About 50 are real type findings, several plausible bugs: `session-bash-audit/scripts/prompts.py`
reading fields off a `list[Call] | int`, `session-harvest/scripts/harvest.py` indexing with string
keys the checker rejects, `session-bash-audit/scripts/audit.py` calling `.split` on a possible
`None`.

[DECISION: cover `skills/*/scripts` in the gate with the `Any`/Unknown rules relaxed for them, the
way `tests` already has its own tier; fix the real findings (done the same day, independently of the
tier: see "The real type findings, fixed ahead of the tier"); keep `references/snippets/` out.
Decided by the user 2026-09-29. Declaring `skills/` whole was rejected because the gate would stay
red on ~2,000 findings whose fix is typing every JSON access. A one-off fix without the gate was
rejected because nothing would stop new findings arriving.]

[DECISION: `skills/` waits for repo-tasks, and this sweep declares it unchecked. Decided by the user
2026-09-29, after checking repo-tasks' `configs.py`: a pulled `pyrightconfig.json` is fully derived,
so a consumer cannot add its own relaxed tier (a hand edit is overwritten by `configs.pull` and
reported by `configs.diff`), and `[pyright] extra-include` appends top-level globs, so `skills*`
would also take in the 21 example snippets whose imports cannot resolve here. Rejected: a
`skills/*/scripts*` glob with a file-level `# pyright:` relaxation atop each script, which works
today but which `configs.check-include` (first path segment only) would keep reporting as never
checked. Rejected too: `skills*` with relaxation comments in every file, snippets included, which
puts type-checker noise in code readers copy from. Filed for repo-tasks as
`2026-09-29-consumer-pyright-tier-and-subtree-include.md`. Until it lands, `repo-tasks.toml` here
declares `[pyright] unchecked = ["plans*", "skills*"]`, so `check-include` reports both trees as
unchecked by declaration.]

[DECISION: `skills/*/scripts` is checked, since 2026-12-13, which ends the wait above. The repo
moved to pyrefly, whose `pyrefly.toml` it owns: `skills*` is in `project-includes`,
`skills/*/references/**` is excluded, and a `skills/**` sub-config turns off the `Any` rules,
`missing-override-decorator` (needs 3.12) and `unnecessary-type-conversion`. Nothing is filed with
repo-tasks any more.]

## What v0.6.0 adds, measured 2026-09-28

`repo-tasks` `v0.6.0` was released 2026-09-28 (tag on `a2d9cf5`, CI/Security/Canary green), and this
machine's global tool is already on it. What it carries for a consumer:

- **Shipped configs:** `pyrightconfig.json` drops `allowedUntypedLibraries: ["invoke"]`.
  `zizmor.yml` disables zizmor 1.30's `self-repository` audit, because actionlint and act both
  reject its `uses: $/` fix.
- **`deps.check-currency`:** an excluded latest reads as excluded, not BEHIND. uv and gh output is
  forced plain wherever `repo-tasks` parses it.
- **gitflow PR mode:** finished branches are deleted, and a stale base is refused. Does not apply
  here — this repo uses no `gitflow.*`.

`inv consumers.diff` from `repo-tasks`, 2026-09-28, reports this repo as **the widest drift in the
family**:

- **Config files behind: `ruff.toml`, `pyrightconfig.json`, `dprint.json`, `pytest.ini`, and now
  `zizmor.yml`** — five, one more than the 2026-09-13 table.
- **Dev group still missing `pytest-socket` and `pytest-timeout`.**
- **`hadolint-py` still declared without the manifest's constraint, `!=2.15.1.2`.** That release's
  macOS wheel is a corrupt zip, so a lock taking it breaks on macOS (step 4).
- **Bootstrap still unpinned** (step 7).
- **Still no caller for the shared `security-reusable.yml`**, so this repo runs no dependency audit
  (see "What no diff can tell you").

Nothing in v0.6.0 changes the sweep's order. Five configs at once is where a reflowed file or a
tightened lint shows up, so step 2's "read the diff rather than accepting it" carries more weight
than it did.

## The one item that can turn this repo's gate red, and it is a real defect

**Already fixed, checked 2026-09-28:** both `tests/unit/test_harvest.py` and
`tests/unit/test_package_health.py` import `override` from `typing_extensions`, which the dev group
declares, and the venv is now on 3.11 with the suite and basedpyright green there. Step 3 below is
done. The section is kept for the pattern it records.

**`pyrightconfig.json` has no `pythonVersion`, so basedpyright validates against this repo's 3.14.5
venv rather than the `>=3.11` it declares. Pulling the config moves it to the declared floor** — and
`tests/unit/test_harvest.py:24` does `from typing import override`, which is 3.12+ (PEP 698) and
does not exist on 3.11. No `typing-extensions` is declared.

This is the third occurrence of the same thing and the pattern is now clear:

| repo                     | where                                  | when       |
| ------------------------ | -------------------------------------- | ---------- |
| `power-user-linux-setup` | two test modules                       | 2026-09-05 |
| a private repo           | four modules, two shipped in the wheel | 2026-09-13 |
| `agent-skills`           | one test module                        | 2026-09-13 |

**This one is the mildest of the three**, and that matters for how it is fixed: the import is in a
test, not in anything this repo ships, so the choice is local rather than a decision about a
published artifact. Either import `override` from `typing_extensions` and declare it as a dev
dependency — which is what `power-user-linux-setup` had already done deliberately, with a comment
saying so — or raise `requires-python`. The first is the smaller change and matches the family.

[PITFALL: this is a finding, not a regression the sweep causes. The test has been passing only
because nothing was checking at the declared floor. Both guards that would have caught it are
**absent rather than failing** — a suite run on 3.14 and a type check run on 3.14 agree with each
other perfectly and neither is looking at 3.11.]

## The sweep, in order

`repo-tasks`' `contributing/consumer-sweep.md` is the authority; this is the per-repo shape.

1. `inv repo-tasks.update` — one global step, not per-consumer. Locally this repo takes `repo-tasks`
   as the global `uv tool` install, so its **task code is current on this machine**; the pulled
   config files and the dev group are snapshots that lag. **CI is a different matter, corrected
   2026-09-26.** `bootstrap-repo-tasks.sh` here carries the unpinned form, `repo-tasks @ git+<url>`
   with no `@vX.Y.Z`, and `ci.yml` runs it. So CI installs whatever `repo-tasks` `main` is at run
   time, while a developer here is on whatever `update` last fetched, and a local green says nothing
   about CI. The pin is step 7. Run `update` first for a second reason as well: the sweep runs
   whatever `repo-tasks` this machine has installed, and one installed before 2026-09-26 has the
   `configs.ensure-deps` bug described under step 5.
2. `inv configs.pull`, then read the diff rather than accepting it — particularly the derived
   `pythonVersion` and `anyio_mode`, which are computed per consumer and so are not expected to
   match another repo's copy byte for byte.
3. ~~Fix the `typing.override` import, per the section above.~~ Already done — see that section.
4. Edit `hadolint-py` to `hadolint-py!=2.15.1.2` by hand — `ensure-deps` is additive and will not
   rewrite an entry already present.
5. `inv configs.ensure-deps` for the two missing entries, `inv deps.lock`, then
   `inv deps.check-currency` and `inv deps.lock --package <name>` for each entry it names
   (`invoke-stubs` among them; see "What v0.5.0 adds"), then sync. Run `inv configs.check-include`
   and settle `skills/` per the open question there.

   [PITFALL: before 2026-09-26, `configs.ensure-deps` corrupted a consumer whose dev group opens
   with an extras entry (`"pkg[extra]"`), because its array regex stopped at the first `]`. This
   repo was never exposed: measured, all twelve of its dev entries parse out cleanly. The tell that
   the installed tool predates the fix is `configs.diff` and `ensure-deps` disagreeing in one run,
   the diff naming two missing entries while `ensure-deps` prints `added` for all fourteen.]

6. The gate, whole.
7. **`inv repo-tasks.stamp`, last, after the gate passes**, then push and read CI. Added 2026-09-26,
   when `repo-tasks` settled its release question as **pinning** and its
   `contributing/consumer-sweep.md` gained this step. It pins the version active in the process
   running it, so running it after the gate records what this repo was actually verified against
   rather than the newest tag. It needs the network, for the tag list. The old reason for being
   unpinned, "until a tag exists", has been false since `v0.2.0` (2026-09-04) and `v0.3.0`
   (2026-09-08), and nothing prompts a re-stamp here.

[PITFALL: `requires-python` must exist before pulling `ruff.toml`, because the shipped copy no
longer carries `target-version` and the linter reads the floor from that field instead. It does
exist here (`>=3.11`), so this is a check that passes rather than a blocker.]

## What no diff can tell you, and has to be read

- ~~**Report-mode wiring.**~~ **Does not apply — checked 2026-09-13.** `tasks.py` is
  `from repo_tasks import ns` with no root `Collection` of its own, and `repo_tasks/__init__.py`
  already calls `runner.configure(ns)` on that object. Recorded rather than left as a check, because
  this is the item where "the consumer looks fine" is not evidence: an unwired consumer's output is
  byte-identical to a wired one with the variable unset.
- **The security workflow caller.** This repo has none — `ci.yml` and `tests-windows.yml` only. It
  is an addition rather than a `configs.pull`: about six lines, a `.github/workflows/security.yml`
  whose one meaningful line is a job-level `uses:` naming `repo-tasks`' `security-reusable.yml` at a
  full 40-character SHA, with the readable version in a trailing comment. **Since 2026-09-26
  `inv consumers.diff` reports it**, as a missing caller or one whose SHA is behind. It is now a
  two-repo item rather than a family-wide one. `scaffoldapy` and a private repo both carry current
  callers pinned `d17c607`, and a private repo's was copied from `scaffoldapy`'s template. What is
  left is this repo and `power-user-linux-setup`, which the template cannot reach. `d17c607` is
  right only because `security-reusable.yml` has never been edited since, so copying either existing
  caller verbatim is correct today, and the reporter is what notices when that stops being true.

  **The Windows question answers itself:** `security-reusable.yml` fixes `runs-on: ubuntu-latest`
  and `uv audit --locked` reads a platform-independent `uv.lock`, so a Windows job needs nothing.

  [DECISION: this repo does not add the caller. Decided by the user 2026-09-29. `pyproject.toml` has
  `dependencies = []` and `package = false`, so nothing in `uv.lock` ships to anyone who installs
  these skills; their scripts run on an ambient interpreter's stdlib, which the audit cannot see.
  All 21 audited packages are dev tooling, so the audit would guard only this machine and CI, and a
  green Security check would imply coverage of what consumers run that it does not have. Adding it
  anyway for uniformity was the rejected alternative. Measured the same day: `uv audit --locked`
  reports no known vulnerabilities in the 21. `inv consumers.diff` will keep listing the missing
  caller; a plan filed for repo-tasks asks for a way to declare this opt-out so the report stops
  repeating a settled question.]
- **The packaged-`tests/` decision.** `configs.pull` writes both halves of the config but cannot
  decide whether this repo wants `__init__.py` files under `tests/`. Stays deliberate.
- ~~**`venv.check` / `venv.recreate`.**~~ **Done 2026-09-28**, ahead of the sweep: the 3.14.5 venv
  was the lingering `UV_PYTHON` recorded in the now-retired
  `2026-09-28-venv-drifted-to-3-14-under-the-lingering-uv-python.md`, and `inv venv.recreate` put it
  on 3.11. `venv.check` should now pass on the first run.

## What this predicts

Both halves of `configs.diff` fire, and **CI stays green through the config pull** — none of the
drifted items is a binary a gate step shells out to, which is the property that made the original
2026-08-24 incidents (`actionlint`, exit 127) expensive and that none of these shares.
`pytest-socket` and `pytest-timeout` are inert until a conftest or a marker invokes them.

The exception is the **local** gate, which goes red on the type check the moment `pythonVersion`
lands, until item 3 is done. That is the sweep working.

This repo has a **Windows job** (`tests-windows.yml`), which none of the other consumers has — worth
watching on the first green run after the pull, since the shipped `pytest.ini`'s `filterwarnings`
entries have only ever been exercised on Linux here.

This was deferred to be done in one session with the `setup-uv` bump, so that one green run would
cover every CI change here. That bump landed alone on 2026-09-28 (`8292395`, `setup-uv@v10.2.0` in
both workflows, its plan now retired), so this sweep and the security caller get their own green
run; the pairing no longer holds anything back.

## The sweep, run 2026-09-29 — how the predictions went

Run locally against repo-tasks v0.6.0, already the latest release and the global tool's version, so
step 1 was a no-op. Commits `1fd4164` (dev group and seven tools), `6a2ea20` (config pull),
`26e8191` (`repo-tasks.toml`), `0a05d5a` (stamp). Scored so far:

- **Both halves of `configs.diff` fired: right.** Five files, two missing entries, the `hadolint-py`
  constraint. `ensure-deps` added exactly the two missing entries and printed `already present` for
  the rest, so the installed tool had the extras-entry fix.
- **The local gate going red on the type check when `pythonVersion` landed: wrong, and for a good
  reason.** Step 3 was already done, so basedpyright stayed at 0/0/0 on 3.11. What did go red was
  one the plan did not predict: the new `ruff.toml` bans `sys.path`, and
  `tests/unit/test_prompts.py` inserted the `session-bash-audit` scripts directory. Fixed in the
  pull commit by loading both scripts from their files, as the other script tests already do.
- **`pytest-socket` and `pytest-timeout` inert: right.** 1,306 tests, same count before and after.
- **`venv.check`: already passing**, since the venv was rebuilt on 3.11 the day before.

- **CI green through the config pull: right.** Pushed as `72da65e`; CI run `36485370139` passed in
  39s, including the bootstrap now pinned to v0.6.0, `quality.check` and `test.integration`.
- **The Windows job tolerating the shipped `filterwarnings`: right.** Run `36485370024` passed. One
  caveat for the next reader: that job runs `uv run --no-project --python 3.13 --with pytest`, so it
  reads `pytest.ini` but installs neither `pytest-socket` nor `pytest-timeout`, and it ran on 3.13
  while Linux runs on 3.11. Moved to 3.14 the same day (`86d0b02`), so CI spans floor and newest.

## The real type findings, fixed ahead of the tier (2026-09-29)

Fixed without waiting for repo-tasks, so the tier is a pure declaration when it lands. Re-measured
first under the pulled config: **82** findings outside the untyped-value family and unresolved
imports, not ~50 — the earlier count left out 16 missing-annotation warnings and the snippets.

- **Shipped scripts: 55, all fixed** (`6d86c80`, `4a723bb`). One was a real crash:
  `session-bash-audit`'s `prompts.py` had iterated `load_calls`' `(calls, replayed)` pair as the
  list since 2026-09-13, so the permission replay died on every run for sixteen days. The rest were
  typing: mixed payload dicts read back, unannotated attributes, narrowings pyright could not
  follow, and parameters claiming pre-checked JSON where a runtime guard defended against the wrong
  shape.
- **Snippets: 27, one real** (`d04fb64`). `python-conventions-taudelta`'s `async-fanout.py` combined
  a semaphore and `contextlib.suppress` in one `async with`, which raises `TypeError` on every call.
  The other 26 exist only because huey, httpx, pydantic and sqlalchemy are not installed here.

`basedpyright skills` now reports only the untyped-value family and those snippet artifacts.

## What is left

Nothing in the sweep itself. The two decisions above each waited on a repo-tasks change filed
2026-09-29, and one wait is over:

- **The security opt-out is declared.** repo-tasks landed
  `2026-09-29-consumer-can-decline-the-security-caller.md` in `37cf195` (retired there in
  `362f84e`), reported here by the now-retired
  `2026-09-29-security-caller-opt-out-is-declarable-now.md`. `repo-tasks.toml` now carries
  `[security] caller = false` with the reason from the security DECISION above. Checked 2026-09-29:
  **no repo-tasks release carries it yet** — `v0.6.0` is the latest tag and predates `362f84e` — and
  nothing here needs one. The key is read only by `consumers.diff`, which runs from repo-tasks' own
  tree, and the installed `v0.6.0` reads `repo-tasks.toml` table by table with `.get`, so it ignores
  a table it does not know. Re-run here after declaring it, from repo-tasks `4aec8a0`:
  `consumers.diff --name agent-skills` printed
  `declines the security caller: nothing in uv.lock ships to anyone who installs these skills`. It
  also printed `config files behind: ruff.toml, pytest.ini`, which is repo-tasks `main` measured as
  a tree rather than a tag (the renamed skill path in `ruff.toml` is `9435863`), so those two are
  the next release's sweep, not drift to fix now.
- **The pyright tier still waits** on `2026-09-29-consumer-pyright-tier-and-subtree-include.md`:
  then declare `skills/*/scripts`, pull, and drop `skills*` from `repo-tasks.toml`'s `unchecked` —
  the findings are already fixed, see above.

Retire this plan once the tier has landed here. The security decision's reasoning also lives in
`repo-tasks.toml`'s `[security]` comment now, but only in summary, so migrate the DECISION in full
at retirement rather than treating that comment as its home.
