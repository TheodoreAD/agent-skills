---
status: landed
updated: 2026-12-28
---

# research-library: mirror a whole wiki, export and import holdings, one dossier tool

The user, 2026-12-12: "the research library should have been upgraded to allow downloading an entire
wiki, which for a lot of pixel games has a lot of the assets, which would be great to study ... feel
free to work on the research library ... to enhance it to download or copy things it already
contains to other places, so we can put all the things we've learned into it without having to
maintain it here. we need to consolidate our methods into code as much as possible, with one tool
for each problem we need to solve, and ideally use the tools we already have instead of creating
separate ones." And: "it seems we don't find a lot of screenshots, so that is likely going to be a
problem."

## What exists now

- **`library.py wiki`** (extended, not new: the text-only mirror of 2026-12-10 already existed):
  `--images` takes the files through `list=allimages` into `files/` with `FILES.tsv` (sha1, size,
  MIME, dimensions, licence, use, artist, description page); `--select art`, `--mime`, `--min-size`,
  `--min-bytes`, `--max-file-mb`, `--max-images`, `--max-bytes`, `--category` (repeatable),
  `--since`, `--max-pages`, `--no-pages`, `--dry-run` (counts the files the filters keep and their
  bytes), `--resume`. A page held at the same revision is not rewritten; a file held by title or by
  sha1 is not fetched; a 429 stops the run; the continue token is saved per batch.
- **`library.py wiki-info`**: articles, pages, files, edits and the wiki's licence, before anything
  is stored.
- **`library.py export` / `import`**: copy by bucket, kind, glob, grep or name into another
  directory in the library's layout with `EXPORT.json` and `EXPORT.tsv`; sha256-idempotent; `--link`
  and `--dedupe` hard-link; refuses a destination inside the library or inside a git tree that does
  not ignore it; `import` never overwrites a differing file, skips an entry with no `SOURCE.md`.
- **`dossier.py`** (new script, the generic half of the game-dossier tooling of the game-research
  project that first needed it): `resolve`, `gather`, `shelf`, `critics`, `digest`, taking a
  registry file. Ported with their tests and fixtures: the Steam community review parser, the
  keyword passage finder, the Steam app and store-search parsers, front matter and generated blocks,
  the critics registry (quote length and "is it in the saved page" checks, score hints, mean score,
  dossier block and table cell) and the in-article picture chooser (name filter, size filter,
  perceptual-hash dedupe against the subject's shelf).
- Fixed on the way: a host whose `/robots.txt` answers with a redirect sent `Politeness` into a
  RecursionError (seen on dwarffortresswiki.org); the robots opener no longer asks robots.txt about
  its own redirects. `--limit` on `wiki` now asks for no more than the limit leaves, so
  `--max-pages 30` writes 30 and not a batch of 50.

## Real runs, 2026-12-12 (scratch library, polite, bounded)

| wiki                | licence the wiki states | what was taken                                               |
| ------------------- | ----------------------- | ------------------------------------------------------------ |
| UFOpaedia           | none stated (`unknown`) | 50 articles (318 KB), 40 files `--select art` (11.1 MB)      |
| Dwarf Fortress Wiki | GFDL & MIT              | 80 articles (about 1.2 MB), 45 files `--select art` (1.8 MB) |

- **UFOpaedia** (X-COM): `wiki-info` says 2,872 articles, 10,386 files.
  `--images --select art
  --dry-run` listed every file and said **8,667 would be kept, 1,237.7
  MB**, 57 duplicates, 1,419 left out as not art, 140 by MIME, 89 as furniture, 14 too small;
  article text estimated at 17.4 MB. Not a modest size: no whole mirror was made. The wiki states no
  licence in its siteinfo, so the entry says `unknown`, and so does every file (no per-file licence
  metadata).
- **Dwarf Fortress Wiki**, chosen as the pixel-game wiki: its art is tiles and tilesets, which is
  exactly what a tile-based game studies; its licence is stated and clear for the text (GFDL & MIT),
  its API is open, and it is not so large that a bounded run says nothing (10,383 articles, 11,307
  files). Stardew Valley Wiki was tried first and answers no API path the tool knows (its API is not
  under `/w/`, `/` or `/mediawiki/`), and Project Zomboid's wiki the same; both left unread.
  Per-file licences are `unknown`: the file pages inspected state none (user-uploaded screenshots).
- Resume checked live on the Dwarf Fortress Wiki: a second run with
  `--resume --max-pages 30
  --max-images 5` continued from the saved token, wrote exactly 30 more
  articles and stored 5 more files, reporting the 40 already held.

## Decisions

- **`wiki` stays pages-only by default; `--images` is the opt-in.** The documented behaviour is the
  default, per the user's rule on changing a tool's defaults.
- **One entry per wiki under `docs/`**, not an `assets/` entry per wiki: pages, files and their
  records are one thing to move, and `export` and `import` carry the whole entry. An asset-pack
  entry requires a single licence, and a wiki has a licence for its text and a different state for
  each file, which `FILES.tsv` records.
- **`dossier.py` is a separate script**, not 800 more lines in `library.py`: it needs PyYAML (and
  optionally Pillow), which the library script does not, and it imports `library.py` as a module,
  calling its commands in-process, so the politeness code is the one that exists.
- **Rejected:** `prop=extracts` clean text for wiki pages (TextExtracts is not installed on most fan
  wikis; wikitext is what a grep wants), `Special:Export` (one more format for what the API already
  hands over), per-file `fileinfo` requests for every file (extmetadata and the file page are asked
  only for the files actually kept, 50 a request).

## Not verified

- `--link` hard links: tested where the temporary directory allows them; the copy fallback is what
  runs on a volume that forbids them, and is counted separately.
- Fandom, Miraheze and wiki.gg were not run live (Cloudflare challenges on some; the API route is
  the one the existing `page` command already uses for them).
- `dossier.py` against the live Steam community pages and a live critic page: the parsers are tested
  on the stored fixtures of the originating project, and the in-process library calls on a fake; a
  live `gather` was not run, because the game-research project's own run is still under way in
  another session.
- A real install: `skills add ./skills --list` parsed the skill and its new description, but the
  installer clones the remote, so nothing was installed.

## Progress

- [x] `wiki --images`, filters, manifest, licences, dry-run estimates, resume, 429 stop
- [x] `wiki-info`
- [x] `export` / `import`
- [x] `dossier.py` with the generic parsers and their tests
- [x] SKILL.md, README, references (`wikis.md`, `moving.md`, `dossiers.md`), disclosure, tests
- [x] real runs on two wikis
- [x] gate (`inv quality.precommit`, 2132 passed) and commits on branch
      `research-library-wiki-mirror`
- [ ] the orchestrator's scan, push and install

## Handoff

- **The orchestrator must push** after `plans.py scan --mode outgoing` exits 0 and the user agrees.
  The `skills` installer clones from the remote's default branch: nothing reaches `~/.agents` until
  this branch is merged to the default branch and pushed, then
  `skills update --global
  research-library`, then one documented command run from the installed
  path (`library.py wiki-info
  <url>` and `dossier.py --help`).
- **Follow-up in the game's repo (do not do from here):** reduce `tasks/games.py` to a thin wrapper
  that calls `~/.agents/skills/research-library/scripts/dossier.py` with its
  `docs/research/games/games.yaml` as `--registry` (add
  `topic: {marker: games, prefix: games, table_fields: [projection, floors,
  translucency, fog_los, camera, ui_density, person_height]}`
  and the section list to that file's top, and wrap the list in `subjects:`), `critics.yaml`
  unchanged, then delete `_games_parse.py`, `_games_critics.py`, `_games_harvest.py`,
  `_games_dossier.py`, `_games_registry.py`, `_games_library.py` and their tests. The unfinished
  `_games_critics.py` / `_games_harvest.py` on that project's dossier branch (uncommitted when read)
  were ported as they stood, so re-check the port against its final versions before deleting.
  Existing dossiers keep working: the generated blocks use the `games:` marker when `topic.marker`
  says so.
- **Screenshots are scarce** (the user's remark): the wiki mirror is the new source of in-game
  pictures; `export --glob` then puts a chosen subset into a project's gitignored study folder.

## Multiple roots (second approved piece, 2026-12-12)

The user: "you can grab large archives and then discard what we don't need, and if we run out of
space we can always have a separate archive on another drive ... several locations instead of just
one it can union from, and one of them to contain large artifacts or sites. the repos should stay on
the main user ssd."

- **Built** (branch `research-library-multiple-roots`): `roots` (list, add, remove, kind, drives),
  `--root NAME` and `--bulk` on every command, `move ENTRY --to ROOT`, `prune ENTRY` with keep and
  drop globs, a keep list or a rules file and a `PRUNED.tsv` record, `archive add URL`. Config is
  `roots.toml` in the user's config directory (`$RESEARCH_ROOTS_CONFIG` overrides it);
  `$RESEARCH_HOME` stays the primary. Guide: `references/roots.md`.
- **Union is by dispatch, not by rewriting every command**: `dispatch()` in `main` resolves the root
  for each command. Listing commands (`index`, `size`, `check`, `update` with no entry) run on every
  online root; commands that name an entry find the first root holding it; writes go to one root
  (`--root`, `--bulk`, `wiki --images` to bulk when one is online, else the primary).
- **Offline roots** are skipped with a notice; their last catalog is cached beside the config so
  their entries are named as "on an offline root" and a lookup says which root to connect.
- **Not done, by design or for scope**: `page`, `asset`, `screenshots` and `manifest` look only in
  the root they write to (they do not skip a fetch because another root holds the page); there is no
  file-level sha1 dedupe between roots (a hard link cannot cross a drive; entries held twice are
  reported by `check` and `index`); no automatic routing of an entry to bulk by size, only the
  explicit flag, `wiki --images` and `archive`; the offline cache is refreshed by `index`, `roots`
  and `move`, so an entry added since is not named while its root is away.
- **Drives seen on the author's machine, read only** (`roots drives`): six fixed volumes, sizes from
  100 GB to a network-sized 11 TB; none was chosen or written.

## Handoff, multiple roots

- Push `research-library-multiple-roots` after the outgoing scan, then reinstall the skill.
- The user must choose the bulk drive: `roots drives` lists the candidates and
  `roots add bulk <path> --kind bulk --create` registers one. Nothing was added to any real config.
- After the roots exist, a mirrored wiki already in the primary can be sent with
  `move docs/<host>--wiki --to bulk`.

## Lenses, backup and relocation (third approved piece, 2026-12-12)

- **Built** on the same branch: `lens` and `ask` with the per-root `INTEREST.jsonl` (the UX note is
  `references/lenses.md`, written first), `roots add --volume LABEL` and `roots first`, and
  `scripts/backup.py` (config `backup.toml`, state `backup-state.json`, restore test, history).
  `roots`, `check`, `ask` and `lens report` say `backed up DATE` or `NOT BACKED UP`.
- **Backup search**: a private repo has `scripts/backup_vaults.py` (vaults only, dated full
  snapshots) and win-configs has game-save backup inside `drive-salvage`; neither is general, so the
  tool is new and a source can be added for the vaults.
- **Relocation, 2026-12-12**: the game's lens is every `pages/*`, `assets/*` and `docs/*` entry,
  excluding `repos/*` (its file is kept outside the game's repo for now; see Handoff). Dry run:
  1,862 entries, 2.51 GB of 10.4 GB. Copied to the root `research` on the volume labelled Freighter
  (F:, found by label): 25,753 files, 2,594.8 MB, 48 s, then a second pass compared every file by
  sha256: 25,753 kept, 0 copied, 0 conflicts. F: is read first; C: stays primary. **Nothing was
  deleted from C:.** A drive label is not unique on this machine (C: and E: are both `SYSTEM`), so a
  shared label is refused.
- **Not done**: backing F: up (no second destination was chosen; the volume labelled `Nebula` (N:),
  11 TB and empty, is the obvious one, the user decides); deleting the C: originals (waits for a
  verified backup and the user's word); searching inside entry files in `ask`; the gathering pass.

## Handoff, lenses, backup and relocation

- **The game's repo hardcodes the library path** in `tasks/_art_boards.py`, `_art_study.py`,
  `_sound_references.py`, `_games_library.py` and `know.py`: each reads `$RESEARCH_HOME/assets` (or
  `~/research`). They keep working while C: holds the originals. Before the C: copies are ever
  deleted, those five must read through the roots (or the library's `ask`/`export`). Reported, not
  edited.
- **Add the lens to the game's repo** as `.research/lens-<name>.toml`:
  `include = ["pages/*",
  "assets/*", "docs/*"]`, `exclude = ["repos/*"]`, keywords isometric,
  pixel art, sprite, tileset, x-com, fallout, fog of war; wants isometric wall cutaways, x-com
  tilesets and sprites, fallout interface. `lens init` writes it; I did not touch that repo.
- To protect F: run `backup.py register-roots`, `add-destination <label>` for a second drive, then
  `backup.py run`.
- Push `research-library-multiple-roots` after the outgoing scan and reinstall; the installed skill
  (main 0bd709b) has none of roots, lens, ask, backup.

## Migrated to

- Built in: library.py `wiki`, `export`, `import`; dossier.py (4faec65).
- Still open: plans/2026-12-28-loose-ends-from-retired-plans.md, under research.
- Not migrated: the reasoning and rejected alternatives above, read back with `plans.py archive`.
