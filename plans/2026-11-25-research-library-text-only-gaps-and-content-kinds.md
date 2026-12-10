---
status: landed
updated: 2026-12-10
source_repo: personal/ataraxia
source_session: 68a986ad-1e2d-441a-90a7-f274f9225e03.jsonl
source_moment: 2026-11-25T10:08:22Z
source_plan: plans/2026-11-25-prop-art-pixel-research-and-backlog.md
---

# Research library: text-only gaps, and content kinds beyond repos

## Context

An ataraxia session used the research-library skill heavily on 2026-11-25: about 43 repo clones and
20 article pages for game-engine and pixel-art research. The user then asked: "the reserach library
should shallow clone without binaries though, please check that", and earlier: "feel free to think
about how the research library could accomodate more types of content if it feels its approach is
too narrow, and if the metadata it saves makes it easily searchable".

Every clone came out shallow (1 commit, `blob:none`, sparse). The binaries did not stay out, in two
ways.

## Evidence

- Transcript `68a986ad-1e2d-441a-90a7-f274f9225e03.jsonl` (ataraxia's project folder), user turn at
  2026-11-25T10:08:22.414Z: "the reserach library should shallow clone without binaries though,
  please check that". The audit results came at about 2026-11-25T11:12Z, and the follow-up proposal
  at 2026-11-25T10:06:45Z ("Single articles and blog posts. Most of this research is articles").
- 2026-11-25, an audit script over `~/research/repos` (a file is binary when it has a NUL in its
  first 8 KB, PDFs and ebooks excluded): every clone at 1 commit, blob:none, sparse; CDDA-Tilesets
  56,202 binary files (82.4 MB); bevy 34.1 MB of `.ktx2`; Defold 11.8 MB (`.mobileprovision`,
  extensionless binaries); panda3d 10.6 MB (`.ogv`, `.egg.pz`); ursina 8.9 MB (`.blend`, `.blend1`);
  PixiJS 0.7 MB (`.dds`, `.ktx`); pygame-ce 0.5 MB (`.pcx`, `.wv`, `.lbm`); LÖVE and pyglet 0.3 MB
  each; Fyrox 0.3 MB (`.rgs`); a few files each of `.xp`, `.yarnc`, `.xwd`, `.mo`, `.glb`, `.img`.
  About 70 MB outside CDDA.
- 2026-11-25, `library.py size`: 64 entries, 1622 MB; CDDA-Tilesets 453 MB (.git 167, tree 286).
- CDDA-Tilesets: `git sparse-checkout list` says "fatal: this worktree is not sparse". The text-only
  checkout failed on Windows long paths (GiantDays wielded-overlay JSON names) and `add` fell back
  to every file. Its `SOURCE.md` correctly carries no `text-only` flag, so `check` did not complain.
  `git config --global core.longpaths` is unset on that machine.
- The pages were filed as `site-mirror`, with an HTML-to-text helper the subagent wrote by hand in a
  temporary scratchpad.

## Since this was filed (checked 2026-11-27)

- **Long paths: done in 297fe77.** `add` runs `git clone -c core.longpaths=true` on every platform,
  so the sparse step and later updates inherit it, and a clone that fails at checkout is removed.
  The full-checkout fallback had also silently lacked files (ruff 5, CDDA-Tilesets 232).
- **CDDA-Tilesets re-added text-only: 453 MB to 71 MB** (8811cab, which also documents Windows
  checkouts and batch adds in SKILL.md).
- **The fallback itself stays, on purpose.** `library.py`'s sparse step still restores every file
  when `sparse-checkout set` fails, and says so in its result. Its docstring gives the reason: a
  failed sparse set otherwise leaves an entry holding only its root files that passes every `check`.
  So item 1 below is done by removing the cause, not by failing.
- **Not in the plan, landed anyway:** `unpack` and `svn` subcommands and a `source-snapshot` kind
  for source with no git to clone (9db650c, 3e64fcf).
- **Still open:** the leaked formats are not in the exclusions (no `.ktx2`, `.blend1` or
  `.mobileprovision` in `library.py`), and there is no `page` or `find` command.

## Open questions

- Answered in 297fe77: long paths per clone, through `library.py`; git's global config unchanged.
- [DECISION: keep REXPaint .xp files in text-only clones (user, 2026-11-27: "let's keep .xp files in
  general, if they are small anyway, they are important for the repos to work"). They are a few KB
  each (12 files in the library, the tutorial's 6 total 15 KB), and code in those repos loads them
  (bracket-lib, the Rust roguelike tutorial's rex_assets.rs, libtcod's test data);
  tcod.console.load_xp decodes them.]

## Recommended direction

1. **Done (297fe77, 8811cab).** Was: no silent full checkout; retry with long paths, otherwise stop;
   re-clone CDDA-Tilesets and measure. Long paths are now on for every clone, the fallback is kept
   and reported (see above), and CDDA-Tilesets is 71 MB.
2. **Done 2026-11-29: the exclusions now carry the leaked formats** (`.ktx2`, `.ktx`, `.dds`,
   `.dxt1`, `.blend`, `.blend1`, `.glb`, `.ogv`, `.pz` for `.egg.pz`, `.pcx`, `.lbm`, `.wv`, `.xwd`,
   `.rgs`, `.mobileprovision`), with `.xp` deliberately kept, pinned by a test. A per-clone NUL-byte
   scan was not added: `size --ungreppable` already measures what any list misses, on demand, and a
   scan on every `add` would read every file of every clone to report a tail.
3. **Done 2026-11-29: `library.py page <url>`** fetches, extracts text and writes provenance, as the
   page-mirroring plan (`2026-11-29-research-library-page-mirroring.md`, retired) asked. It records
   `site-mirror` rather than a new `article` kind. The eleven hand-saved pages already use it, and a
   new kind is a change to the store's own vocabulary that nothing here needed.
4. **More kinds, as they come up:** MediaWiki pages through the wiki's API (clean wikitext beats
   scraped HTML; the Qud and Stardew wikis), transcripts of talks and devlogs (subtitles via yt-dlp;
   the transcript is the searchable part), and a deliberate small-images kind for art research, with
   captions in the metadata so a text search still finds them. **The images kind is done** as
   `asset-pack` (f54efb5, 2026-11-27, at the user's request: "feel free to upgrade the library skill
   to allow it to store assets"): `library.py asset` keeps every byte under `assets/<host>--<slug>/`
   and records a required `license`. Captions are not built; they fold into item 5's metadata. **The
   other two kinds are done too, checked 2026-12-10**: `page` reads a MediaWiki page through the
   wiki's API and records its `revision` (and `wiki` mirrors a whole wiki that way), and `page` on a
   video saves its subtitles through yt-dlp as the entry's text (`captions:`, `via: yt-dlp`).
5. **Searchable metadata:** `title`, `topics` and a one-line `summary` in `SOURCE.md`; a
   `library.py find <term>` over those fields, built on demand so there is no index to drift (the
   skill deliberately has none); and page folders named `<host>--<slug>` like repos, so duplicates
   of one page are visible. Today a grep for "multitile" finds content but not "which entries are
   about pixel art". **Done another way, checked 2026-12-10**: every entry carries a `summary:`,
   `index` writes `INDEX.md` with a line per entry, and `index --grep <term>` matches name, URL and
   summary — 3.8 s on the real library against 95 s for `rg` over it. Pages are named
   `<host>--<slug>`. `topics` was not added: one summary line answered the "which entries are about
   X" question without a second vocabulary to keep consistent.
