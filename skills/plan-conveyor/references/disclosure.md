# What plan-conveyor reads, runs and writes, command by command

Read when the moment in the title arrives; SKILL.md keeps the rules for every turn.

## What this skill reads, runs and writes

- **Reads**: the session repo's `plans/`, both plans stores (`$PLANS_HOME`, default `~/plans`, and
  its sensitive sibling), its own config (`$PLAN_CONVEYOR_CONFIG`, else
  `~/.config/plan-conveyor/config.toml` on every OS — on Windows, the pre-2026-11-08
  `%APPDATA%\plan-conveyor\` while the new path is absent, with a notice naming the move), the
  directory names under `projects_root` (to derive the private terms `scan` gates on — names only,
  never contents), the list of your private GitHub repositories that `gh` gives, git history of the
  session repo and the stores, and, on Claude Code, the transcript path named by
  `$CLAUDE_CODE_SESSION_ID` to anchor the cross-repo guard. `migrate ledger` also reads that
  transcript's **contents**, or the one `--transcript` names: the user's messages and the paths of
  files the session edited, nothing else.
- **Runs**: `git` — read commands everywhere. It commits through `commit`, `rename --commit` and
  `migrate finish --delete-sources`, each in the repository the named paths are already in — the
  store for a store-held plan, the session repo for a repo-held one, never any other repository. In
  a store only, it also commits a store's `repos.toml` link table: on a repository's first write
  into the store (`new`, `new --for`, `move --to store`, `graduate`), and through `link --remote`,
  `link --to`, `link --new`, `link --move-to private`, `links fix --yes`, `links merge` and
  `links claim`, which commit the plan files they move or rewrite with it. `rename` also runs
  `git mv`. `install` commits the two files it generates in each store, `README.md` and
  `.gitattributes`, once the store has a git identity. **`git push` runs only through `push` and
  `sync`, only against a plans store, and only once the scan of that push's own outgoing commits
  comes back clean.** `sync`, `absorb` with `sync = "auto"`, and `commit` of a store-held plan with
  `sync = "auto"` also run `git fetch` and `git merge` in a store, then commit the merge;
  `git merge-file` settles one plan edited on two machines. `join` runs `git ls-remote`,
  `git fetch`, `git remote add`, `git branch -m` and the same merge in the shareable store, or
  `git clone` into it when it is absent. `fix --apply` commits the store files it converted, one
  commit per store. `rehearse` runs `git clone --local` of every store and of every repo holding
  plans, into a temporary directory it deletes afterwards, and runs the named command there in a
  child process. `scan` runs `gh repo list --visibility private`, at most once a day, and writes the
  names to `$XDG_CACHE_HOME/plan-conveyor/private-repos.json`. The history-purge sequence in "Never
  let a client's identity reach a repo you publish" is printed for you to run; the script never runs
  it.
- **Writes**: its own config, through `install`, `config set`, `config confirm`, `describe` and
  `uninstall` only — including the onboarding record (`[answered]` and `onboarded`). Plan files in
  the session repo's `plans/` and in both stores — `new`, `migrate start`, `set-status`, `move`,
  `absorb --apply`, `graduate`, and the retirement you perform by hand. The store directories, their
  READMEs and their `.gitattributes`, created `0700`. A merge through `sync` or `join` writes plan
  files and `repos.toml` in a store, and may write a second copy of a plan with a `-local` suffix or
  move a folder's plans into the folder the remote links that repository to. Through `attach`: a
  copy of each file you name, either in a directory beside the plan or in the store's
  `_attachments/`, the plan's own `## Attachments` rows, and one line in the store's
  `.git/info/exclude`. Each store's `repos.toml`, and — through `links fix --yes` — the `repo:` line
  of store-held plans. Through `fix --apply`: plans in this repo's `plans/`, the stores and
  `_unscoped`, rewritten to the plan standard (encoding, line ends, and the frontmatter values it
  lists). Through `refs --to <page> --apply`: the lines of this repo's files and of its store folder
  that cite a retiring plan. `rehearse` writes only inside its own temporary directory.
  `link --move-to private` and `links merge` move a store folder's files, and its local attachments,
  to another folder or the other store. A conversation ledger per session under
  `$XDG_STATE_HOME/plan-conveyor/ledgers/` (default `~/.local/state/…` on every OS; the
  pre-2026-11-08 `%LOCALAPPDATA%\plan-conveyor\` is used while it is the only copy), created `0700`,
  through `note` and `migrate ledger`; `migrate finish` copies it beside the plan as a committed
  attachment and then removes that state copy, which is the one file it deletes outside a
  repository. **Deletes files only through `migrate finish --delete-sources`**, and only the ones it
  has just listed as deletable, in the session's own repository, after its coverage gate has passed
  — never on its own initiative and never without that flag. The only other removals are of
  directories left holding no file: the ones a move or merge empties, and those
  `links fix --yes --prune-empty` lists. Never a file in any other repo's working tree: `new`
  refuses and names `--for`, and `migrate` refuses a source outside this repository. `about`,
  `archive`, `list`, `search`, `tags`, `refs`, `pending`, `migrate check`, `doctor`, `scan`,
  `where`, bare `link`, `links`, `links fix` without `--yes`, and `fix` and `refs` without `--apply`
  write nothing.
- **`scripts/decisions.py`** reads the records in `docs/decisions/` (or `_decisions/<repo>/` in a
  store, and `_unscoped/decisions/` when called in the store itself), the `[DECISION:]` tags of this
  repo's plans and, for `show` and `check --citations`, the messages of its commits and the text of
  its tracked files. `new`, `answer`, `set`, `renumber`, `reply --apply` and `import --apply` write
  records there and nowhere else; `renumber` without `--file` removes the record it has just written
  under its new number. Taking a number runs `git hash-object -w` and
  `git update-ref refs/decisions/…` in that repository. No plain push carries those refs. It commits
  nothing, deletes nothing else and uses no network. `find`, `show`, `list` and `check`, and `reply`
  and `import` without `--apply`, write nothing.
- **Behind the default branch.** Where the main checkout lacks what the default branch holds, the
  desk copies those Markdown files and pictures into `~/.cache/plan-conveyor/branch/` and reads them
  there. It writes nothing into the repo for this, and the folder may be deleted at any time.
- **Finished plans.** The desk reads the plans that ended in the last 14 days, and those that git
  shows as deleted in that time. A "Reopen" press on the page is only kept; `crowley.py take p-…`
  then restores the file or sets its status back, in the checkout it is called in, and commits
  nothing. `accepted.json` beside the desks notes which of them the person accepted.
- **`scripts/crowley.py check`** reads the same records, the JSON file named with `--extras`, and
  whether the pictures both name exist inside the repo. Where the project has a desk, it then writes
  that desk's files as `subjects` does. It uses no network.
- **`scripts/crowley.py subjects`** reads the same, in every worktree of the repo, and with `--all`
  in every project that has a desk on this computer. It writes `desk.json`, `screens.json` and
  `waiting.json` in `~/.local/state/plan-conveyor/desk/<project>/`: the repo's path, each question
  that can be shown with its text and the places of its pictures, what waits by subject, and how to
  call the script. How light a PNG of the repo is, which its questions show, is noted in `grounds/`
  beside the projects. Once they are there, each `decisions.py` command that changes a record brings
  them up to date.
- **`scripts/crowley.py wait`, `take`, `say`, `next`, `show`, `stands`, `unshow` and `give`** read
  and write in that same folder: answers as the person gave them, **in their own words** (`given/`,
  then `done/`, which nothing empties), unfinished ones (`drafts/`), what agents say about them and
  which session said it (`receipts/`, by the id in `CLAUDE_CODE_SESSION_ID`), a mark of the record
  that was answered (`rests/`), what is being prepared (`next.json`), which questions cannot be
  shown (`refused.json`), who waits (`waits/`), and copies of the files put on the desk to look at
  (`files/`). `take` writes the answer into its record in the checkout it is called in, and
  `say --point` changes that record; neither commits. `take` on a thing to look at writes it, with
  the person's words and its text, to `docs/reading/<number>.md` there (for a published repo to
  `_reading/<repo>/` in the plans store), takes a git ref for the number, and copies its pictures to
  the pictures folder below. Before it writes the person's words into a record, `take` asks GitHub
  through `gh repo view` whether the repo is private: only then do the words go in. That sends the
  address of the repo's remote and nothing else. The other commands use no network.
- **`scripts/crowley.py link`** adds a line to the file of a piece in the checkout.
- **Notes to read.** The desk reads the Markdown files under a project's `docs/`, and where
  `notes.places_file` and `notes.root_file` are set in the config, the places that list names that
  say `audience = "open"`, with the pictures the notes show. **It writes into a note in one case**:
  "Mark as read" on the page (or a short view changed since) sets or removes `read:` in its
  frontmatter and commits that one file, only where git tracks it, nobody has changed it and the
  repo is not one anybody can read (`gh repo view` for a repo with a remote). Else the state folder
  holds it. `scripts/crowley.py readings` only reads; `reading` writes nothing any more. The page
  notes in `opened/` what the person has opened.
- **`scripts/crowley.py open`** starts `desk_listen.py`, a web server for this computer only
  (127.0.0.1, port 8790; a client's project one of its own between 8800 and 9699), and opens the
  browser. It gives out its own pages and the pictures that a question, a receipt or a thing to look
  at names, and the Markdown or text file of the repo that a question names as its source, and
  refuses requests of other websites. For what happened while the person was away it reads
  `_unscoped/requests.jsonl` in the plans store and, where the skill `parallel-agents-taudelta` is
  in use, its session records in `~/.local/state/parallel-agents-taudelta/sessions/`, and writes
  `news.json` beside the desks. It goes on when the command has ended, and ends itself after four
  hours with no page and no waiting session, or with `open --stop`. When its own files have been
  updated it starts the new code in its place. **A copy that runs from a linked git worktree** takes
  a port of its own between 9700 and 10599, so the shared page keeps the code it had, and its
  listener ends when the worktree is removed.
- **`scripts/crowley.py keep` and `clean`**: `keep` copies the picture you name into
  `~/.local/share/plan-conveyor/pictures/<repo>/`, outside git, and prints the line for the record.
  `clean` lists the kept pictures of options that were not chosen, two weeks after the answer, and
  deletes them only with `--apply`.
- **Network**: `scan` asks GitHub, through `gh`, for your own private repositories' names. Else none
  with `sync = "off"`, the default — `push` and `sync` then say the machine is local-only. Otherwise
  `push` and `sync` reach the remote each store already has; with `sync = "auto"`, so do `absorb` (a
  fetch) and `commit` of a store-held plan (a fetch and a push). `join` reaches the URL you give it,
  and **adds a remote only on a URL the user has confirmed**, only to the shareable store — or, on a
  work device, to the one store, when `sanctioned_remotes` covers it. It never pushes a repo, and
  refuses rather than publishing when the scan of its own outgoing commits finds a private name.
  Every other command is offline.
