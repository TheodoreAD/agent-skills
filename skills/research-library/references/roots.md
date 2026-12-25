# Roots: one library on several drives

`$S` is this skill's directory, `~/.agents/skills/research-library`. Write the path out in full on
each call.

## Contents

- The config
- Reading: every root, first wins
- Writing: one root, by rule
- Grab large, discard what is not needed
- Windows, volumes and cloud folders

A library can be several directories, each a complete library of its own (the four buckets,
`SOURCE.md` per entry), read as one. The usual split is a **primary** root on the fastest drive,
holding the repos and everything small, and a **bulk** root on a larger, slower one, holding the big
artifacts: mirrored wikis, archives, screenshot sets. Grab large, keep what is useful, discard the
rest: `archive`, `prune`, `move`.

```shell
uv run $S/scripts/library.py roots                          # each root: kind, entries, size, free space, online or not
uv run $S/scripts/library.py roots drives                   # the machine's drives and their free space; read only
uv run $S/scripts/library.py roots migrate --dry-run        # Windows only: the old %APPDATA% files, copied to the XDG places
uv run $S/scripts/library.py roots add bulk /full/path --kind bulk --create
uv run $S/scripts/library.py archive add https://wiki.example.org/ --args '--max-images 2000'
uv run $S/scripts/library.py prune docs/wiki.example.org--wiki --keep 'files/*sprite*' --keep 'pages/*' --dry-run
uv run $S/scripts/library.py move docs/wiki.example.org--wiki --to archive-hdd
```

## The config

`roots.toml` in `$XDG_CONFIG_HOME/research-library/`, which is `~/.config/research-library/` unless
that variable is set, **on every OS, Windows included** (not `%APPDATA%`, see below), or the file
`$RESEARCH_ROOTS_CONFIG` names. The order is the reading order, and the first root that holds an
entry wins. The records the tool keeps about what happened here (`backup-state.json`, the
`catalog-cache/` below) go to `$XDG_STATE_HOME/research-library/`
(`~/.local/state/research-library/`), or beside the config when `$RESEARCH_ROOTS_CONFIG` pins it.

```toml
[[root]]
name = "primary"
kind = "primary"
path = "/full/path/to/research"

[[root]]
name = "bulk"
kind = "bulk"
path = "/full/path/to/big-drive/research"
```

- **Kinds**: `primary` (exactly one: where writes go by default, and where repos live), `bulk`
  (where large things go: `--bulk`, `archive`, `wiki --images`), `archive` (cold storage: written
  only when named with `--root NAME` or `move --to`).
- **`$RESEARCH_HOME`** stays the primary root: when set it replaces the primary's path, so a machine
  with no config behaves exactly as before, and one root is the whole library.
- **Names** are lower case letters, digits, `-` and `_`. Paths are full paths, never relative.
- **Nothing here picks a drive.** `roots drives` reports what the machine has (name, kind, free
  space) and `roots add NAME PATH` takes the path you choose; `--create` makes the directory and the
  four buckets. Roots may not overlap. `roots remove NAME` edits the config and touches no file.
- **Moving from the old Windows location.** Until 2026-12-12 Windows kept this file in
  `%APPDATA%\research-library\`. While that is the only copy the library keeps using that folder and
  prints a one-line notice; `roots migrate` (try `--dry-run` first) copies `roots.toml`,
  `backup.toml`, `backup-state.json` and `catalog-cache/` to the new places, checks each copy by
  sha256, never overwrites a file already there, and **leaves the old ones for you to delete**. Once
  the new `roots.toml` exists the old directory is not read again.

## Reading: every root, first wins

- A command naming an entry (`map`, `provenance`, `mode`, `update`, `deepen`, `reshallow`,
  `manifest`, `move`, `prune`) finds the root that has it, in config order.
- `index`, `size`, `check` and `update` with no entry run on every online root in turn, under a
  `== NAME (kind) path` line. `check` and `index` end with the entries held by more than one root.
- `index` also keeps each root's last catalog in the state directory (`catalog-cache/NAME.jsonl`),
  so a root that is away can still be named. It is state and not cache: it cannot be rebuilt while
  the drive is unplugged.
- **An offline root** (its drive unplugged or asleep) is skipped with one line saying so, never an
  error per entry. Its entries show as `[on an offline root: NAME]` in `index --grep`, and asking
  for one of them says which root to connect. A write that needs an offline root stops with that
  message.
- **A drive that does not answer within 3 s** (a network or cloud drive, usually) is taken as
  unknown, with a note on stderr: a root found by label on it reads as offline for that run. Run the
  command again once the drive is awake.
- Reading is not changed for `page`, `asset`, `screenshots` and the rest of the writing commands:
  they hold and refresh what is in the root they write to. To read an entry another root holds, name
  it (`map`, `export --root NAME`).

## Writing: one root, by rule

1. `--root NAME` (or a path, as before) writes there.
2. `--bulk` writes to the bulk root.
3. `wiki --images` writes to the bulk root when one is online, and says so; its `--dry-run` writes
   nothing anywhere.
4. Anything else writes to the primary root.

The library never writes outside the configured roots (and `export --to`, which names its own
destination, `roots add --create`, which makes the root you named, and `roots`' config file). Repos
stay on the primary root because nothing routes a clone elsewhere; `move` is how one is sent on
purpose.

## One copy of each item

The library keeps one copy of each item, on whichever root; a second copy goes stale and leaves a
later session unsure which to read. The backup (`guide backup`) is what protects the one copy, and
it runs only when somebody runs it. The user, 2026-12-13: "i'd like the reserach library to keep
only one copy of each item, as we have backups enabled".

- Every command that fetches (`add`, `page`, `api`, `transcript`, `screenshots`, `asset`, `wiki`,
  `svn`, `unpack`, and `dossier.py`) first asks every root for the same name, and the page commands
  for the same URL under any name. A held item is treated as already there, wherever it is:
  `add --update`, `asset --resume` and `wiki --resume` continue in place on the root that holds it.
- An item held on an offline root is an error naming the root, not a second fetch.
- `import` and copying by hand can still make a second copy; `check` and `index` end with the names
  held by more than one root.

## Grab large, discard what is not needed

`archive add TARGET` runs `wiki TARGET --images --bulk` for a wiki URL, or `asset TARGET --bulk` for
an archive URL or a downloaded file (`--as wiki|asset` forces it; `--args '...'` passes options on,
such as `--max-images 500` or `--license CC0`).

`prune ENTRY` deletes files from one directory entry (never a git clone):

- `--keep GLOB` keeps only what matches (repeatable); `--drop GLOB` drops what matches and wins over
  keep; `--keep-list FILE` keeps the paths a file lists, one a line (a manifest list);
  `--rules FILE` takes lines `keep GLOB`, `drop GLOB`, `list FILE` and `#` comments; `--drop-all`
  keeps only the record. A glob without `/` matches the file name anywhere; with one, the path
  inside the entry.
- `--dry-run` counts and lists a sample; nothing is deleted.
- **What is dropped is recorded**, never silent: each file's path, bytes, sha256, `--reason` and
  date go to the entry's `PRUNED.tsv`, and `SOURCE.md` gains a `pruned:` line. `SOURCE.md`,
  `MANIFEST.tsv`, `FILES.tsv`, `TITLES.tsv`, `WIKI.json`, `PRUNED.tsv`, `_origin/` and the wiki
  resume files are never deleted, so a re-run of `wiki --images --resume` sees the dropped files as
  held and does not fetch them again.

`move ENTRY --to ROOT` sends an entry (name or `bucket/name`) from the root that holds it to
another, with `SOURCE.md` and every manifest. On one volume it is a rename. Across volumes it copies
each file, checks its sha256, and deletes the source only when every file arrived; a name the
destination already holds is refused. Both roots' indexes are rewritten. Identical files inside the
entry are stored once as they travel, but nothing is deduplicated between two roots on different
drives (a hard link cannot cross one).

## Windows, volumes and cloud folders

- **Add a root by its volume label, never by a drive letter alone**:
  `roots add research research
  --volume Freighter --create` stores the label and a folder on it,
  and finds the drive by label every time, so a letter that changes when drives are plugged in a
  different order moves nothing. A label two drives share is refused (two volumes here are both
  called SYSTEM). `roots` shows each root's label. A root whose volume is not connected is offline.
- `roots first NAME` moves a root to the front of the reading order; the primary stays the one that
  receives writes.
- `--link` on `export` and `move`-like copies hard-links only within one volume and copies where it
  cannot (a different drive, FAT/exFAT, many network shares); junctions and symlinks are never made.
  Two roots on two drives therefore always cost two copies.
- `roots add` and `roots` warn when a root sits inside a cloud-synced folder (OneDrive, Dropbox,
  Google Drive, iCloud, pCloud): a sync client locks, duplicates and evicts a library's many small
  files and a clone's `.git`, and a mirrored wiki is thousands of them. Keep roots outside.
- Check a drive's free space with `roots` before a large `archive`; `wiki --dry-run` and `wiki-info`
  size a wiki first.

An export (`guide move`) between roots is the same code: a root is a library, so
`export --root primary --to /path/to/bulk-root --glob ...` and `import` work between them, and
`move` is the one that also deletes the source.
