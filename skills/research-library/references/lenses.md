# Lenses: asking the library about one project's interests

`$S` is this skill's directory, `~/.agents/skills/research-library`. Write the path out in full on
each call.

## Contents

- The question this answers
- Vocabulary
- Session 1: does the library contain it?
- Session 2: setting a lens up
- Session 3: what is missing, and is it safe?
- Where things are stored
- How an answer reads
- Rules the design keeps

## The question this answers

The user's sentence: "does the library contain x for my y-type stuff?" A project has a kind of
interest (an isometric pixel RPG; a Rust CLI; a vault tool), the library holds thousands of entries
across several roots, and some roots are on drives that may be unplugged. The answer has to say what
is held, where, whether that place is reachable and backed up, and what is **not** held with the
next step to get it. It must not make the project learn the library's layout, and must not scan
gigabytes to answer.

## Vocabulary

- **Lens**: a named profile of one project's interests, kept as a file in that project's repo. Not
  in the library: the project owns what it cares about, and the library stays shared.
- **Interest**: the library's record, per root, that an entry matters to a lens. It comes from the
  lens's rules (`auto`) or from a person (`tagged`). `INTEREST.jsonl` at each root holds them.
- **Want**: a thing the lens says it should hold ("isometric wall cutaways"). A want with no hit is
  a **gap**.
- **Hit**: an entry the question matched. Each hit names its **root**.
- Words not used: "shelf" stays the screenshots command's word for a set of pictures; "tag" is only
  the verb `lens tag` (a person marking an entry), never a second kind of label.

## Session 1: does the library contain it?

```text
> library.py ask --lens ataraxia "isometric wall cutaways"

lens ataraxia (.research/lens-ataraxia.toml): 41 entries of interest, 4 roots read, 1 offline
asked: isometric wall cutaways

held (3)
  docs/www.ufopaedia.org--wiki          bulk (online, backed up 2026-12-10)  site-mirror  unknown
      matches: isometric, wall
  pages/gamasutra.com--cutaway-walls    primary (online, NOT backed up)      page  CC0
      matches: cutaway, wall
  assets/dossier--xenonauts--shots      archive (OFFLINE: drive not connected) asset-pack  CC0
      matches: isometric
      connect the root archive to read it

not held
  "cutaway" is in only one entry
  next: library.py screenshots <store page> --lens ataraxia   |   library.py page <article URL>
```

- The lens narrows the search to its interests first, so it answers fast, then widens to the whole
  library with `--all` (hits outside the lens are marked `outside lens`).
- No `--lens` and a lens file found by walking up from the current directory: it is used and named.
  With several, `ask` lists them and stops.
- A question is words; every word must match (name, URL, kind, licence, summary; a plural finds its
  singular). When nothing matches all of them, the answer says which words match nothing, so a typo
  and a real gap look different.

## Session 2: setting a lens up

```text
> library.py lens init ataraxia --keywords "isometric,pixel art,sprite,tileset,x-com,fallout" \
      --include 'pages/store.steampowered.com--*' --include 'docs/*wiki' --exclude 'repos/*'
wrote .research/lens-ataraxia.toml (edit it freely)

> library.py lens index --lens ataraxia --dry-run
root primary   online   2188 entries read   29 would be of interest   1.4 GB
root bulk      online      3 entries read    3 would be of interest   0.2 GB
root archive   OFFLINE     (last catalog: 14 entries, 2 of interest)

> library.py lens suggest --lens ataraxia
8 entries match your keywords and are not yet of interest:
  + pages/rockpapershotgun.com--cataclysm-dda-review   (matches: isometric)
  ...
  library.py lens suggest --lens ataraxia --apply     to add them as `auto`
  library.py lens tag --lens ataraxia <entry>...      to add one by hand
```

`lens index` writes `INTEREST.jsonl` into each online root, and nothing else: the index can be
deleted and rebuilt. Membership is the `include` globs minus the `exclude` globs plus what a person
tagged. **Keywords never admit an entry on their own**: `lens suggest` shows the entries they match
that are not yet members, and `--apply` tags them after you have seen the list. A hand-made
`lens tag` (or `untag`) survives a rebuild. A move between roots carries nothing, because the next
`lens index` finds the entry in its new root.

## Session 3: what is missing, and is it safe?

```text
> library.py lens report --lens ataraxia

of interest: 41 entries, 3.1 GB     primary 29 (1.4 GB)   bulk 9 (1.5 GB)   archive 3 (offline)
backed up:   bulk yes (2026-12-10)   primary NOT BACKED UP   archive unknown (offline)

wants (lens file)                          held
  isometric wall cutaways                    0   GAP  next: library.py page <article URL>
  x-com tilesets and sprites                 6
  fallout 1 and 2 interface shots            2
```

- `wants` in the lens file are the project's list of things it expects to hold; a want's words are
  matched like a question. Zero hits is a gap, and the line says the commands that fill it. The
  report never fetches anything.
- "Backed up" comes from the backup tool's state file (`guide backup`): a root is backed up when a
  verified backup of it is recorded, with its date. Never recorded means `NOT BACKED UP`; an offline
  root shows what was last known.

## Where things are stored

- `.research/lens-NAME.toml` in the project repo (committed: it is the project's own list):

```toml
name = "ataraxia"
about = "isometric pixel RPG: game research, not third-party source clones"
keywords = ["isometric", "pixel art", "sprite", "tileset", "x-com", "fallout"]
include = ["pages/store.steampowered.com--*", "docs/*wiki"] # entry globs: always of interest
exclude = ["repos/*"] # entry globs: never
wants = ["isometric wall cutaways", "x-com tilesets and sprites"]
checkout = "images" # optional: what clones added from this project keep (`guide add`)
```

- `checkout` is `"text-only"`, `"images"` or `"all-files"` (`lens init --checkout` writes it). It
  changes what `add` and a flagless `mode` put on disk, not what is of interest.

- `INTEREST.jsonl` at each root: one row per entry of interest,
  `{"lens", "entry", "how": "auto"|"tagged"|"untagged", "matched": [...]}`. Per root, so it moves
  with the drive and offline roots keep theirs.
- Answers for an offline root come from the catalog cache `roots` keeps, matched live against the
  lens's rules, so nothing needs the drive.
- Not built: searching inside the files of an entry. A question matches an entry's name, URL, kind,
  licence and summary, so a page about cutaways whose title does not say so is not found; the next
  step for that is a bounded text search over the lens's members.

## How an answer reads

`bucket/entry  root (online|OFFLINE, backed up DATE|NOT BACKED UP)  kind, size  licence` then the
words that matched. A root name is the one in `roots list`, so every line says which drive to
connect. `--json` gives the same rows with `root`, `online`, `backed_up`, `matched`.

## Rules the design keeps

- A lens is read-only to everything but its own file and `INTEREST.jsonl`; `ask` and `lens report`
  write nothing.
- Nothing is fetched by asking. Gaps name the commands; a person or agent runs them.
- A lens never decides what is deleted or moved: `move` and `prune` take their own arguments.
  `lens index` can list its members for them (`lens members --lens X --root NAME`), which is how a
  relocation is planned.
