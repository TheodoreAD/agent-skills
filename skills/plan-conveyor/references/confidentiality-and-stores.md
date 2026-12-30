# Confidentiality, pushing and syncing stores

Read when the moment in the title arrives; SKILL.md keeps the rules for every turn.

## Contents

- [Never let a client's identity reach a repo you publish](#never-let-a-clients-identity-reach-a-repo-you-publish)
  - [Pushing a store: `push`, not `git push`](#pushing-a-store-push-not-git-push)
  - [Several machines: `join` once, then `sync`](#several-machines-join-once-then-sync)

## Never let a client's identity reach a repo you publish

The store exists because work repos can't hold plans. The mirror image of that is the rule that
matters more: **a plan committed to a repo you publish must not name the client, employer, project
or repo it came from.** Not the org, not the internal project name, not the work email address, not
the ticket prefix. A plan about work for someone else can still be written — describe the shape ("a
work root with a `<project>/<repo>` hierarchy", "a client repo under review pressure") and keep the
specifics in the store, where they belong.

**Run `python3 <path> scan --mode outgoing` before every push to a repo that is or might become
public.** It reads exactly what the push would publish, `@{upstream}..HEAD`, or for a branch without
an upstream whatever no branch of that remote holds; every branch on a repo's first push. So a repo
whose old, already-owned hits make `--mode history` fail on every run can still be checked for what
is new. That is the one scan per push the user made the gate on 2026-11-29: the per-commit
`--mode staged` it replaces was skipped in two measured sessions of 13 and 14 commits.
`--mode staged` still checks one commit before it is made, and `--mode history --commits <sha> …`
checks a session's own commits after the fact, without what it merged in. `absorb --apply` into a
published repo scans what it just took and lists the lines to redact before the commit, exiting 1.
Each exits non-zero on a hit. The terms come from the machine — every root, project and repo name
under `projects_root` that is not under a `public_roots` entry, each root name also split into its
organisation (so the client behind `<org>.com-<host>-<team>` is caught in an `@<org>.com` address
too), plus `[private] extra` — so a newly cloned client is covered with nothing to maintain, and the
list itself never has to be written into a public repo.

`[private] extra` is not optional decoration: an employer with no repo on this machine has no
directory to derive from, and is invisible to the scan until someone adds it.

**So are the names of your private repositories on GitHub**, whether a folder here holds them or
not: `scan` asks `gh` for them, keeps the list for a day, and matches each as a whole word. A scan
of one of those repositories leaves them out. Without network or login it goes on with the list it
had, or without one, and prints `not checked:` with why: read that line, since a clean result then
says nothing about them. Except a name that is an ordinary word in `[private] ignore`; `plans`,
`notes`, `docs` and a few like them are excepted already. Confirmed 2026-12-27: a public repo named
private repositories on dozens of lines, and every push scanned clean.

**This machine's own hostname and OS username are terms too**, since the global rule forbids them in
a published repo as firmly as a client's name. A generic account such as `root` or `runner` is
skipped. Confirmed 2026-11-27: a plan for a public repo carried the machine's hostname in a
`--host <name>` line, and both `--mode staged` and `--mode tree` reported 0 hits. **Another
machine's names cannot be derived here**, so put them in `[private] extra`: the username on your
other OS, a remote host's name. They are never read out of `~/.ssh/config`.

**To check something before it enters a repository**, such as a draft, a pasted transcript, or a
file about to be filed into a store, pass it straight to `scan --path <file or directory>`. Outside
any repository it is read as a plain tree. `--list-terms` prints only the terms on stdout, with its
count on stderr, so its output is safe as a pattern file.

**The scan judges by where the write lands.** In a repo under a `contractor` root, that client's own
names and its own `[private_terms]` list may appear — they move freely between its repos — while
every other client's names and terms are hits, and so are the names of your private repos, which may
appear in your own plans but never in a client's. Everywhere else, every client's names and terms
are hits. Each client's list is asked during onboarding (`private_terms.<root>`), so a ticket prefix
or email domain is covered without a directory to derive it from.

**Secrets are always scanned for**, whatever the machine's classification and with no ignore list:
private key headers and the documented token shapes of AWS, GitHub, Slack, Anthropic, OpenAI and
Google. A hit is reported as `[secret: <kind>]` with the token redacted from the line. Remove it,
and rotate it if it was ever pushed. An onboarded machine with no private names still runs the scan
for secrets alone.

Only a **collection** name is split into its organisation. A directory under `projects_root` that is
itself a repository contributes its whole name and nothing else — splitting it is how ordinary words
enter the term list, and a gate that flags "repo" in every document is a gate that gets switched
off.

**Never hand-roll the pattern for an audit.** `scan --list-terms` prints the list the scanner
derives; `scan --mode history` is the audit. A regex written by hand is a narrower list whose edges
you cannot see, and it will look like a clean result. Confirmed live 2026-08-29: a repo was surveyed
with a hand-written alternation covering the addresses already known about, declared clean apart
from those, purged — and the scanner then found an employer's name in that repo's first two commits
from 2021, in four branches, because the hand-written pattern omitted one work root the derived list
had all along.

Failure modes to handle correctly:

- **A generic hit.** A work repo named `tools` or `settings` matches ordinary English. Put that one
  name in the config's `[private] ignore` list — never widen `public_roots`, which silences a whole
  organisation's worth of names to fix one word.
- **A public project whose owner is also one of your work roots.** Naming the project is harmless,
  and naming its owner tells who you work for, so the scan stops on it. Describe the project without
  the owner, by its command or a phrase from its documentation, and say that a name is left out on
  purpose. Never put it on `ignore`: that would silence every real hit on that organisation too.
- **Writing about a hit reintroduces it.** A plan explaining what leaked, a rationale page using a
  real name as an example, a commit message quoting the offending line — each puts the term straight
  back into the tree the scan just cleared. Measured three times in one session, 2026-08-29, each
  caught by `--mode staged` before the commit. Reference the thing by where it lives — the commits
  and the `scan --mode history` command that print it — not by quoting it.
- **A hit in pushed history.** `--mode history` scans every commit. Redacting the working tree does
  not remove anything from a published repo; purging history means a force-push and a support
  request, and it is the user's call, not an edit to make quietly. Report it, name the commits,
  stop.
- **A path the scan could not read.** `--mode tree` enumerates with `git ls-files`, and a nested
  checkout — a linked worktree under `.claude/worktrees/`, a submodule — comes back as one directory
  entry rather than as its files. Those paths are listed under the hit count and are **not** covered
  by it; each is a repository of its own, scanned by pointing `--path` at it. `--mode staged` and
  `--mode history` read git's own output and are unaffected, which is the reason the pre-commit rule
  above calls staged rather than tree.

Confirmed live 2026-08-28: this repo had already published a plan whose measurement table listed six
employer/client root directory names, plus one client's internal `<project>/<repo>` path — written
by an agent with no rule telling it not to, into a repo whose own README advertises it as public.

### Pushing a store: `push`, not `git push`

```shell
python3 <path> push             # scan the outgoing commits, then push
python3 <path> push --dry-run   # scan and report, publish nothing
```

**It scans the range the push would publish — not the working tree.** A push ships commits, so a
plan that named a client and was reworded afterwards leaves a clean tree behind a dirty history, and
that is precisely what `--mode tree` cannot see. On a branch with no upstream, what no branch of the
remote holds is outgoing, and a store's first push scans `--all`.

**It publishes the commit it scanned, not whatever `HEAD` has become.** The tip is read once and
pushed by SHA, so a commit another session lands mid-push stays local for the next push, which scans
it; the output says when that happened. Until 2026-09-28 a bare `git push` ran after the scan, so
such a commit went out unscanned.

**It lists every outgoing commit before pushing**, so a commit you did not make is on screen before
it is published rather than found in `git log` afterwards. A failed push prints git's own error.

**Another session's commit is named, never a reason to stop or ask.** A store is a shared log that
every session commits into and pushes wholesale, and its commits are scanned like yours, so the home
instructions' "ask before your push publishes a commit you did not make" does not apply to a store
push. Mention the foreign commits in your report so the user knows what went out. Decided by the
user 2026-09-28, after asking per commit was weighed as friction with nothing to protect.

On a hit it **refuses and publishes nothing**, naming the lines. A push cannot be taken back by a
later edit: the content stays in the history, and a repo's history is as readable as its tip.

Measured 2026-09-22: **101 pushes to a plans store, 32 of them (32%) with no `scan` anywhere in the
eight calls before.** The rule had been stated in the store's own README, which is read once at
install time and never again at the moment it applies. This is a command rather than a git hook on
purpose — an agent should know what to run, not be corrected behind its back by something it cannot
see.

It pushes only a store, only to a remote that store already has, and it never adds one. A store with
no remote is reported as nothing to push, which is the documented and permanent state of the
sensitive tier rather than a problem to fix.

### Several machines: `join` once, then `sync`

**One `sync` key per machine decides whether anything reaches a remote**, and a remote's presence
implies nothing. `off` is the default, so a store with no remote is a complete setup and nobody has
to create one. `install --explain` asks; put the question to the user and record the answer with
`config set sync <mode>`.

| `sync`   | what happens                                                                                                        |
| -------- | ------------------------------------------------------------------------------------------------------------------- |
| `off`    | nothing reaches the network; `sync` and `push` say the machine is local-only                                        |
| `manual` | `sync` fetches, merges and pushes when run; `absorb` warns when the store was last fetched a day ago or more        |
| `auto`   | `commit` of a store-held plan syncs straight after (`--no-sync` keeps one local); `absorb` fetches and merges first |

**Joining a remote is done once per machine, on a URL the user has confirmed.** The user creates an
empty private repository anywhere git can reach — any host, a bare repository on a NAS — and gives
you its URL. Show it back to them, then:

```shell
python3 <path> join <url> --dry-run   # each side's plans, every conflict, what will be published
python3 <path> join <url>             # after the user has seen that and said yes
python3 <path> sync                   # publishes this machine's commits, behind the scan
```

`join` never loses a plan. An absent store is cloned. **A store that already holds plans is merged
with the remote's history rather than replaced by it**, every local commit kept, and it takes the
remote's branch name first so the first push does not create a second branch. A store already tied
to a different remote is refused with both URLs named, since which one is right is the user's call.
An uncommitted plan the remote also has stops the join until it is committed. On a work device the
URL must be covered by `sanctioned_remotes`. The sensitive store never joins anything. Its output
opens with the machine's `device`, and the dry run flags any two paths that differ only in letter
case: two files on Linux, one on Windows or macOS, where a plan would silently go missing. Rename
one before joining.

**What a merge settles on its own, keeping every side's content**, and what it does not:

- **`repos.toml`** is merged by repository identity, never by git's line merge, which reports
  adjacent links as a conflict and merges one repository spelled in two letter cases into two
  folders without a word. When one repository is linked to two folders, the remote's folder is kept
  and this machine's plans move into it.
- **The generated `README.md` and `.gitattributes`** keep the remote's copy.
- **An edit against a deletion** keeps the edit. This is `absorb --apply` on one machine while the
  other edits the filed plan.
- **One date and topic filed on both machines** keeps both, this machine's renamed with `-local`.
- **One plan edited on both machines** gets `updated:` set to the later date, since every edit
  rewrites that line, and the rest is merged with `git merge-file`.
- **Anything else aborts the merge and changes nothing.** Every session on the machine shares the
  store's working tree, so a store left mid-merge would block all of them. The output names each
  unresolved path: edit it on one machine, sync that one, then sync the other.

Another session's staged work postpones the merge rather than failing it, because `git merge`
refuses while the shared index differs from `HEAD`. The push after a merge scans the merge commit
too: plain `git log -p` prints no diff for one, so text written while resolving a conflict by hand
was invisible to the scan until `--cc` was added, 2026-11-25.

**Merge, never rebase**, for the reason the shared tree gives: a rebase rewrites commits another
session on the machine may be about to push. And **never a timer or a git hook**: a background merge
can land while a session is midway through committing into the shared index. Inside the commands it
shows up in their output.

**Every file `plans.py` writes is LF on every OS, and each store's `.gitattributes` holds that
line.** Python writes CRLF on Windows unless told not to, and Git for Windows' installer sets
`core.autocrlf = true`; a plan committed CRLF from one machine differs on every line from the same
plan written on another, and every edit both make then conflicts across the whole file.

`_attachments/` does not travel. It is kept out of git on purpose, so a plan synced to another
machine can name a local attachment that is not there. `doctor` lists those under "local attachments
not on this machine", apart from its problems: the file is safe where it was attached, and the
section only says which machine to read it on.
