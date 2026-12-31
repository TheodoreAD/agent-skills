# Backup: copying the library's roots to a drive by its label

`$S` is this skill's directory, `~/.agents/skills/research-library`. Write the path out in full on
each call.

```shell
uv run $S/scripts/backup.py register-roots                 # every library root becomes a source
uv run $S/scripts/backup.py add-destination Freighter --folder backups --keep 3
uv run $S/scripts/backup.py run --dry-run                  # counts what would be copied; writes nothing
uv run $S/scripts/backup.py run                            # copy, then a restore test of 25 files
uv run $S/scripts/backup.py verify --full                  # restore-test every file against its source
uv run $S/scripts/backup.py status                         # what is backed up, which drives are connected
```

## Agent transcripts: an archive

```shell
uv run $S/scripts/backup.py register-transcripts Nebula    # every harness under your home
uv run $S/scripts/backup.py register-transcripts Nebula --home '\\wsl.localhost\Ubuntu-24.04\home\me' --as wsl
uv run $S/scripts/backup.py run --set transcripts          # what a schedule runs
```

- **Harnesses:** Claude Code, Claude's desktop app, Codex, Gemini CLI and Antigravity, Copilot CLI,
  Cursor's command-line agent and the chats of VS Code, at their Windows and Linux paths.
  `scripts/transcripts.py` lists the files taken from each.
- **Only conversations and their records.** The list names what is taken, so credentials, tokens and
  settings are left out, with whatever a later version of a harness adds. A conversation can still
  quote a secret that was printed in it, or a client's matter: give the destination drive the same
  care as the home directory, and keep it local and unshared.
- **Nothing is ever removed.** A file deleted at the source stays in `current/`, a file that only
  grew is replaced, any other earlier version goes to `_history/`, and `keep` does not apply.
- A database is copied as one snapshot through SQLite, so a harness may be running. Its restore test
  is that the copy opens and passes SQLite's check.
- The set has its own destination: nothing else is copied there, and transcripts go nowhere else.
- A run with `--set transcripts` also registers a harness installed since the last one. A source
  that is gone is reported as `missing` and its archive stays.
- Each run writes its results to `backup-last-run.json` in the state directory and exits 2 if a file
  failed or a restore test did not pass.
- **Not covered:** chats kept in an editor's `state.vscdb` (Cursor's editor, not its command-line
  agent), because that file also holds sign-in tokens, and conversations that live only on a
  vendor's servers.

To get a conversation back, copy it from `<drive>/_backups/agent-transcripts/<source>/current/` to
the same place under the harness's folder.

## What it does, and does not

- It is a **mirror with history**, not full copies: `<drive>/<folder>/<source>/current/` holds the
  latest of every file, and a file a run replaces or no longer finds at the source is moved to
  `<source>/_history/<date-time>/`, never deleted. Only the oldest history folders beyond `--keep`
  are pruned, so a deleted file is gone after that many later runs that changed something. An
  archive source (above) is never pruned. A run is incremental (size and modified time), so a second
  run copies nothing.
- A destination is a **volume label**, not a drive letter: `add-destination LABEL` refuses a label
  that is not connected now and names the ones that are. A letter changes with the order drives are
  plugged in; a label does not. A disconnected destination stops the run with its label named.
- A destination on the same volume as its source is refused: that copy is not a backup.
- **The restore test is the check.** After a run, 25 random files are copied back out of the backup
  into a temporary folder and compared by sha256 with their sources; `verify --full` does every
  file. Only a run whose test passes is recorded.
- The config is `backup.toml`, beside `roots.toml` in `~/.config/research-library/`. The record is
  `backup-state.json` in `~/.local/state/research-library/` (both on every OS, and both follow
  `$XDG_CONFIG_HOME` and `$XDG_STATE_HOME`). The commands `roots`, `check`, `ask` and `lens report`
  read it and say `backed up DATE` or `NOT BACKED UP`. A root with no verified backup is never
  reported as backed up.

## Where this sits

The vault tool in a repo of the author's (`scripts/backup_vaults.py`) backs up the vaults only, with
dated full snapshots. This tool is the general one: its config names any folder, so the vaults and
the plans store are added with `add-source`, and the library's roots register themselves. The skill
installs no schedule: a person, an agent or the machine's own scheduler runs it, and `roots` says
when it is overdue only by never having been done.

## Limits

- Copies file contents and modified times, not permissions or ACLs; symlinks are skipped.
- A file changed at the source after the backup is skipped by the restore test, not counted as bad.
- It reads the whole source tree to compare, so a very large root takes a while on every run.
- A cloud-synced destination is not a backup you can verify: keep it on a local drive.
