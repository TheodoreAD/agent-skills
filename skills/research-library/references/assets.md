# Assets: when the bytes are the point

`$S` below is this skill's directory, `~/.agents/skills/research-library`. Shell variables do not
survive between an agent's commands, so write the path out in full on each call.

Clones, pages and snapshots ([`adding-entries.md`](adding-entries.md)) keep what a search reads. Art
research is the case where the images themselves are what you came for — a tileset's sprite sheet, a
palette, a sample sprite to compare against — and a text-only clone drops exactly those. Free assets
you look at go into the library like code does, so the next session opens the file instead of
finding the page again:

```shell
python3 $S/scripts/library.py asset <file url>... --page <the page offering them> --license "CC-BY 4.0"
python3 $S/scripts/library.py asset <url>... --page <p> --license CC0 --resume   # after a failure
python3 $S/scripts/library.py add <repo url> --all-files --license CC0           # a pack that is a git repo
```

- **`assets/<host>--<slug>/`**, the slug being the page's last path segment, so two copies of one
  pack from one site collide visibly. `--name` overrides it.
- **Every byte is kept.** A downloaded `.zip` or `.tar.*` is unpacked into a folder named after it,
  its single wrapper folder hoisted away, with every member kept and any archive inside it left as
  it is; `--keep-archives` stores archives unopened instead. Members that would land outside the
  entry are refused.
- **The licence is required**, as the page states it (`CC0`, `CC-BY 4.0`, or `unknown` when it
  states none): an asset nobody can say may be used is no use as a reference for real work. `check`
  reports an `asset-pack` without one.
- **Every file's origin is recorded, so anything used later can be traced.** `asset` writes
  `MANIFEST.tsv` (path, bytes, sha256, origin — the URL, the archive it was unpacked from, or the
  browser download's real URL) and keeps `_origin/`: the page as it was when the files were taken
  (`page.html`, where the licence wording lives and can change later) and each browser download's
  `<file>.origin.json` (page, clicks, download URL, time). A local path is never recorded: it names
  this machine, not the source. `check` reports an asset entry with no manifest, files the manifest
  does not list or lists as missing or resized, and files whose origin is unrecorded.

  ```shell
  python3 $S/scripts/library.py manifest                  # write one for every asset entry lacking it
  python3 $S/scripts/library.py manifest <entry> --verify # recompute every hash, list what changed
  python3 $S/scripts/library.py manifest --capture-page   # also save each page now, as page-captured-<date>.html
  ```

  `manifest` on an entry stored before manifests existed infers each file's origin from the
  `downloads` field, and marks the rest unrecorded; a page captured later is dated in its name so it
  is never mistaken for the page at download time. Asked for 2026-11-28: "a clear record of origin
  for everything, in case we need to trace what we used".
- **When a page has no direct link, click through it with a browser.** Kenney's donation panel and
  itch.io's "No thanks, just take me to the downloads" build the link with JavaScript or sign it to
  expire within a minute, so there is no URL to pass. `browser_download.py` opens the page in a
  headless Edge, Chrome or Playwright Chromium, clicks through and saves the files into
  `$RESEARCH_HOME/.downloads/<host>--<slug>/` (a staging folder `check` never reads, safe to delete
  once stored); `asset` then takes those files like URLs, with `--page` required:

  ```shell
  uv run --with playwright python $S/scripts/browser_download.py https://kenney.nl/assets/<pack>
  uv run --with playwright python $S/scripts/browser_download.py https://<maker>.itch.io/<pack>
  uv run --with playwright python $S/scripts/browser_download.py <url> --click 'text=Download'  # any other site
  python3 $S/scripts/library.py asset <saved file>... --page <url> --license CC0
  ```

  Kenney and itch.io need no `--click`; any other site takes one `--click` per button, in order
  (Playwright selectors). Kenney's page changed by 2026-12-09: the download is now the
  `a[href='#inline-download']` link, then `#donate-text`, which the preset clicks. When a preset
  stops working, pass the steps yourself and update `PRESETS`. It needs Playwright, the one
  third-party dependency in this skill, loaded only when a page opens, so `--help` and `--dry-run`
  work without it. **Free downloads only**: it never logs in, fills a form, pays or gets past a
  CAPTCHA, and a page wanting any of those gives no download, so it prints the page's
  download-looking links and exits 1. Seen 2026-11-27: six Kenney packs and an itch.io tileset, none
  of which had a URL to fetch.
- First used 2026-11-27 for a 1-bit 16x24 roguelike tileset from OpenGameArt (six PNG sheets), for a
  game weighing Caves of Qud-style tiles.
