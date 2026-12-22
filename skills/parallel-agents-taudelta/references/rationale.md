# Why the rules are what they are

Most of these were worked out in one private project of the author's that ran agents in worktrees
for weeks, then made general on 2026-12-22. "Measured" means counted from Claude Code transcripts on
the author's Windows machine over the 30 days to that date: 619 subagents, 131 sessions. Your
numbers will differ.

## Why a skill, and why only for Claude Code

The user, 2026-12-22: "can you make the parallel agents a user wide skill? it should apply to
everything we do with claude or other harnesses (keep it just for claude for now)". The parameters,
defaults and worktree behaviour below are Claude Code's. Codex, Copilot and Antigravity each have
their own, and none was tried.

## Subagents or sessions

- The user, 2026-12-22: "orchestrate across repos with sessions instead of subagents", and "forcing
  the harnesses to never use subagents might be swimming against the current, i.e. their training".
- A subagent starts in the parent's working directory with the parent's instruction files
  ([Claude Code docs](https://code.claude.com/docs/en/sub-agents)).
- One agent over several repos, or one run per repo with no contact between them
  ([WideSWE](https://arxiv.org/abs/2609.33382), 89 tasks): separate runs did better on bug fixes
  (45% against 34%), the single agent on features (43% against 32%), and separate runs used 3.1
  times the requests. In 48 of 69 failed tasks at least one repo was right and another was not. That
  is the reason every brief carries the whole contract. No coordinator was tested.
- A written contract with one session per repo, in one
  [migration over 350 repos](https://arxiv.org/abs/2612.06202): 81% passed on the first round. There
  was nothing to compare it with.

## Model and effort

- Measured: of 101 general-purpose subagents started by Opus sessions, 100 named no model and so ran
  on Opus. Choosing on every launch is a step that gets skipped, so the default does the work and
  the list covers the exceptions.
- The order Claude Code uses is the call, then the agent's definition, then the environment
  variable, then the session. A value in the call therefore beats the default, including one copied
  from an old brief.
- Medium: Anthropic's [effort page](https://platform.claude.com/docs/en/build-with-claude/effort)
  gives it as the default and starting point for Sonnet 5.6, Opus 5.6 and Haiku 5.5. In the project
  above, on Sonnet 5.5, test runs errored equally often at medium (31% of 2,085) and high (32% of
  3,353). The tasks differed, so that shows no sign that high helped, not that the two are equal.
  There was no Sonnet 5.6 data yet.
- `CLAUDE_CODE_SUBAGENT_MODEL_FORCE` is not recommended: it would block a deliberate stronger
  choice.
- The environment variables don't reach everything. Explore and Plan ignore the model one, and forks
  keep the session's model and effort.

## The brief

- **"Start no agents of your own"**: in September 2026 six research agents became twelve, the
  session hit its usage limit, and seven stopped partway. By default Claude Code lets subagents nest
  three deep. `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH=1` turns nesting off for everybody; the line in
  the brief does it for one job.
- **`--no-optional-locks`**: a plain `git status` takes the index lock, and a merge running beside
  it failed on `git add`.
- **A scratch subfolder each**: two agents wrote a script with the same name in the shared folder
  and ran each other's code.
- **A timeout and a cap**: one script used about 40 GB of memory and starved every other session.
- **Leave to disagree**: the user, 2026-12-12: "my guidance is not law. if you believe things don't
  fit well, push back or propose other things".

## Several at once

- **Four**: the user, 2026-12-19: "four agents at a time is enough, we're burning tokens faster than
  i thought". On "at once": a driver had counted finished agents against a limit of ten and stopped
  early.
- **Shared lists**: ten merges had 85 conflict hunks, 52 of them in nine files that every branch
  added to. Those became folders with one file per entry.
- **Don't ask for progress**:
  [Garg, on Martin Fowler's site](https://martinfowler.com/articles/orchestrator-tax.html), found
  that polling a subagent pulled in tens of thousands of tokens. One person's session, not a study.
- **The shared machine**: ten agents each running the full suite on a 20-thread machine made it
  unusable and crashed test workers with memory errors.
- **Plans, not chat**: the user, 2026-12-12: "use the plan conveyor for inter-agent communication".

## Worktrees

- The base branch, `.worktreeinclude` and the clean-up are from
  [Claude Code's worktree page](https://code.claude.com/docs/en/worktrees), read 2026-12-22.
- What is shared was tried in a scratch repo on 2026-12-22: a stash made in a worktree shows in the
  main checkout and not in a clone, and a second checkout of the same branch is refused.
- **Worktrees or clones**: a separate clone keeps stashes, config and mistakes to itself, but its
  commits are visible only after a push and a fetch, and it needs its own disk and setup. With one
  session per repo there is seldom a need for either.
- **Clean-up is asked for**: one project had 78 left behind. Ignored files in a worktree are lost
  with it and no git check reports them.

## Merging

- `git merge-tree --write-tree` was tried in the same scratch repo: exit 1 with the file named, and
  the checkout untouched.
- **One open pull request**: in [33,596 agent pull requests](https://arxiv.org/abs/2607.04697), 79%
  were open at the same time as another. Of overlapping pairs, 20% conflicted when one agent wrote
  both and 42% when two did. GitHub's merge queue needs an organization, so a personal account can't
  lean on it.

## Across repos

The first job run this way began on 2026-12-22: two skills, the release tasks that call them, and a
repository released with both. One driver, one new session per repo. Its driver reported these while
setting it up, and each was checked against its files:

- **What a contract holds**: names and formats were not enough. It also had to fix exit codes, how
  one program finds the other, what happens when the other is missing, and what must pass with no
  hand edit.
- **One file, not copies**: this skill first said to put the whole contract in every brief. That
  made four copies of one text, and absorbing a brief moves it into a repo the driver may not edit,
  so "update every brief" could not be done. A session can read the driver's file at its path. Not
  tried yet.
- **Building at once**: "the provider merges first" left the other side idle. With names, flags and
  exit codes fixed, it could start against a fake script.
- **Releases**: nothing said who may release the provider's package. That job said nobody, and
  pinned a commit.

Starting and messaging sessions was tried the same day with a throwaway one: `claude --bg` started
it from a script, it messaged the session that started it, and a message woke it again once idle.

**Showing sessions**: the user, 2026-12-22: "i want to see things evolving as they happen if other
sessions are popping up, i don't want hidden sessions". Two sessions had been started with
`claude --bg` and appeared nowhere in Herdr, which lists terminals. A tab running
`claude attach <id>` shows the session with its live status, and closing it leaves the session
running. Starting the session inside a Herdr tab instead was not chosen: closing that tab would end
it, and it would not move into its own worktree by itself.
