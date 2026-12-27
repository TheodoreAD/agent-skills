---
status: in-progress
updated: 2026-12-28
---

# Source control workflow: from the commit message to the release, as one library behind skills

This widens the "PR descriptions and release notes as a skill" package of the Herdr move plan
(`plans/2026-12-21-herdr-tsukimori-move-as-pull-requests.md` in power-user-linux-setup). Nothing
here is built. The first slice (what the PR replay needs) is at the end. Drafted in
power-user-linux-setup and moved here the same day; "this repo" below means agent-skills.

## Context

**Where it is developed.** The user, 2026-12-21: "feel free to move the plans and development to
agent-skill from here for the pr and release and commit skills". So the plan and the work live in
agent-skills. That settles where the skills go and leaves one thing open: this repo's `AGENTS.md`
says it is "not a library", so an installed Python package cannot live here, only skills with their
scripts. Whether and when a package exists, and in which repo, stays a question (below), and the
first slice is built as skills with stdlib scripts, as `release-herald` is.

The user, 2026-12-21, after being shown a plan for a single `pr-scribe` skill:

> we need to think about this more holistically. we need something that takes us from how we write
> commit messages through how we test, push, create PR, taking into consideration gitflow vs
> trunkflow, merge the PR, and create the release. this needs to hook the quality scripts that need
> to run before the push. it also needs to be able to check ci before merging. we need this to work
> with xdg style directories. we should cache the pr description history and any other things we
> would normally get via gh to markdown files to avoid churn. all of this should ideally be
> deterministic via python. this will get larger eventually as it will have to get linked to
> plans/jira/github issues and might need to be an installed python stack that uses the usual python
> libraries, like pydantic settings and httpx2 for requests and the other things we have in our
> conventions. this is not a must from the start, but i'm saying it might become necessary as size
> grows. some things will become shared as we work with more remote systems, like github issues or
> jira. this system needs to work in corporate envs as well.

And: Gmail will eventually matter, because GitHub's notifications and conversations with developers
arrive there ("very speculative, as we could also look into github discussions and github issues
integration via gh before we jump to gmail"). "In the end, plan conveyor will have to work with
herdr and with this entire source control management skill or skills", possibly with MCP servers
behind the skills, local only: "i don't think we'll need persistent remote mcp servers". The user
asked for my reasoning on skills against MCP (below).

## What already exists on this machine, and what it changes

- **`release-herald` (agent-skills)** collects every PR since the last tag through `gh`, grades each
  description by word count (`empty`/`thin`/`adequate`/`rich`), guesses `BREAKING?` from labels,
  title and text, and lists artifacts. So the release-notes half is **an extension of it**: it
  should read a structured block from each PR and flag disagreement with what it detects. A new
  `release.notes` task in repo-tasks, as the earlier plan proposed, would duplicate it.
- **repo-tasks `gitflow`/`trunkflow`** already cut feature, release and hotfix branches and open
  PRs, but `feature-finish` hard-codes the title ("Feature: <name>") and the body ("Merging X into
  Y."). The hook point for a described PR is `_open_pr` (`gitflow.py`).
- **plan-conveyor's `plans.py` is 630 KB in one stdlib file** and `herald.py` 85 KB. That is the
  evidence for the packaging question below: a skill script that keeps growing is the thing that
  later has to be migrated at great cost.
- **`plans.py scan`** is the confidentiality check, and has no text mode, so a PR body cannot be
  scanned directly. It does print its derived terms (`--list-terms`), which a checker can reuse.
- **A pending plan** filed for power-user-linux-setup
  (`2026-12-20-api-keys-live-in-the-os-credential-store.md`, in the plans store, not yet absorbed)
  asks where API keys live: the OS credential store, through `keyring`. Jira and any non-`gh` remote
  need exactly that answer.
- **`httpx2` is real** (checked on PyPI today): Pydantic's continuation of HTTPX, version 2.18.1,
  first release 2026-05-11, Python 3.11+, depends on `truststore` (the OS certificate store, which
  matters behind a corporate proxy). `httpx` last released 0.29.0 on 2026-11-26 and the
  `python-conventions-taudelta` skill still names `httpx`. Not a typo, so the conventions skill is
  what is out of date (see the questions).
- **Session-bash-audit** can count how often these commands fail in real transcripts, which is the
  evidence the MCP decision below asks for.

## The lifecycle, and where code ends and judgement starts

Code does what is deterministic and checks what the agent wrote. The agent writes the words. Every
stage has a function in one library; the skills and tasks only call it.

| Stage                         | The code computes or checks                                                                                                                                                                         | The agent writes                               | Today                                            |
| ----------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------- | ------------------------------------------------ |
| **1. Commit**                 | assembles subject, body and trailers from fields (no shell quoting), `Co-Authored-By` with the real model, single-line trailers, `Plan:` path tracked, pathspec commit, never `HEAD~1`              | what changed and why, rejected alternatives    | prose rules in the global instructions           |
| **2. Gate before the push**   | runs the repo's gate (`inv quality.precommit` or its configured equivalent), `plans.py scan --mode outgoing`, `git fetch --prune`, foreign commits in `origin/<branch>..HEAD`, records the evidence | nothing                                        | the agent remembers each step                    |
| **3. Push and open the PR**   | branch name and base from the flow policy, push, `gh pr create` with title and body from a checked file                                                                                             | the description                                | `gitflow._open_pr`, with a placeholder body      |
| **4. Describe and check**     | change table from the diff, breaking candidates, risk hotspots, semver floor; checks every section, totals, trailers, private names                                                                 | summary, reasons, user actions, reviewer notes | nothing                                          |
| **5. Wait for CI and review** | check states for the **head SHA**, required against informational, unresolved review threads, mergeability, bounded wait                                                                            | what to do about a failure                     | `gh run watch` by hand                           |
| **6. Merge**                  | refuses unless 5 is green for the head SHA, squash subject and body from the commit-worthy subset, branch cleanup, cache update                                                                     | nothing                                        | `gh pr merge` by hand                            |
| **7. Release**                | version bump, release PR, tag, back-merge, release notes from the PRs' blocks, artifacts, a check that what was published is what was tagged                                                        | the overview and the migration prose           | repo-tasks `gitflow.release-*`, `release-herald` |
| **8. After**                  | issues closed or linked, the plan named by `Plan:` offered for retirement, the cache refreshed                                                                                                      | nothing                                        | by hand                                          |

**Evidence, not assertion, for `Verified:`.** The gate step writes a record per command run: the
command, its exit code, the time, and the git tree it ran on (`HEAD^{tree}` plus a dirty flag). A
`Verified:` trailer is then generated from records that match the tree being committed or pushed.
The agent cannot claim a command it did not run, and the push step can tell "gated at this tree"
from "gated an hour and two edits ago". This also solves the private-repo case: CI is switched off
there, so the local record is the only gate, and the PR carries it.

**No hooks.** The global rule ("teach, don't enforce") stands. The refusals live inside the tool's
own commands (`push` refuses without gate evidence for the tree), which the agent calls knowingly.
Nothing fires behind its back.

## Flow policy: one object, three shapes

A `Flow` resolves, per repo, the integration branch, the release branch, what a feature PR targets,
what a release is, and what a merge means. It reads repo-tasks' existing `[branches]` when present
and detects from git otherwise (`develop` exists or not), so there is one source of truth for branch
names. Three shapes:

- **Gitflow**: feature PRs squash into `develop`; a release PR goes to the production branch; a tag;
  a back-merge. Matches repo-tasks.
- **Gitflow with the production branch as the default** (model A for the Herdr repo): the default
  branch is the released trunk, so the base must be passed explicitly and a guard fails a PR into it
  that is not a release or hotfix. The policy carries `pr_base` so no task has to remember
  `--base develop`.
- **Trunk**: PRs squash into the default branch; a tag on demand or per merge; no back-merge.

Each shape says what "merged" means for a release (a squash into the trunk leaves no ancestry, so
the existing `_require_merged_pr` asks the PR's state, not git).

## Packaging: a library with thin front ends

**Decision proposed: start as an installed package, not as another script in a skill.** The reasons:

1. The evidence above: the two scripts that stayed single files are 85 KB and 630 KB.
2. The needs already named (pydantic-settings, `httpx2`, a credential store, several remotes, a
   cache, a checker, a CLI) are a project, not a script. A skill folder is copied by the `skills`
   CLI and has no environment, so a script that imports `pydantic` cannot run from it.
3. What it costs is small: the repo family already ships tools this way (`uv tool install` from git,
   `repo-tasks`, the author's MCP servers, `scaffoldapy` to stamp the project).

Layers, with the logic in the first only:

- **Library**: pydantic models (the PR description, the change facts, check results, an `Item` that
  a PR, issue, discussion, ticket or mail thread all fit), `pydantic-settings` for configuration,
  `Remote` adapters, the cache, the flow policies, the checker, the renderers. Typed end to end.
- **CLI**: one console script. Every subcommand takes `--json`, and an `--offline` flag that reads
  the cache only. This is the baseline front end and has to be enough on its own.
- **Skills**: prose and routing only, no logic. **One router skill with a `guide <moment>`
  command**, the way plan-conveyor works, not one skill per moment (see the MCP section for why).
  Authored in `agent-skills`, as every skill is.
- **repo-tasks wrappers** (`pr.describe`, `pr.check`, `pr.merge`, `gitflow.feature-finish` taking
  its title and body from a checked file): shell out to the CLI, so repo-tasks takes on no new
  dependency. A repo opts in through `repo-tasks.toml`.
- **MCP adapter** (optional, later): the same functions wrapped by FastMCP.
- **Herdr**: reads the cache (below).

**Dependencies**: `pydantic`, `pydantic-settings` and a CLI library in the core; `httpx2` as an
extra for the first non-`gh` remote; `keyring` as an extra with it; `fastmcp` as its own extra. A
corporate install that only needs GitHub then pulls in the least.

**GitHub goes through `gh`**, including GitHub Enterprise Server: `gh` already handles hosts, SSO
and tokens, and rebuilding that in `httpx2` would only recreate what corporate setups have already
solved. `httpx2` is for what `gh` does not reach (Jira, GitLab, Azure DevOps, mail).

**Migration**: do not rewrite plan-conveyor or release-herald now. They stay stdlib scripts. The
library takes over a piece when a second consumer needs it (the XDG paths, the client-root
insulation, the `Item` model), and the old script then calls the library. Settle the seam first.

## Cache and state, in XDG directories, as Markdown

The user asked for PR description history and "any other things we would normally get via gh" as
Markdown files, to avoid churn. The XDG split decides where each goes:

- **`$XDG_CACHE_HOME/<name>/<host>/<owner>/<repo>/`**: disposable. One Markdown file per PR, issue,
  discussion and release, with frontmatter (`number`, `state`, `head_sha`, `base`, `labels`, `url`,
  `updated_at`, `fetched_at`) and the body, comments, review threads, check summary and diffstat
  below. Safe to delete; the next `sync` rebuilds it.
- **`$XDG_STATE_HOME/<name>/…`**: not disposable. Description **history** (each version of a PR
  description, with the time and the head SHA it described), drafts, the evidence records of the
  gate step, and the cursor of the last sync.
- **`$XDG_CONFIG_HOME/<name>/`**: settings and per-repo overrides. Keyed by the repository's URL on
  its host, never by a working-tree path, as `release-herald` already does, so a worktree or a
  second clone finds the same files. Secrets are never here.

**Freshness without churn**: one cheap GraphQL query lists numbers and `updatedAt` for what changed
since the cursor; only those are fetched again. `sync` is a command; reading a cached item never
calls the network, and `--offline` makes that the only path. [UNVERIFIED: whether `gh api` can do
conditional requests with `If-None-Match` and surface a 304 usefully; `gh api --cache <ttl>` exists
and is the fallback.]

**Why the cache is Markdown and per item**: a Markdown file is read by Grep and Read with no launch,
which is the cheapest way for an agent to look at a PR, and it is also what a Herdr mod can read:
`readTextFile` has no launch but stops at 1 MiB (`herdr-mods-taudelta`, `files-and-processes.md`).
So each item is a small file, and an **index file** (`inbox`, under 1 MiB) lists what needs the
user's attention. The PR window then costs no process start while it is open, and a background
`sync` keeps it fresh.

**Privacy and insulation**: the cache holds private repos' content and, on a work machine, a
client's. It is partitioned by host and owner, and the tool refuses to read across a client root,
using the same `[activity]` roots plan-conveyor already reads (a session under one client's root
reads nothing of another's). No telemetry and nothing uploaded: pinned off and stated, per the
global rule that a feature which phones home is a decision.

**Untrusted text**: an issue or PR body from a stranger is data. Every renderer that hands such text
to an agent wraps it in a marker saying so, in the CLI and in any MCP result alike. This is the
mechanical half of the contribution policy in the move plan (the owner's label is the other half).

## Remotes

One `Remote` protocol (list changed items, get one, comment, link), and everything above it (cache,
inbox, cross-links, the checker) is remote-neutral:

- **GitHub and GitHub Enterprise Server** through `gh`: PRs, issues, discussions (GraphQL),
  releases, Actions runs and checks. First, and all that the first slices need.
- **GitHub notifications** (`gh api notifications`) next, before Gmail. They carry what the emails
  say (review requested, mention, CI failure, discussion reply) with no mailbox, no OAuth and no
  second privacy surface.
- **Jira** through `httpx2`: Cloud and Data Center differ (account email plus API token against a
  personal access token), so the adapter takes the auth style from settings. Ticket keys also reach
  commit subjects, which is a per-repo format rule (`[commit] ticket_pattern`), because a corporate
  repo may require it and a personal one forbids it.
- **GitLab, Azure DevOps, Bitbucket**: only if a corporate repo needs one. The protocol is shaped so
  it fits, and nothing is built for it.
- **Gmail**: speculative, last. Read-only and list-first, as the Google Drive rule already says,
  scoped to a label (GitHub's mails carry `X-GitHub-*` headers, so a filter can pick them out), with
  the OAuth token in the credential store. The research library holds two prior-art clones
  (`google_workspace_mcp`, `your-mail-mcp`) to read before designing it. Build only what the
  notifications API and Discussions do not cover.

## Corporate environments

A list of requirements that the design has to meet, not a feature each:

- **A host is data, never code**: every call carries the repository's host (GHES), and nothing
  assumes `github.com`.
- **No outbound surprises**: works behind a proxy (`HTTPS_PROXY`), with an internal CA (`httpx2`
  brings `truststore`; `gh` uses the system store on Windows and `SSL_CERT_FILE` elsewhere), and
  with **no internet at all** once installed (`--offline`, everything from the cache).
- **Installable without GitHub**: if `git+https://` to GitHub is blocked, the package is also a
  wheel that `uv tool install` takes from a path or an internal index.
- **CLI alone has to be enough**: a managed environment may forbid MCP servers (Claude Code has an
  organisation policy for them) or allow only shell commands, so MCP is never the only path.
- **Secrets**: `gh`'s own store for GitHub; the OS credential store (`keyring`) for anything else;
  never a file under the config directory, never printed, never in the cache.
- **Per-repo rules differ**: commit subject format, ticket prefix, required checks, who may merge.
  They live in per-repo settings with defaults, not in code.
- **Protection may be unreadable**: branch protection returns 403 on a private repo on a free plan
  and is sometimes hidden on a corporate one, so the required checks are also configurable
  (`[ci] required = […]`), and a repo with CI off uses the gate evidence instead
  (`ci.mode =
  local-evidence`).
- **Confidentiality**: nothing here names an employer or client in a public repo. A tool that
  touches a client root does so under the existing insulation, and its cache never mixes
  organisations.

## CI before merging, and the merge itself

- The state asked is **for the PR's head SHA**, never "the latest run": a green run on a previous
  commit says nothing about this one.
- Each check is `required`, `informational` or `ignored` from configuration (the Herdr repo starts
  with every check informational, then flips to blocking in its last PRs, as the move plan says).
- The wait is bounded: a deadline and a poll count, reported when it expires. A filter that can
  return nothing never satisfies a hand-rolled loop (the global verification rule), so the first
  call prints what it actually saw. `gh run watch --exit-status` is used where a run id is known.
- Review state counts: unresolved threads, requested changes, mergeability, behind-base.
- **Merge** squashes with the commit-worthy subset of the description (summary, breaking changes,
  configuration and actions, trailers), passed as an explicit subject and body file. It is refused
  unless the check for that SHA is green or the evidence record covers it.
- [NEEDS CLARIFICATION: **who may merge.** The ship skills say Claude never merges. The Herdr replay
  needs the agent to merge dozens of its own PRs, and the user is the sole owner. Proposed: the
  agent may merge a feature PR into the integration branch after `check` and CI are green, never a
  release PR or a PR into the production branch, which stay the user's say-so.]

## Plan-conveyor and Herdr

- **Plan ↔ PR**: a `Plan:` trailer names a tracked plan; on merge the tool lists the plan for
  retirement (`guide retire` is still the user's step). A labelled issue becomes `plans.py new`
  input through the same `Item` model, which is how the "issues answered by agents" policy reaches
  the planning infrastructure. A plan's frontmatter gets `issues` and `prs` links, written by the
  tool and read by `plans.py refs`.
- **One inbox**: `inbox` answers "what is waiting for me": my PRs with failing checks or new review
  comments, PRs awaiting my review, issues the owner labelled, a release in flight, plans filed for
  the repo in hand. `plans.py absorb` is the same idea for plans; the two should share the index
  format.
- **Herdr**: the PR window and the panel read the cache and the inbox file, with no launch while
  they are open. The focused terminal's `cwd` and branch find the cached PR of that branch. The sync
  is the only process, started rarely. [UNVERIFIED: the cold start of a Python CLI with pydantic on
  Windows, which sets how rarely that can be; measure before choosing a cadence.]
- **The Herdr rule about private sessions applies**: the window shows the focused terminal's
  session, which may be private, so nothing seen there goes into a file or a commit.

## Skills or MCP: the reasoning

The user's argument: FastMCP's tool search and call abstractions can keep a large capability set
from bloating a session, where skills might struggle to expose it in frontmatter descriptions.

**Where it is true.** Every skill puts its name and description in every session, and the listing
has a budget that already truncates (agent-skills has a plan on exactly that). Many skills means
many descriptions. That is a real cost, and a tool-search layer removes it for MCP tools.

**Where it does not apply here.** The cost is per skill, not per capability. One router skill with
`guide <moment>` pays for one listing entry and then loads each moment's file only when reached,
which is how plan-conveyor covers ten moments with one description. The same CLI's `--help` and
`guide` are progressive disclosure too. So breadth alone is not a reason for MCP unless the surface
is cut into many skills, which this plan does not do.

**Two layers already solve the listing problem for MCP, and they should not stack.** Claude Code
defers MCP tool schemas behind its own tool search (visible in this very session as deferred tools,
and documented with an `ENABLE_TOOL_SEARCH` setting; Copilot CLI documents a tool search too).
FastMCP 3.1 and later adds a server-side transform that replaces the listing with `search_tools` and
`call_tool` (BM25 or regex). Under a harness that already defers, the second is a redundant hop; it
costs a search step and `call_tool` takes an untyped argument dictionary, so validation moves from
the harness to the server. It earns its place only for a harness with no deferral of its own.

**What MCP does add**, ranked by how much it matters in this setup:

1. **Typed arguments, so no quoting.** On Windows PowerShell this is where commands fail: the global
   rules spend paragraphs on here-strings, `-F -` and `$` expansion. A tool taking
   `commit(subject, body, trailers, paths)` has no shell to quote for. A CLI that takes
   `--body-file` removes most of it and costs one more write call. This is the strongest argument.
2. **A permission surface per operation**, with `readOnlyHint` and `destructiveHint`. The repo
   already generates Bash permission rules for the CLIs it knows from `cli-allowlist/tools.toml`,
   and its rule is that there is **one source per rule**, so an MCP server would be a second one to
   keep in step.
3. **A warm process**: a stdio server pays the Python and pydantic import once per session, not on
   every call, and can hold an index. Worth it only if the cold start is measured and matters.
4. **Progress and asking the user inside a tool** (elicitation). [UNVERIFIED: which harnesses here
   support it, and whether it is stable.]

**What it does not do**: it does not save turns (an MCP call is a tool call like a Bash call), it
does not remove the library or the CLI, and it adds an approval step that a corporate policy may
forbid.

**Recommendation.** Library, then CLI, then one router skill, in that order; this is the baseline
and has to work alone. **Add the MCP adapter, over the same functions, when one of three measured
things is true**: (a) transcripts show quoting or argument failures on these commands at a rate that
matters (session-bash-audit can count them), (b) the CLI's cold start is measured above about half a
second a call, or (c) the Herdr window wants a resident local process anyway. Local stdio only, no
remote server. If it is built: about ten tools, **read tools and write tools separate** so the
annotations are true, results as the same Markdown the cache holds, the untrusted-text marker on
anything from a stranger, and FastMCP's search transform **off** under Claude Code (test the two
together before enabling it for another harness). The vocabulary rule is respected: MCP is one of
the three admissible carriers, and the skill stays the only place judgement lives.

## Staging

1. **Decide**: the questions below. Nothing is built before the shape is agreed.
2. **First slice, what the replay needs**: a skill with a stdlib script (the shape settled in the
   questions below), whose functions are importable and do no I/O at their edges: the description
   and item models, `commit`, `describe`, `check`, `squash` (with a synthetic mode that builds a
   description from a bundle's old commits), the GitHub read cache for PRs, and `release-herald`
   reading the structured block. The 25 to 40 replay PRs are its first test.
3. **Push, CI and merge**: the flow policies, the gate evidence, the CI check on the head SHA,
   merge, the repo-tasks wrappers and `gitflow.feature-finish` taking a checked file. One repo-tasks
   release.
4. **Sync and inbox**, then the Herdr feed (measure the cold start first).
5. **Other remotes**: the credential store answer, then Jira through `httpx2`.
6. **MCP adapter**, if a trigger in the section above fires.
7. **Notifications and Discussions**, then mail if anything is left that they do not cover.

Each stage ends with the skills updated and re-installed, and the old scripts calling the library
where it now owns a piece.

### Where it stands (2026-12-21)

Stage 2 is built as the `pr-scribe` skill, and part of stage 3 with it: `describe`, `seal`, `check`,
`squash`, the PR cache and history, `gate run` evidence, `open`, `update`, and `merge` that waits
for the checks on the exact head SHA. A release is described by `describe --rollup`, which carries
over what its PRs declared and refuses to say less. `release-herald` reads the sealed block
(`read_prs`), and a unit test feeds it a description pr-scribe sealed. It was tried end to end on
two public throwaway repositories (gitflow with a release PR and a tag, and trunk with a failing CI
run and a fix to an open PR), and `skills/pr-scribe/references/trials.md` records what each reading
found. Not yet done from stage 3: the repo-tasks wrappers, `gitflow.feature-finish` taking a checked
file, the flow policy as one object (flow is detected by herald, not by pr-scribe), and `commit` as
its own command beyond `commit-check`. Stages 4 to 7 are untouched. The replay of the Herdr move (25
to 40 PRs, `--synthetic`) has not been run.

## Open questions

- [NEEDS CLARIFICATION: **how many skills, and where the shared code sits.** The user named three
  ("the pr and release and commit skills"). `release-herald` is the release one and exists. Commit
  and PR share one core (the message structure, the trailers, the checker, the evidence record), and
  a skill installs alone, so two skills over one core means either the code is copied into both,
  which is the drift this repo's rules exist to prevent, or the core is an installed package both
  call, which this repo cannot hold. Options: (a) **one skill for commit and PR** with one script
  and `guide` moments, `release-herald` beside it reading its block (recommended for the first
  slice: no copy, no package, triggers do not contend because both are "writing and checking a
  change message"); (b) two skills with the shared module copied and a test that fails on drift, as
  Herdr's shared mod code already does; (c) the package first. The name follows the choice, with the
  domain first (`commit-`, `pr-`) per this repo's naming rule; `pr-scribe` and `commit-scribe` if
  two, and one name such as `change-scribe` if one.]
- [NEEDS CLARIFICATION: **where a package lives, if it comes.** Not here (this repo is "not a
  library"). Recommended: its own repo stamped by scaffoldapy, with the skills staying here. Public
  or private from the start? Public needs the confidentiality scan before the first push, and
  corporate-specific behaviour stays out of it either way. Deferred until the first slice shows
  whether a stdlib script is outgrown.]
- [NEEDS CLARIFICATION: **`httpx2` as the family default.** It exists and is maintained by Pydantic;
  the conventions skill says `httpx`. If `httpx2` is meant, the conventions skill and its rationale
  change in the same commit as the first use. Not needed by the first slice (`gh` is the
  transport).]
- [DECISION: **package from day one** was recommended earlier in this plan, on the evidence of two
  large single-file scripts. The user's instruction to develop here and "not a must from the start"
  turn it into: **start as skills with stdlib scripts, keep the logic in importable functions with
  no I/O at the edges, and decide on a package when a second consumer or the first non-`gh` remote
  arrives.** The "Packaging" section above is the target shape, not the first step.]
- [NEEDS CLARIFICATION: **the corporate target.** Which hosts and systems are real (GitHub
  Enterprise Server, Jira Data Center or Cloud, another forge), whether a user-installed Python tool
  and an MCP server are allowed there at all, and whether the machine reaches PyPI. Answer without
  naming the employer in any file of a public repo; the design needs the shape, not the name.]
- [NEEDS CLARIFICATION: **who may merge**, proposed above.]
- [NEEDS CLARIFICATION: **the pending credential-store plan** is filed for power-user-linux-setup,
  whose next session is offered it by `absorb`; the Jira remote needs its answer, so say whether to
  absorb it there now.]
- [UNVERIFIED: the FastMCP version the author's MCP servers pin, and whether it is 3.1 or later,
  which the search transform needs.]
- [UNVERIFIED: that a managed Claude Code organisation can forbid MCP servers while allowing shell
  commands, which is what "the CLI alone has to be enough" assumes. The managed-MCP page is in the
  research library.]
