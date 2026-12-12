# Wikis: mirroring a MediaWiki site, its articles and its files

`$S` is this skill's directory, `~/.agents/skills/research-library`. Write the path out in full on
each call.

Fan wikis are where a game's sprites, tilesets, screenshots and concept art are gathered, and where
its mechanics are written down. Fandom, Miraheze, wiki.gg, wikia and most others are MediaWiki, so
one command reads them all through their public API. It never scrapes a rendered page.

```shell
uv run $S/scripts/library.py wiki-info https://wiki.example.org/                 # size and licence, nothing stored
uv run $S/scripts/library.py wiki-info https://wiki.example.org/ --categories 30 # the first 30 categories, with sizes
uv run $S/scripts/library.py wiki https://wiki.example.org/ --images --select art --dry-run
uv run $S/scripts/library.py wiki https://wiki.example.org/ --images --select art --max-pages 200 --max-images 300
uv run $S/scripts/library.py wiki https://wiki.example.org/ --images --resume    # continue, or bring up to date
```

## Always look before taking

`wiki-info` reports the wiki's articles, pages, files and edits (`siteinfo` statistics) and its
licence (`rightsinfo`). `wiki ... --dry-run` goes further and counts what the **filters** would
keep: it lists the wiki's files through the API (500 a request, at most 20,000 of them), applies the
same rules a real run would, and prints how many files and how many megabytes would be taken, how
many are duplicates, and what was left out and why. It estimates the article text from one batch
of 50. Measured 2026-12-12: UFOpaedia holds 10,386 files; `--select art` keeps 8,667 of them, 1.2
GB, which is no modest mirror, so a real run there is bounded by `--max-images` or a `--category`.

## What is stored

One entry, `docs/<host>--wiki/`, whatever the wiki's software:

- `pages/<title>.wiki`, one per article, and `TITLES.tsv` (file, title, page id, revision,
  timestamp, URL). A page already held at the same revision is not rewritten.
- `files/<name>`, one per kept file, and `FILES.tsv`: file, title, URL, bytes, **sha1**, MIME,
  width, height, timestamp, **licence**, **use**, artist, description URL, date fetched.
- `WIKI.json`: the site's name, API, statistics and rights text. `SOURCE.md`: the usual provenance,
  the wiki's licence in `license:`, and a note saying **study only, not for shipping** unless a
  file's own licence says otherwise.

**A file's licence is read, never guessed.** In order: the wiki's own `extmetadata`
(`LicenseShortName`, else `UsageTerms`), then a licence template on the file's description page
(`{{Fairuse}}`, `{{CC-BY-SA}}`...) or the first line of its "Licensing" section, quoted as found
with where it came from, else `unknown`. `use` is `study-only` for everything except a licence that
reads CC0 or public domain, which is `free-licence-check-file-page`: even then, open the file page.
Most pixel-game wikis state no per-file licence, because the art is the game's publisher's;
`unknown` is the honest answer. The user's licence rule applies: no share-alike, no non-commercial,
no unlicensed art ships.

## Choosing files

Every refusal has a name, counted in the report, so a dry run says what it left out.

| option                      | what it does                                                                  |
| --------------------------- | ----------------------------------------------------------------------------- |
| `--mime image/png,...`      | MIME types to keep (`image/` keeps every image); default png, gif, jpeg, webp |
| `--min-size PX`             | skip a file whose shorter side is under PX pixels                             |
| `--min-bytes N`             | skip a file smaller than N bytes                                              |
| `--max-file-mb N`           | skip a file larger than N megabytes (default 20)                              |
| `--select art`              | prefer sprites, tiles, screenshots, concept art; see below                    |
| `--max-images N`            | stop after storing N files                                                    |
| `--max-bytes MB`            | stop before the stored files pass MB megabytes                                |
| `--category NAME`           | only a category's members, for articles and files; repeatable                 |
| `--since ISO-TIMESTAMP`     | only articles and files changed at or after that time                         |
| `--max-pages N` / `--limit` | stop after N articles                                                         |
| `--images` / `--no-pages`   | also take files / take only files                                             |

`--select art` drops names that say furniture (logo, wordmark, favicon, flag, avatar, userbox,
banner, button, badge, signature, placeholder, the wiki's own icons), drops a shorter side under 16
pixels (`--min-size` changes it: pixel sprites are small, so the default is low), and keeps a file
whose name says sprite, tile, screenshot, concept, art, render, portrait, texture, sheet, character,
enemy, monster, building, map, ui, item, weapon, terrain, or that is at least 64 pixels on both
sides. It is a name heuristic. A dry run is how to see whether it suits one wiki.

A file whose bytes match an earlier one's sha1 is **not stored twice**, in this run or an earlier
one. A download whose sha1 differs from the one the wiki states is not kept and is reported.

## Being polite, and stopping

The run is a crawl: robots.txt is obeyed for the API and for the file host, requests to one host are
spaced at least a second apart (or its `Crawl-delay`), `maxlag` is sent so a busy wiki can ask for a
wait, a 429 or 503 waits for `Retry-After` and then **stops the run** rather than pressing on, and
five downloads in a row failing stops it too. The user-agent names the tool and not the person. The
continue token is saved after every batch (`.wiki-continue.json`, `.wiki-files-continue.json`), so
`--resume` continues exactly where a stopped run was and downloads nothing already held. A run
stopped by `--max-images` leaves the same state; run again with `--resume` and a higher limit.

A wiki whose robots.txt keeps clients off its API is refused with its dumps named. A wiki over
20,000 articles is refused unless `--max-pages`, `--category` or `--max` says how much is wanted.

## Moving what you took

`library.py export` and `import` copy an entry to another folder, project or machine with its
`SOURCE.md`, `FILES.tsv` and licences intact: `guide move`.
