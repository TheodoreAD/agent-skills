# Setting a machine up, routing, doctor and upgrades

Read when the moment in the title arrives; SKILL.md keeps the rules for every turn.

## Contents

- [Where a plan file goes](#where-a-plan-file-goes)
  - [First: what does this machine hold, and what is each root?](#first-what-does-this-machine-hold-and-what-is-each-root)
  - [On a contractor device, the store is two repositories](#on-a-contractor-device-the-store-is-two-repositories)
  - [Whose repo is it? Ask the remote, not the directory](#whose-repo-is-it-ask-the-remote-not-the-directory)
  - [Environment assumptions, and setting them up](#environment-assumptions-and-setting-them-up)
  - [What the projects tree has to look like](#what-the-projects-tree-has-to-look-like)
  - [Is this machine set up, and what is in it](#is-this-machine-set-up-and-what-is-in-it)
  - [After upgrading this skill: bring the plans up to the standard](#after-upgrading-this-skill-bring-the-plans-up-to-the-standard)

## Where a plan file goes

A plan normally lives in the repo it describes. That is unavailable in most employer and client
repos — a `plans/` directory is not yours to add there — so there are three routes, and which one a
repo uses is **configuration, never a judgement call made per session**:

| route     | plans live in                                         | for                                    |
| --------- | ----------------------------------------------------- | -------------------------------------- |
| **repo**  | `<repo>/plans/`, committed with the code              | a repo you own                         |
| **store** | `<the store for its tier>/<path under projects root>` | a repo that can't hold its own plans   |
| **both**  | reads both, writes one                                | a repo mid-switch, in either direction |

**Which store folder holds a repository's plans is recorded, not derived from where a clone sits.**
Each store keeps a `repos.toml` linking a repository's identity (its `origin` remote as
`<host>/<owner>/<repo>`, or `local:<first commit>` with no remote) to a folder. Every clone of the
repository — parallel checkouts in wrapper directories, a second copy for tests — reads and writes
that one folder. **On a classified machine a repository with no link yet gets a folder named after
the repository itself**, `<store>/<host>/<owner>/<repo>` (`local/<first commit>` without a remote),
so a store shared by several machines carries none of their directory names; elsewhere it uses its
clone path, `<store>/<root>/<project>/<repo>`. Its first store write records the link, and the name
is only a name. `repo:` in a store-held plan records the identity.

**On a machine with client work, each client's root has a store of its own**, a separate git
repository under `~/plans-clients/<root>` (`client_stores` moves the directory), guarded like the
sensitive store: a remote only where `sanctioned_remotes` covers it. A clone under one client's root
is refused a write into another client's store, so the insulation is physical rather than a naming
convention.

**A store laid out before that is moved with `links rename`** — a dry run listing every linked
folder that is still named after a clone path or still holds a client's plans in the shared
sensitive store, then `links rename --yes`, which moves the folders, their links and their
attachments and commits each store it touched. `doctor` says when there is anything to rename. On a
store several machines sync, run it on one machine and `sync`; the others read the moved folders
through `repos.toml` as soon as they pull.

**When a store write stops with a message about links, follow the message.** Each one says what it
found, why it matters, and the exact commands that resolve it, and ends with "Nothing was written"
and a section of [`references/store-links.md`](store-links.md) with the background. Reading plans
keeps working meanwhile. The four cases are: several remotes and no `origin`, a first push or
renamed remote, a repository linked in both stores, and a clone under a private root reaching a
folder in the shareable store. Put the choice to the user rather than picking one: each is a
statement about which repository a clone is, or where its plans may be published.

**A store written before links existed is moved onto them with `links fix`** — a dry run that sorts
everything into automatic, needs-a-decision and left-alone, then `links fix --yes` for the automatic
group. `doctor` reports what it would do. Nothing moves unless a command says so.

**From a git worktree the mirror is the repository's, not that checkout's** — every worktree of a
repo shares one mirror and one `absorb` queue, so a plan written on a feature branch is visible from
main. A `repo`-routed plan is deliberately **not** redirected: that file travels with the branch it
was committed on, which is already the right answer, so it stays in the worktree's own `plans/`.
`where` prints a `worktree:` line when it applies, because `rel` then names a directory you are not
standing in and unexplained that reads as a bug. Before this, both directions lost plans in silence:
one written from a worktree landed where the main checkout never looks, and one filed _for_ the repo
landed where the worktree never looks.

### First: what does this machine hold, and what is each root?

**`activities` is the first question**, one or several of `public` (your own public work), `private`
(your own private work: names may appear in other plans, contents may not), `contractor` (client
work, each client's root insulated from every other) and `corporate` (one organisation owns
everything; it must stand alone). It replaces `device`, which it derives: `corporate` is a `work`
device, any set holding `contractor` a `contractor` one, and `public`/`private` alone a `personal`
one.

**Then every root is classified, on every machine**, because root names are local and no two
machines have to share them:

- `ownership.<root>` — `own` (an account you own; its repos may keep plans in-repo, chosen per repo)
  or `shared` (an organisation you contribute to; plans go to the store).
- `activity.<root>` — one of the machine's activities, asked only where it is not implied. A
  `shared` root is `public` (open source), `private`, or `contractor` for a client. An `own` root is
  **not asked**: your account holds public and private repos side by side, so visibility is per
  repo, not per root — except on a machine with client work, where an account made for one client is
  possible and answers `contractor`. Not asked at all on a corporate machine.

**The classification decides `public_roots` and `shareable_roots`**, which are then not asked:
`public`, `private` and `corporate` roots may be named elsewhere and keep their store plans in the
half that may have a remote; a `contractor` root never. **An unclassified root is treated
cautiously** — kept out of both — until the user says what it is, and `doctor` reports it.

**On a flat layout, every repo straight under `projects_root`, each repo is its own root** and is
asked the same two questions as `ownership.<repo>` and `activity.<repo>`, so a client's repo cloned
there gets a compartment and a store of its own. Until 2026-11-27 such a machine was asked
`public_roots` and `shareable_roots` instead, which decide visibility and nothing else. `doctor`
counts those open questions rather than listing them.

The three machine shapes that follow from `activities`:

| `device`                   | the machine holds                                    | the store                                              |
| -------------------------- | ---------------------------------------------------- | ------------------------------------------------------ |
| **`contractor`** (default) | several parties' work plus your own repos            | **two**, split by sensitivity, plus **one per client** |
| **`personal`**             | only your own work, public and private               | **one**, which may have a remote; nothing guarded      |
| **`work`**                 | one organisation — an employer-issued or corp device | **one**, with no tier, pushing only where sanctioned   |

**A personal machine has nothing to keep apart**, so there is no sensitive store and no
`sanctioned_remotes` question: a private repo's plans sit beside public ones in the store you sync
between your machines, and `scan` still guards what reaches a published repo. Added 2026-11-25, when
the user asked what `~/plans-sensitive` was for on a machine holding no client work.

**A work device has no boundary for a tier to draw**, so the split would be an empty directory every
command still reasons about. `sensitive_store` and `shareable_roots` stop applying, and `install`
asks about neither.

**Nothing there prints a tier, and that is the point rather than tidiness.** "Sensitive" is a
_relative_ classification — it means "must not go where the other tier goes" — so on a machine with
one store there is nothing for it to be relative to, and printing it stated a property of the
material nobody had claimed. `doctor`, `list`, `where` and `config` name no tier on a work device,
and `--json` reports `tier: null` rather than a word a reader would have to interpret.

**It also has a default, which a contractor device deliberately does not.** Everything on a
corporate machine belongs to one organisation, and an organisation has its own work tracker — so an
unmatched repo goes to the **store**, and the carve-out is the user's own repos, matched by
`own_accounts` against the remote rather than by host. That is what makes it work on a GitHub
Enterprise instance, where your repos and the employer's sit on the same hostname and only the
account tells them apart. `where` names the fallback it used (`work device default`, or
`work device, your own account`), so the answer is never silent. Setting `default` overrides it.

**What does not relax is the remote check — but it asks a different question.** Pushing an
employer's internal work to a personal remote does not become acceptable because the machine holds
one organisation's work, so the single store is the **guarded** one. What changed is that the check
asks _which_ remote rather than _whether_ there is one: a destination you have recorded is silent,
and anything else is reported.

```shell
python3 <path> config set sanctioned_remotes '["<host>/<owner>"]'   # where the store may push
```

An entry is `<host>/<owner>`, `<host>/<owner>/<repo>`, `<host>/` for a whole instance, or a path
beginning with `/` or `~` for a drive or a NAS — matched against the remote's parsed identity, so
the ssh, scp-like and https spellings of one destination all answer the same. **A bare account name
is refused**, in code: `own_accounts` matches a name on any host deliberately, which is what makes
one entry cover github.com and an enterprise instance, and reusing that shape here is precisely the
hole — it cannot tell your account on the corporate host from the same name on a public one, and
only one of those is inside the boundary.

With the key unset, every remote on the guarded store is reported, as before; the message now
carries the line that answers it, so it is a decision made once rather than a warning learned and
skipped. **The check reads a URL and nothing else** — whether the repository you push to is private
needs a network call this script does not make, so making it private stays your step.

[PITFALL: **the default is `contractor` because the two mistakes cost differently.** Guessing
`contractor` on a single-employer machine costs an unused directory and a line of output. Guessing
`work` on a machine that does hold several parties' work puts client plans in a store the user
believes is safe to push. The default follows the failure that cannot leak, so a machine nobody
configured is never the dangerous one.]

### On a contractor device, the store is two repositories

| tier          | holds                                           | remote                    |
| ------------- | ----------------------------------------------- | ------------------------- |
| **shareable** | `_unscoped/` and the roots in `shareable_roots` | allowed — usually private |
| **sensitive** | every other root: employer and client work      | **none**                  |

Both are ordinary git repositories with **full history**, so retirement, `archive` and the
commit-immediately rule work identically in either. Nothing about the plan format, the status
vocabulary or the tags changes with the tier.

**Both are created mode `0700` — a free default, not a protection to rely on.** The tier decides
what may leave the machine; the mode only narrows who on the machine can read it, and it is set
because it costs nothing: a umask can only narrow a mode passed to `mkdir`, and Windows ignores the
argument, so there is no branch and nothing to configure.

Nothing checks it afterwards, and that is deliberate. **This corpus assumes a single-user machine**,
where there is no second person for the mode to protect against — and a check would have fired on
every Windows run, where the concept does not exist, telling the reader to run a command they do not
have. A store you move, restore from a backup or create by hand keeps whatever mode it arrives with;
if you are on a shared machine and that matters to you, `chmod 700` it yourself, because this skill
will not notice either way.

**You never pick a tier.** A root's tier follows from `shareable_roots` (which defaults to
`public_roots`), and every command resolves it for you — `where` prints it, `new --for` prints it
and the exact `git -C` line to commit with, `archive` searches both. Read what the command tells you
rather than deriving the path.

**The split is structure, not the safety mechanism.** The risk is a client's name inside _any_ file,
not a file inside a client's directory — an unscoped idea or a plan for a personal repo can easily
name work that is not yours to disclose. So the shareable tier is gated on content, like any repo
you publish:

```shell
python3 <path> scan --mode history  --path <the shareable store>   # before the FIRST push
python3 <path> scan --mode outgoing --path <the shareable store>   # before every push after that
```

Both exit non-zero on a hit, and `push` and `sync` run the outgoing scan themselves. The tier
boundary is only what keeps the whole of a client root off a remote in the first place.

**`--mode tree` is not the pre-push gate, and using it as one is the mistake to avoid.** A push
ships **history**, not the working tree, and the two diverge exactly where it matters: a plan that
named a client, was reworded, and was committed again leaves a clean tree and a dirty history, and
the push publishes the history. Confirmed 2026-08-29 while wiring this store's own remote —
`--mode tree` was written into this section as the gate, and the first real push was the thing that
showed it was the wrong question.

The first push is the one moment history mode is cheap to act on: nothing is published, so a hit is
still an edit rather than a purge decision. After that, `--mode outgoing` before every push is what
keeps history clean going forward, and `--mode history` becomes the periodic audit rather than a
gate.

**If you do rewrite, the scan keeps failing until you drop `refs/original/`.** `--mode history`
reads `git log --all -p`, and `git filter-branch` leaves the pre-rewrite refs under
`refs/original/`, which `--all` still walks — so a rewrite that worked reports exactly the hit count
it started with, and reads as though it did nothing. Confirmed 2026-08-29 doing this store's first
push. Check the branch itself before concluding anything, then drop the backup ref and let the old
objects go:

```shell
git -C <store> log <branch> -p | grep -i <term>        # the real answer
git -C <store> update-ref -d refs/original/refs/heads/<branch>
git -C <store> reflog expire --expire=now --all && git -C <store> gc --prune=now
```

Take a copy of the whole directory first. It is the only copy of those plans, and a rewrite is the
one operation in this convention that can lose them.

`shareable_roots` exists as its own key, defaulting to `public_roots`, because the two questions
nearly always agree but are not the same: a root's name may be publishable while its plans are not,
or the reverse. Leave it unset until they actually disagree.

**`[tiers]` answers the same question for one clone** — `"<path under projects_root>" = "shareable"`
or `"sensitive"`, longest prefix winning — for the clone its root's answer is wrong for: a public
library cloned under a client root, a client repo cloned under your own. Set it only when a message
names it, with `config set tiers.<path> <tier>`; declaring a private-root clone shareable is a
statement that nothing private is ever written from it.

**Moving a root between tiers moves no files.** `doctor` reports a mirrored root sitting in the
wrong store and names where it should go; relocating it is a `git mv` in two histories and a
decision about what gets published, so it is never done automatically.

### Whose repo is it? Ask the remote, not the directory

**A directory name is where a clone was filed; its remote is who it belongs to**, and only the
second one stays true when a clone is moved. So `[orgs]` routes by `<host>/<owner>` read from the
repo's own remote, and it is checked **after `[repos]` and before `[roots]`** — the full order is:

| checked | key                      | means                                                 |
| ------- | ------------------------ | ----------------------------------------------------- |
| 1st     | `[repos]` exact path     | this one repository                                   |
| 2nd     | `[orgs]` remote owner    | every clone belonging to that account or organisation |
| 3rd     | the root's `ownership`   | a classified root: decided by ownership, see below    |
| 4th     | longest `[roots]` prefix | every repo filed under that directory                 |
| 5th     | `default`                | the machine's answer for everything unmatched         |
| 6th     | the device fallback      | `work` devices only, see above                        |

**Under a classified root, ownership decides, repo by repo.** A `shared` root's repos — and a clone
of another owner's repo filed under your own root — always go to the store, and a `[repos]` entry
sending one into its own `plans/` is refused. A repo of your own keeps whatever it chose: one that
already has a committed `plans/` stays `repo`, and one that has none makes `where` exit 3 the first
time it gets a plan, asking once whether that repo keeps them in-repo or in the store. Record the
answer with `config set repos.<path> repo` (or `store`). A root-wide `[roots]` rule no longer
answers for repos under a classified root: the user asked 2026-11-25 that it be an explicit choice
for each.

`[orgs]` sits above `[roots]` because the two answer different questions and only one of them is
about the repository. Where they disagree — one clone from somebody else's organisation sitting
under a root routed `repo` — the remote is right and the directory is a coincidence.

**A repo belonging to an organisation you have not decided about is refused a `plans/` directory.**
Organisations keep their own trackers, so a `plans/` directory committed into theirs is a convention
nobody there agreed to, and the commit is visible inside that organisation the moment it is pushed.
`where` exits 3 naming the org and the line that records the answer either way. Two things
deliberately do not trigger it: a repo with **no remote** (local, so nobody could have agreed or
objected — absence of evidence is not evidence), and a machine where **`own_accounts` is unset**,
because with nothing to compare against every owner reads as foreign and the check would fire on
every repo at once, which is how a check gets configured away rather than answered.

```shell
python3 <path> orgs            # every owner on this machine, its route, and who decided it
python3 <path> orgs --repos    # …with each organisation's clones listed
```

It exits 3 when a foreign organisation's repos are routed `repo` with nobody having said so, so it
works as a check and not only as a listing. Like `doctor` and `repos`, its output names employers
and clients: it is for deciding where plans go, never for pasting into a repo you publish.

**`where` exiting 3 is a question, not a failure.** It means no rule covers this repo, or it belongs
to an organisation nobody has decided about. Ask the user which route it should use, then record the
answer. Never pick a side silently: guessing "repo" writes a directory into someone else's
repository, and guessing "store" hides the plan somewhere the user never named.

**Record it with `config set`, never by editing the TOML yourself:**

```shell
python3 <path> config set roots.<root-name> repo         # a whole root
python3 <path> config set repos.<root>/<repo> store      # one repo, beats any root rule
python3 <path> config set orgs.<host>/<owner> store      # every clone of theirs, beats a root rule
python3 <path> config set own_accounts '["<account>"]'   # the accounts that are yours
python3 <path> config set sanctioned_remotes '["<host>/<owner>"]'  # where the guarded store may push
python3 <path> config set default store                  # everything unmatched
python3 <path> config set view.idea_limit 20             # how many ideas a listing shows
```

**Write an `[orgs]` key unquoted on the command line.** The quotes are how it is spelled inside the
TOML file, so copying one out of the config writes a key whose first character is `"` — well-formed
TOML that matches no organisation ever. The script unwraps a quoted name rather than storing it,
because that mistake is otherwise silent.

It preserves every comment in the file — those comments carry the reasoning for each key — replaces
a commented-out example in place, and rejects a value the config's own schema will not accept,
restoring the file rather than leaving it broken. A key's table is whatever precedes its first dot,
so a repo path full of dots stays one key.

```toml
projects_root = "~/projects"
store = "~/plans" # the shareable tier
# sensitive_store = "~/plans-sensitive" # defaults to <store>-sensitive
default = "store" # omit it and an unmatched repo asks instead

public_roots = ["github.com-personal"] # names that may appear in a published repo
# shareable_roots = ["github.com-personal"] # the tier boundary; defaults to public_roots

own_accounts = ["your-account"] # unset = no repo's ownership is checked at all
# sanctioned_remotes = ["git.corp.example/your-account"] # where the guarded store may push

[roots]
"github.com-personal" = "repo" # longest matching prefix wins

[repos] # an exact repo entry beats any root entry
"github.com-acme/legacy-api" = { mode = "both", write = "store" }

[tiers] # one clone's store half, overriding its root's; longest prefix wins
"github.com-acme/vendored-lib" = "shareable"

[orgs] # by remote owner; beats [roots], loses to [repos]
"github.com/acme-corp" = "store"
```

### Environment assumptions, and setting them up

`$PLANS_HOME` (default `~/plans`) is the shareable store and `$PLANS_SENSITIVE_HOME` (default
`<store>-sensitive`) the other half — pinning the first pins both, since the second derives from it;
`projects_root` (default `~/projects`) is the root the mirrored paths are relative to;
`$PLAN_CONVEYOR_CONFIG` overrides the config location.

**This skill was called `plan-docs` until 2026-09-27**, and both halves of that name were derived
from it: the config directory and the override variable. A config still at
`~/.config/plan-docs/config.toml`, or named only by `$PLAN_DOCS_CONFIG`, **stops every command**
with the move to make, rather than being read or ignored. Ignoring it is the dangerous option: the
writers lay down a skeleton over an absent config, so the next run would answer with an empty one
and drop the `[private] extra` terms that `scan` cannot derive from directory names. Both were read,
with a note, until 2026-09-28. The other two variables, `$PLAN_CONVEYOR_SESSION_REPO` and
`$PLAN_CONVEYOR_DEVICE`, kept the old prefix until that day and still accept it, since neither
guards a file.

**The config is per-machine, not per-user, and is deliberately not version-controlled.** It maps the
repos that happen to be cloned on _this_ box to routes, so it says nothing meaningful anywhere else
— a second machine with a different set of clones needs a different file, not a copy of this one. Do
not propose committing it to a repo or syncing it; losing it costs one `install` and one pass of
`config set`, which is cheaper than maintaining a shared file that is wrong on every machine but
one.

**Setting up a machine is a walkthrough, and you run it.** The script never prompts — it has to keep
working when a human runs it by hand, and an interactive prompt inside an agent's Bash call hangs
with nothing to type into. So the decisions are printed as data and **you** are the interactive
surface:

1. `python3 <path> install --explain` — what it would create, then one block per decision, each with
   whether and when it was **answered**, what it is, what is currently set, what it would suggest,
   and what it costs to get wrong. Writes nothing.
2. Put **every decision marked `answered: no — ask`** to the user with `AskUserQuestion`, using the
   `suggest` line as the recommended option and the `cost` line as the description — `activities` as
   a multi-select. Do not skip to the defaults, and never answer one yourself: a value already in
   the config is not an answer until the user gives it. `activities` and each root's `ownership` and
   `activity` decide whether plans land in repos the user does not own, whether `scan` will catch a
   client's name, and which roots may reach a remote at all. **`own_accounts` is the one to confirm
   rather than accept**: the suggestion is built from the commonest remote owner on the machine,
   which on a corporate box is the employer — recording that answer would mark their organisation as
   the user's own and make every ownership check downstream pass silently.
3. Record each answer with `config set <key> <value>`, or `config confirm <key>` when the user keeps
   the value shown. Both note the answer under `[answered]`. Never edit the TOML by hand. On a
   machine with no config yet, the first `config set` writes the skeleton, so answers can be
   recorded before `install`. A list-valued key takes `a, b` as well as `'["a", "b"]'`.
   `install --explain --json` gives each open decision with the exact command recording it. **Where
   every remote under a root already says whose it is** — all of them `own_accounts`, or none — the
   decision carries a `derived` value, and once `own_accounts` itself is confirmed,
   `config confirm --suggested 'ownership.*'` records all of those in one call and prints each one.
   Put that to the user as one question ("record ownership from the remotes for these N roots?"),
   not N. A root with no remote, or a mix, stays open and is asked as before.
4. `python3 <path> install` — idempotent: writes the config skeleton if there isn't one (never over
   an existing one), creates **both stores** as git repositories, adds neither a remote, creates the
   repo-less area, and **writes `onboarded` once no decision is open**.
5. `python3 <path> doctor` — confirm it took, and that no problem is left.

**Until `onboarded` is written, `scan`, `sync`, `push` and `join` refuse**, and an automatic sync
after a commit is skipped with a note; the commit itself stands. Asked for by the user 2026-11-25,
after a machine was "set up" by a session that accepted every default: nothing may be published from
a machine whose owner was never asked what is personal, private or a client's. A root or
organisation that appears later reopens just its own decisions — `doctor` names them, and until they
are answered the root is kept out of the public and shareable lists rather than blocking everything.

It asks one question per unrouted root only when no `default` covers them; with a default set, that
answer is already given and the walkthrough stays short.

`python3 <path> uninstall` reverses it: it removes the config but **keeps both stores**, because the
store is the only copy of those plans; deleting them takes `--purge-store --force` and a deliberate
decision, and the file count that triggers the refusal is taken across both tiers before either is
touched.

### What the projects tree has to look like

Repos are discovered by walking `projects_root` and stopping at each `.git`, so the walk assumes a
shape. A **collection directory** is any directory on the path down to a repo — `projects_root`
itself, each root under it, and each intermediate level of a `<root>/<project>/<repo>` hierarchy.
Collection-ness is derived, never configured: a directory is one if it is not a repo and has repos
beneath it.

- **`projects_root` must not be a git repository.** This one is fatal and refuses rather than
  reporting: with a `.git` there the walk returns a single repo named `.`, every real repo becomes
  invisible, and `scan` derives almost no terms — a confidentiality gate that passes because it can
  no longer see anything.
- **A symlink is never followed.** Git resolves symlinks, so a link to a repo inside the root
  enrolls the same repo twice under two paths, and a link to one outside is counted by discovery
  while `where` refuses it. Plan in the repo at its real path.
- **A bare repository is neither a repo nor a collection**, and is reported as such rather than
  walked into.
- **A linked worktree is not a second repo.** It is enrolled nowhere and `doctor` names the checkout
  it belongs to. Without that, one repo was listed as three, routed to three separate store mirrors,
  and its **branch name** entered the private term list — and branch names are ordinary words
  (`feat`, `main`, `docs`), which is how a scan becomes noisy enough to switch off. Both sibling
  layouts do this: VS Code's default `<repo>.worktrees/<name>` and the flat `<repo>-<branch>`. A
  submodule looks the same from outside — both put a `.git` _file_ where a checkout has a directory
  — and stays a repo, because only a worktree's names `worktrees` in it.
- A directory holding no repos is simply ignored — `doctor` counts them and `--strict` lists them.
- **A repo cloned straight into `projects_root` is routed with `[repos]`, never `[roots]`.** A
  `[roots]` key is a path _prefix_, and a repo at depth 1 has no prefix, so an entry naming it is
  never consulted and the repo falls through to `default` — which `doctor` reports through
  `inert_root_rules` if you write one anyway. **A git repository is never a candidate `[roots]`
  entry**, so neither `doctor` nor `install --explain` asks you to route one: on a flat
  `~/projects/<repo>` layout, the more common one in the wild, every clone would otherwise be listed
  as an undecided root, which is one warning per repo on the machine. `default` answers all of them,
  and a repo that genuinely needs its own answer takes a `[repos]` entry when a plan is first
  written there. Classification is the exception, above: on a flat layout each repo's ownership and
  activity are asked, because they decide where its plans may go, not only its route.

**Categorise every root explicitly**, even where `default` would give the same answer. Then a root
falling through to `default` means exactly "this appeared since you last decided anything", and
`doctor` lists it as awaiting a decision — no seen-markers, no registry, just the config read as a
record of what has been answered. **"Root" there means a directory holding repos**, so a machine
whose projects root holds only repos has nothing to categorise and `doctor` says nothing about it.
Without that pass, a newly cloned root is routed silently, which is right for a client root and
quietly wrong for a personal one: its plans would accumulate in the store mirror forever, because a
store-routed repo's mirror _is_ its home and `absorb` correctly does nothing.

### Is this machine set up, and what is in it

```shell
python3 <path> doctor
```

One call for the whole picture: config location, **every store with its git state and whether its
remote was sanctioned**, which roots are enrolled, by which rule and into which tier, which repos
actually hold plans, a tally by status and open tag, and a **problems** list — a store that is not a
git repository or has lost its git identity, an unsanctioned remote on the guarded store, a mirrored
root filed in the wrong tier, an unset `PLANS_HOME`, a repo holding plans that no rule routes, an
organisation that is not yours whose repos are routed `repo`, and a foreign organisation's clone
filed under a shareable root, whose store plans would land in the tier that may have a remote. Run
it when something behaves oddly and before trusting `archive`, which retrieves nothing from a store
with no git history.

It aggregates by root and names an individual repo only when that repo holds plans — a per-repo
listing is one row per clone on the machine, which is a roster of employers and clients. Its output
is for setting the machine up, never for pasting into a repo you publish.

**A client store kept with no git identity on purpose is recorded, not fixed.** Such a store can
commit nothing and so push nothing, which suits an engagement's archive. Record the choice with
`config set archive_stores '["<root>", …]'`, and `doctor` lists those stores under "archived by
choice" rather than as problems. Never "fix" one by setting an identity. A client store missing from
the list and without an identity is still a problem, because an identity lost by accident is worth
catching.

**The guarded store's remote rule is the design, not an oversight** — the sensitive tier on a
contractor device, the only store on a work device. `doctor` reports a remote there unless
`sanctioned_remotes` covers it: local history is the benefit, and one personal remote accumulating
several clients' internal architecture is the outcome to avoid. Recording a destination is a
decision against that employer's actual policy, never a convenience, and until one is recorded treat
that store as unbacked-up. Never symlink either store, or a subtree of it, into a work repo — that
puts the content back inside the tree repo-scoped agent reads walk.

### After upgrading this skill: bring the plans up to the standard

**A plan file is UTF-8 with no byte-order mark, LF line ends, and a closed frontmatter block** of
the keys this skill reads (`status`, `updated`, `repo`, `depends_on`, the four `source_*` keys,
`migrated_from`, `ledger`). Its status is in the vocabulary, `repo:` is an identity
(`<host>/<owner>/<repo>`) rather than a remote URL, and `source_moment` is an ISO 8601 date or a UTC
instant. Every command here writes that. A plan from an older version, another tool or a hand edit
may not, and `doctor` counts those in one line.

```shell
python3 <path> fix --scope family                  # each plan below the standard, and why
python3 <path> fix --scope family --diff           # …with each change it would make, in full
python3 <path> rehearse -- fix --scope family --apply   # do it to a throwaway copy, and see what changed
python3 <path> fix --scope family --apply          # do it for real
```

- **What `fix` converts, and what it reports:** it converts what is mechanical (encoding, line ends,
  a status needing only its case, a URL-shaped `repo:`, an offset `source_moment`). It marks the
  rest `read` and leaves it alone: an unknown status, a missing key, an unknown key. What those
  should say is a judgement.
- **What `--apply` may write:** this repo's `plans/`, the stores and `_unscoped`. It commits the
  store files it changed, one commit per store. This repo's plans it leaves for its own gate and
  commit, and a plan in another repo's working tree it lists for a session there to fix.
- **What a rehearsal is:** **`rehearse` runs any command against a copy**, so an upgrade, a
  `links fix --yes` or a `migrate` can be watched before it touches anything real. Each store and
  each repo holding plans is cloned, uncommitted plans included, and the config is pointed at the
  copies with sync off. The copy reports what the command changed and committed, then is deleted
  (`--keep` leaves it).

Plans are held to UTF-8; attachments are not, and are kept exactly as they arrived. `scan` reads an
attachment in whatever encoding it is in, UTF-16 included.
