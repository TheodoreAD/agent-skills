# What research-library reads, runs and writes

Every command, by what it touches. SKILL.md carries the summary.

- **Reads**: `$RESEARCH_HOME` and the entries in it; a repo's own `AGENTS.md` for pointers; for
  `cite-check`, the file you name. `size --ungreppable` opens every file in the store and reads its
  first 8 KB.
- **Runs**: `git clone`/`fetch`/`reset`/`sparse-checkout`/`tag -d`/`reflog expire`/`gc` inside
  library clones only, and `gh api` for package health (repo stats, commits, issues, the releases
  list and the latest release) and for a repo's reported size before `add` clones it. `add` of a
  package name (`pypi:`/`npm:`/`crates:`) asks that registry's public JSON API which repository the
  package names, and `git ls-remote --tags` on that repository when a version is given.
  `package_health.py` also runs `node --version` when node is on `PATH`, to compare a floor, and for
  its `apt` source `apt-cache policy` and `apt-cache show`, which only read this machine's apt
  cache. `browser_download.py` runs a headless browser (Playwright's Chromium, else the installed
  Chrome, never Edge) with a fresh profile: no cookies, no logins. `page` runs the installed Chrome
  the same way, through that script, only when a site refuses a direct fetch. `transcript` runs
  `uvx yt-dlp`, with `--ignore-config` and no cookies, and `uv run --with youtube-transcript-api` as
  its fallback, both in the YouTube queue; `page` on a PDF runs `uv run --with pypdf` (or
  pdfplumber), and `page --extract` runs a pinned `npx defuddle` or `uv run --with trafilatura` over
  the saved HTML.
- **Writes**: inside the configured roots (`$RESEARCH_HOME` and each root `roots add` named; never a
  drive the tool chose, since it only lists drives, read only) — `init` creates that directory, its
  four buckets and an empty `INDEX.md`/`catalog.jsonl` when they are missing; `add` clones and
  writes a provenance file (and deletes the directory a clone that failed at checkout left behind,
  which nothing else had), `provenance` writes that file, `update` and `deepen` and `reshallow`
  change clones and their `depth:` field, `update --pages` replaces a changed page's files (its old
  text kept as `page-<date>.txt`) and rewrites its SOURCE.md fields, `health` writes a repo entry's
  package fields into its SOURCE.md (`package:` and `package-from:` when deps.dev named the package,
  `health-checked:`, `health-version:`, `dependents:`, `downloads-month:`, `vulnerabilities:`,
  `scorecard:`, `spdx:`, dropping one the services no longer answer, asking deps.dev, OSV and the
  download counters), `unpack`, `svn` and `wiki` write a new entry under `docs/` and its provenance
  file (`wiki` also its `pages/`, `TITLES.tsv`, `WIKI.json`, and with `--images` its `files/` and
  `FILES.tsv`, plus `.wiki-continue.json` and `.wiki-files-continue.json` while a run is
  unfinished), `page` writes one under `pages/` (`page.html`, `page.txt`, `page-full.txt`,
  `page.wiki` for a wiki, `SOURCE.md`, and the article's own images in `images/` with a
  `MANIFEST.tsv`, fetched from wherever the page links them), `transcript` one under `pages/`
  (`transcript.vtt`, `page.txt`, `SOURCE.md`, with yt-dlp's scratch files in a temporary directory
  it deletes), and `asset` writes one under `assets/` (from URLs or from files already downloaded)
  with its `MANIFEST.tsv` and `_origin/`, `manifest` writes those for existing asset entries, and
  `browser_download.py` saves into `.downloads/` in the store, or `--out`, with an `.origin.json`
  per file and a page snapshot. `index` writes `INDEX.md` and `catalog.jsonl` at the store's root
  (with a filter, nothing). `export` writes the directory named by `--to` (entries copied or
  hard-linked, `EXPORT.json`, `EXPORT.tsv`) and refuses one inside the library or inside a git
  working tree that does not ignore it; `import` merges an exported tree into the library and
  rewrites `INDEX.md` and `catalog.jsonl`. `lens init` writes `.research/lens-NAME.toml` in the
  current directory and `lens index`, `tag`, `untag` and `suggest --apply` write `INTEREST.jsonl` at
  each root; `ask`, `lens report` and `lens members` write nothing. `backup.py` writes `backup.toml`
  beside `roots.toml` (config directory) and `backup-state.json` in the state directory, and copies
  files only under the backup folder of a destination you added (named by volume label), reading
  each source and deleting nothing but history folders beyond `--keep` (none for an archive source).
  `register-transcripts` makes sources of the conversation files that `transcripts.py` lists in each
  agent harness's folder under a home directory, never its credentials or settings; a run also
  writes `backup-last-run.json` in the state directory. `dossier.py` writes one `<slug>.md` per
  subject and a `README.md` table under `--out` (default: the registry's folder), edits only the
  `steam:` line of the registry on `resolve`, and otherwise saves through the commands above, inside
  the library. `mode` rewrites a clone's sparse list and its record, and `api` writes one entry
  under `pages/`, as `cite-check --save` does per live URL. `name`, `check`, `size`, `wiki-info` and
  `cite-check` without `--save` write nothing, `discover` writes only the list file `--out` names,
  and `--dry-run` prints what would run. Never a symlink or a copy into a project repo, and nothing
  outside the store is ever touched except the tool's own files in the next item.
- **Outside the roots**, the tool's own files, the same places on every OS: `roots.toml` and
  `backup.toml` in `$XDG_CONFIG_HOME/research-library/` (`~/.config/research-library/`), which
  `roots add`, `remove`, `kind` and `first` and `backup.py` write; `backup-state.json` and
  `catalog-cache/` in `$XDG_STATE_HOME/research-library/` (`~/.local/state/research-library/`),
  which `backup.py run`, `index` and `roots` write. On Windows, while no new `roots.toml` exists and
  the old `%APPDATA%\research-library\roots.toml` does, that folder keeps being used (its sibling
  files are read, and the commands above write, where they are), with a notice on stderr;
  `roots migrate` copies those files to the places above, verified by sha256, and **deletes
  nothing**. After it the old folder is not read again.
- **The YouTube queue**, whenever a YouTube address is asked for, on every OS:
  `$XDG_STATE_HOME/research-library/youtube/` (`queue.lock`, `state.json`,
  `last-download-error.txt`: what yt-dlp said when a download failed, `log.jsonl`: what was asked
  and when) and `$XDG_CACHE_HOME/research-library/youtube/` (the captions answered, kept so they are
  not asked twice, the videos `frames` downloaded, and `audio`'s download until it is moved into the
  library). `youtube` reads the record and writes nothing.
- **What `facts`, `comments`, `frames`, `audio` and `transcript` keep**: `docs/youtube.com--videos/`
  in the primary root (`videos/`, `channels/`, `searches/`, `comments/`, `counts.tsv`, `SOURCE.md`),
  and for `frames` an entry `assets/youtube.com--<id>/` with its `MANIFEST.tsv`. `audio` puts the
  sound and its MP3 clips in the same entry, and with `--find` may save the video's `pages/` entry.
  Both run `ffmpeg` from `PATH`, else `uv run --with imageio-ffmpeg`, and `yt-dlp` in the queue to
  download. A download runs `yt-dlp` with its `default` and `deno` extras, which `uvx` fetches from
  PyPI. `audio --play` opens a file in the machine's player (`os.startfile`, `open` or `xdg-open`).
  `videos` writes nothing.
- **`watch`**: reads the key `gemini-api`/`api-key` from the OS credential store, by running
  `uv run --with keyring` (a child process, whose output is the key and goes nowhere else) and sends
  it in one request header to `generativelanguage.googleapis.com`, with the video's public address
  and the question as written, asking Google not to store the exchange. It writes the answer to
  `docs/youtube.com--videos/answers/<id>.json` and the day's seconds and any stop to
  `$XDG_STATE_HOME/research-library/gemini/` (`state.json`, `queue.lock`). It reads the video's
  facts first, in the YouTube queue.
- **Reads from the environment**: `RESEARCH_HOME` for the primary root, `RESEARCH_ROOTS_CONFIG` for
  a pinned path of the list of roots (its records then sit beside it), `XDG_CONFIG_HOME` and
  `XDG_STATE_HOME` for the two directories above, `XDG_CACHE_HOME` for the queue's cache, `APPDATA`
  on Windows only to find the old location, and `RESEARCH_TEXT_ONLY` for whether `add` clones
  text-only by default. `add` and a flagless `mode` also read the `.research/lens-*.toml` of the
  current directory or one above it, for its `checkout`.
- **Network**: the clone URL you give, for `svn` the Subversion URL you give, for `page` the page
  URL you give (and, as it falls back, that wiki's `api.php`, then the Wayback Machine at
  archive.org), for `wiki` and `wiki-info` that wiki's `api.php` and, with `--images`, the host its
  files are served from, for `dossier.py` the Steam store and community pages, Wikipedia and the
  pages its registry lists, for `update --pages` each page entry's recorded URL, for `cite-check`
  each URL the file cites that the library does not hold (and archive.org for a dead one), for
  `asset` the file URLs you give, and for `browser_download.py` or a rendered `page` the page you
  give and whatever that page loads, over HTTPS; PyPI, the npm registry and its download counter
  (`api.npmjs.org`), crates.io, deps.dev (`api.deps.dev`), OSV (`api.osv.dev`, one POST of the
  package name and version), pypistats (`pypistats.org`), Debian's madison API
  (`api.ftp-master.debian.org`), Launchpad (`api.launchpad.net`) and GitHub for `package_health.py`,
  and GitHub for the pre-clone size question, GitHub through your own `gh` login. Each host's
  `/robots.txt` once per run, before the first request to it. Only public read-only endpoints;
  nothing is uploaded.
