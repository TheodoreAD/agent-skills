# Adding entries: clones, pages, snapshots

`$S` below is this skill's directory, `~/.agents/skills/research-library`. Shell variables do not
survive between an agent's commands, so write the path out in full on each call.

## Contents

- Naming, adding, and checking entries
- Clones hold text, because that is all anyone searches
- When there is no git repo to clone

## Naming, adding, and checking entries

The convention is `<host>--<owner>--<repo>` for every repo on every host, with no exceptions and no
GitHub special case, and every entry carries a provenance file. **Do not derive either by hand** —
`scripts/library.py` is that derivation, and the reason it exists is that both failures are silent:
a name derived from the URL you were handed rather than from the clone's own `origin` looks
completely normal (self-hosted instances resemble the popular host, and a renamed repo redirects
without saying so), and a store nothing version-controls has nothing else that would notice.

```shell
uv run $S/scripts/library.py name <url>            # the entry name, from any spelling of a remote
uv run $S/scripts/library.py add <url>             # clone, canonical name, SOURCE.md written
uv run $S/scripts/library.py add <url> --dry-run   # the clone and the file it would write
uv run $S/scripts/library.py page <url>            # one web page: page.html, page.txt, SOURCE.md and more
uv run $S/scripts/library.py transcript <url>      # a video's captions as text, never the video
uv run $S/scripts/library.py api hn "<words>"      # a site's own API: hn, hn-item, arxiv, ia-search, ia-item, steam, steam-search
uv run $S/scripts/library.py screenshots "<game>"  # a game's store screenshots into assets/, study only: a Steam name, or an itch.io or GOG page
uv run $S/scripts/library.py check                 # every entry against these conventions, duplicates too
uv run $S/scripts/library.py index                 # INDEX.md + catalog.jsonl; --grep/--kind print a subset
```

**`add` of a repo already in the library is an answer, not an error**: it names the entry and its
ref and exits 0, and `add --update` refreshes it the way `update` would, so a list of URLs is
brought current in one loop whether each is new or not. A browser's copy of a folder or file
(`…/tree/main/src`, GitLab's `…/-/blob/…`) is read as the repository it views.

**`add` also takes a package name**, `pypi:<name>`, `npm:<name>` or `crates:<name>`, and clones the
repository the registry names for it, the same lookup `package_health.py` makes. Without a version
that is an ordinary entry tracking the default branch, with `package:` recorded. With one —
`add npm:zod@3.22.0` — it is **a separate entry per version**, `github.com--colinhacks--zod@3.22.0`,
cloned at the tag naming that version and recording `version:`. Such an entry is pinned on purpose:
`update` skips it, `check` does not report its detached HEAD, and a newer version is another `add`.
A version no tag names is refused with the tags that contain it, and a package whose registry names
no repository is refused with the advice to pass the URL. Read the code at the version you depend on
rather than at `main` when the question is how _your_ version behaves.

`S=~/.agents/skills/research-library`. `add` re-derives the name from the clone's own remote after
cloning and renames the entry when they disagree; it records `ref` as the branch and short sha it
actually got, and it clones **text-only** unless told otherwise — see below for what that leaves out
and why it costs a search nothing.

**`check` reports two entries that are one page**: the same canonical URL (host case, port, fragment
and tracking tags aside, a mobile wiki host as its desktop one, and a wiki's
`index.php?title=X&action=raw` as its `/wiki/X` article), or a byte-identical `page.txt`. A Wayback
snapshot is compared by its `original-url` and only with other snapshots, since a dated capture
beside the live page is kept on purpose. Keep one and delete the other.

**One web page — an article, a devlog post, a wiki page — is `library.py page <url>`**, never a
hand-written fetcher. The URL is cleaned first: its fragment and tracking tags (`utm_*`, `fbclid`,
`gclid`...) dropped and a Wikimedia mobile host (`en.m.wikipedia.org`) read as its desktop one, so
the entry is named for, fetched from and records the page rather than the link someone shared. It
writes `pages/<host>--<slug>/` and the `site-mirror` provenance in one step: `page.html` as read,
`page.txt` (a header of what the page says about itself — title, canonical URL, site, description,
type, dates, author — then the main content, with menus, consent banners, sidebars, related links
and comments dropped) and `page-full.txt`, the whole page's text, for a grep that must miss nothing.
When dropping furniture by class name leaves under 15% of the page's text — a wrapper around the
whole page whose class carries a furniture word, as Steam's and arXiv's do — a second pass drops it
by tag and role only. Measured 2026-12-10 over the library's 166 saved HTML pages against
trafilatura: 0 pages near-empty with the second pass (10 without it) against trafilatura's 1, and
more headings and list items kept (1,986 and 7,497 against 1,484 and 4,721), so the parser stays and
trafilatura remains the opt-in `--extract`. Make one call per page, so every entry's `url` stays
true. Added 2026-11-29, after a research subagent wrote its own fetcher to save eleven pages.

**The article's own images are kept in `images/`**, with `images/MANIFEST.tsv` giving each file's
URL and alt text, and `figures: <n>` in SOURCE.md. "Its own" means inside the same main-content
region `page.txt` is cut from, so the rules that drop menus, banners, sidebars, consent boxes and
"related" blocks from the text drop their images too. On top of that, tracking pixels, ad and
analytics hosts, `data:` URIs and any answer that is not an image are left out. Video and audio are
never fetched. Each image is capped at 15 MB and a page at 150 images, and the run lists what it
left out and why. `--no-images` keeps the text only. `update --pages` on a changed page replaces its
figures with the new page's, and a page that kept none gains none. A page saved with `--from-file`
or read through the browser keeps no images: the first promises to fetch nothing, and the second
came from a site that refused direct requests. Checked live 2026-12-10: a Wikipedia article kept its
9 figures and none of its icons, and two blog posts kept their 24 and 4 diagrams with captions.

It tries four routes in order and stops at the first that works, printing why each earlier one
failed:

1. **A wiki's own API.** A `/wiki/<Title>` or `index.php?title=` URL on a MediaWiki site (Fandom,
   wiki.gg, Wikipedia, UESP and PCGamingWiki known; any other confirmed by one siteinfo request) is
   read through `api.php?action=parse`, which adds `page.wiki` (the wikitext) and records `title:`
   and `revision:`. Fandom answered the HTML with a 403 challenge and the API with a 200 on
   2026-12-09. A URL ending `action=raw` is kept as its own wikitext, as served.
2. **Direct**, with this library's own honest User-Agent, asking for Markdown first: a site that
   serves its own (`text/markdown`, or a `<link rel="alternate" type="text/markdown">`) gives
   `page.md`, which beats any extraction. Cloudflare's docs did on 2026-12-09.
3. **Chrome, through Playwright**, only when the site refused (401, 403, 429, 503, or a bot-check
   page). It runs the page's own scripts and waits up to 30 s for a challenge to clear by itself,
   and nothing more: no stealth, no altered fingerprint or User-Agent, nothing clicked or solved.
   Needs `uv run --with playwright uv run $S/scripts/library.py page <url>`; without Playwright the
   run says so and moves on. `--headed` for a site refusing headless browsers, `--channel ''`
   without Chrome. Never Edge.
4. **The Wayback Machine's newest snapshot.** Recorded as what it is — `url:` the snapshot, `ref:`
   its timestamp, `original-url:`, `captured:` and a note — so it is never read as today's page.

`--render` and `--archive` go straight to route 3 or 4; `--no-render` and `--no-archive` skip them.
**When every route fails it exits 1 and says so. Report that page as unreadable; never quietly
substitute a search engine's summary of it.** Measured 2026-12-09: MobyGames' Cloudflare managed
challenge did not clear in Chrome, headless or headed, and the page came from a 2022 snapshot.

**When the user can open the page and the library cannot**, ask them to save it from their browser
("Save page as", HTML only) and store that file: `library.py page <url> --from-file <saved.html>`.
Nothing is fetched; the entry records `url` as the page, the file's own time as `saved:`, and a note
that it was saved by hand. A PDF works the same way.

**A page is a snapshot of something that moves, so it records what a refresh needs.** SOURCE.md
keeps the server's `etag:` and `last-modified:` when it sent them and a `sha256:` of `page.txt`;
`page --refresh <days>` adds a cadence. `update --pages` asks each page again with `If-None-Match`
and `If-Modified-Since`: a 304, or the same text by hash, only moves `checked:`. A real change keeps
the old text as `page-<date it was fetched>.txt` beside the new files. A wiki page is compared by
its revision. `check --stale <days>` lists pages due (past their own `refresh:`, else `<days>` since
last looked at) and `update --pages --stale <days>` asks only those. **A Wayback snapshot, a page
saved by hand with `--from-file`, a browser-rendered page, an `api` answer and a transcript are
never refreshed from the live site**: `update` skips each and says why. A sweep obeys robots.txt
(`guide fetch`).

**Many pages at once are one list, never a loop of `page` calls**:
`library.py page --from-list <urls.txt>`. One URL per line (`#` comments), each its own entry so
every `url:` stays true. Hosts are fetched in parallel (`--workers`, default 4), a host's URLs one
after another, robots.txt obeyed (a list is a batch even when a person wrote it), one Chrome at a
time for refused pages. A repeat of the same page is skipped; two URLs wanting the same entry name
fail the second rather than overwrite the first. Failures go to
`$RESEARCH_HOME/.batch/<list>-failures.txt`, itself a list: `page --from-list <that file> --resume`
retries them and skips what was saved.

**A paper's landing page keeps the paper.** When the page names its PDF in
`<meta name="citation_pdf_url">` — arXiv, OpenReview, ACM, bioRxiv and most journals do, for Google
Scholar — `page` fetches that PDF too (up to 50 MB) into `page.pdf`, records `pdf-url:`, and
`page.txt` holds the landing page's text and then, under `## The paper, from page.pdf`, the paper's,
so one grep finds the abstract and the method alike. A landing page the site refuses and that comes
back through the browser or the Wayback Machine still has its PDF followed: asked of the site
directly, then of the Wayback Machine. Checked live 2026-12-10: `arxiv.org/abs/1706.03762` kept its
2.1 MB PDF and 39 KB of text, and an OpenReview paper, whose landing page served a bot check, came
from the archive with its 3.4 MB PDF. A page whose path names a view and whose query names the page
(`forum?id=X`, `item?id=X`, `viewtopic.php?t=X`) is named with the id, so two of them never claim
one entry.

**A whole MediaWiki site is `wiki <any page of it>`**, into one `docs/<host>--wiki` entry: each
article's wikitext as `pages/<title>.wiki`, `TITLES.tsv` mapping file to title, page id, revision
and timestamp, and `api:` and `articles:` in SOURCE.md. `--dry-run` finds the API and counts the
articles first. It reads 50 articles a request through the API, sends `maxlag` and waits when the
wiki asks, obeys robots.txt as any crawl does, and saves its place after every batch, so `--limit`
or a stopped run continues with `--resume`. A wiki over 20,000 articles (`--max`) is refused with
its dumps named, and so is one whose robots.txt keeps clients off its API, Wikipedia included: use
the dumps, or `page` for the articles you need. Checked live 2026-12-10: RogueBasin (2,200 articles)
and ArchWiki (4,476) counted, 150 RogueBasin articles in 7.7 s. **`--images` takes the wiki's files
too**, into `files/` with a `FILES.tsv` that records each file's sha1, size and licence; filters,
bounds, resuming and the study-only rule are in `guide wiki`, and `wiki-info <url>` reports a wiki's
size and licence before anything is stored.

**A whole blog is `discover`, then that list**: `library.py discover <blog url> --out posts.txt`,
then `page --from-list posts.txt`. `discover` reads the blog's feed (its `<link rel="alternate">`,
else `/feed`, `/rss`, `/atom.xml`, `/index.xml` and the like) and its sitemaps (robots.txt's
`Sitemap:` lines, else the usual names at the root **and in the blog's own folder**, an index's
posts sitemaps preferred), keeps the URLs on the blog's host under the path the feed's posts share,
and drops tag, category, author and paging pages. A feed alone names only the newest posts, so when
no sitemap lists more, it follows the feed's own paging (RFC 5005 `rel="next"`, WordPress
`?paged=N`). `--prefix /posts/` overrides the path, `--limit` caps the list. It saves nothing
itself, so the batch keeps its politeness, resume and one entry per post. Checked live 2026-12-10:
danluu.com 153 posts, gridsagegames.com/blog 227 (its sitemap sits under `/blog/`), jvns.ca 618, in
6 to 16 s each. It reads feeds with feedparser, which `uv run` installs from the script's block.

**`--extract defuddle` or `--extract trafilatura` adds a Markdown `page.md`**, for a page whose
tables, code or links matter more than `page.txt` keeps. Both read the **saved** `page.html`, never
the URL, so the entry holds what was extracted from: defuddle through `npx` at a pinned version
(`DEFUDDLE` in `library.py`), trafilatura through `uv run --with`. A missing tool is a line in the
output, never a failed entry.

**Where a site publishes an API, ask it instead of scraping it: `library.py api <source> <query>`.**
`hn` (Hacker News stories, Algolia) and `hn-item <id>`, `arxiv` (export API, e.g. `all:roguelike`),
`ia-search` and `ia-item <identifier>` (Internet Archive), `steam <appid>` (store details). It keeps
the answer as served (`response.json` or `.xml`), a readable `page.txt`, and the exact request and
query in SOURCE.md, so the result can be asked for again and compared.

**A PDF URL goes through `page` too.** It keeps the file as `page.pdf`, which an agent reads
natively, and writes its text to `page.txt` with a `[page N]` line before each page, through
`uv run --with pypdf`, or pdfplumber when pypdf fails. Never PyMuPDF: it is AGPL. Without uv the PDF
is still kept and the run says the text is missing. Checked live 2026-12-09 on an arXiv PDF.

**A video's words — a talk, a devlog, a postmortem — are `library.py transcript <url>`.** It saves
the captions the host publishes, never the video: `transcript.vtt` as served, and `page.txt` with a
header (title, channel, date, duration, whether the captions were written by hand or generated) and
the text with rolling auto-captions folded back into lines and a `[mm:ss]` mark each minute. It runs
`uvx yt-dlp --skip-download` (YouTube and every site yt-dlp supports, asking as itself, no
impersonation, no config file or cookie of the user's), then youtube-transcript-api through
`uv run --with` for YouTube when yt-dlp fails for a reason of its own: never after a refusal. A
YouTube video waits its turn in the machine's queue and is never asked twice (`guide fetch`).
`--lang` takes one code, `en` by default. Needs uv; exits 1 naming the failures when neither works,
5 when YouTube is not to be asked. Checked live 2026-12-09 on a 2012 GDC-style talk: the
hand-written English track, chosen over the automatic and translated ones.

For any other entry that is not a git clone — a downloaded PDF, a mirrored docs site — fetch it
however the material requires, then
`library.py provenance <path> --url <url> --kind <kind> --ref <ref>` writes the metadata half, which
is the deterministic part and the part that gets skipped. `--json` on everything; `name` and `check`
are read-only, `add` and `provenance` write only inside `$RESEARCH_HOME`.

The provenance file's shape, since `check` enforces it and a reader may need to fix one by hand:
`url`, `kind` (`repo-clone`, `llms-txt-mirror`, `site-mirror`, `source-snapshot` or `asset-pack`),
`ref` (branch/tag/commit for a clone, fetch date for a mirror, version or revision for a snapshot),
`fetched`, `depth` when the history was deliberately deepened (see below), `text-only` when the
checkout is narrowed (see below), `license` (required for an `asset-pack`, and `--license` on `add`
and `provenance` records it anywhere), `downloads` for the file URLs an `asset` run fetched, and
`note` only when non-obvious — e.g. docs publishing from a different branch or repo than the one
cloned.

**A text-only clone is never stopped on size: clone it, and read the size `add` reports.** The
host's figure is the packed whole history with every binary, and a text-only depth-1 clone fetches
almost none of it. Measured 2026-11-29: `CleverRaven/Cataclysm-DDA` reported 12,256 MB and took 143
MB text-only (1.2%), after the old gate had made a subagent skip it. `add` prints the on-disk size
of every clone (`added … (143 MB on disk, text-only)`). Bring a figure back to the user only when
that number, not the host's, is surprising.

**`add --all-files` asks before cloning something the host calls large**, exiting 3 with the
reported figure rather than prompting — an interactive prompt inside an agent's Bash call hangs with
nothing to type into. `--yes` proceeds, `--min <MB>` moves the line (default 250 MB), `--depth N` or
`--full` clones more than one commit and records it. The check is GitHub's API, so a host it cannot
ask is never a host it refuses to clone from.

**Adding many `--all-files` clones at once, the exit-3 ones are the list to bring back.** Run the
batch, collect the entries that stopped on size, and put that list to the user, or rerun it with
`--yes` when they have already said to take everything. Seen 2026-11-25 on a 35-repo batch, before
text-only clones stopped being gated: four stopped (raylib, pydantic, crawl, nerd-fonts) and the
rest went in unattended.

**On Windows, two checkout failures are handled for you, and a third cannot be.** `add` clones with
`core.longpaths=true`, written into the clone's own config: without it a path past 260 characters
fails the text-only step, the entry falls back to every file, **and even that checkout silently
lacks the long-path files**. Measured 2026-11-26: `astral-sh/ruff` was 5 files short and
`CDDA-Tilesets` 232, both visible only in `git status`. Re-added, the tilesets went from 453 MB to
71 MB. A tree with a name Windows cannot store at all (`"` `:` `<` `>` `|` `?` `*`, as in
`g-plane/pretty_yaml`'s YAML-spec fixtures) fails at index time whatever the sparse set says; `add`
deletes the half clone and says so. Clone that one from Linux or WSL, or take a release archive (see
below). Never turn off `core.protectNTFS` to get past it: it is a security protection.

**The reported size is a trigger, never a prediction, and the warning deliberately quotes no
estimate.** Measured 2026-09-07 against five real full checkouts at depth 1: on-disk cost ran from
0.23× the reported size (`cpython`, 851 MB reported and 192 MB on disk) to 1.32× (`Roo-Code`, 359
reported and 473 on disk). A 5.7× spread, and not even an upper bound — a warning naming a predicted
figure would have been wrong by 4× in the reassuring direction.

## Clones hold text, because that is all anyone searches

**`add` clones text-only by default**: images, video, audio, fonts, archives, compiled objects and
model weights are left on the server, and everything a text search can read is checked out.
`--all-files` opts one entry out; a project's lens opts that project's clones out (below);
`RESEARCH_TEXT_ONLY=0` opts a whole machine out.

```shell
uv run $S/scripts/library.py add <url>               # text-only, the default
uv run $S/scripts/library.py add <url> --all-files   # every file, images and binaries included
uv run $S/scripts/library.py add <url> --images      # text plus images: sprites, palettes, no video or audio
uv run $S/scripts/library.py mode <entry> --images   # switch an existing clone in place (or --text-only, --all-files)
uv run $S/scripts/library.py add <url> --dry-run     # the two commands and the file it would write
```

**The exclusion cannot cost a search a single hit, and that is the only reason it is a default.**
Every format it skips is one ripgrep and grep already refuse to search — both treat a file with a
NUL byte in its first block as binary and skip it — so those bytes buy a search nothing. This is
also why it is not the same decision as excluding a _directory_, which makes a grep silently blind
and stays unadopted here for exactly that reason.

Verified end to end 2026-09-08 on `intellectronica/ruler`, 97% binary, the same commit cloned both
ways: **257 searchable files in both trees, the identical set**, `grep -rIl ruler` returning 190
files in both, and one file absent from the text-only clone — a 69 MB `.gif`. On disk, 141 MB became
**3.0 MB**, and `.git` 70 MB became **644 KB**.

That last number is the part worth knowing, because it comes from combining two things that each do
nothing alone. `--filter=blob:none` defers nothing on a `--depth 1` clone, since the checkout
materialises every blob at HEAD anyway; the sparse set alone shrinks the working tree while `.git`
stays exactly as large. Together, blobs the sparse set never wants are never fetched. A clone
carrying one without the other saves a fraction of what it appears to.

**Documents are kept, and PDFs are the reason.** A PDF is binary to a grep and readable by an agent,
so the line is document-versus-demo-asset rather than greppable-versus-not. Nine PDFs sit inside
repo clones today — 6.6 MB, **0.5% of the excluded weight**, including a 4.6 MB
`flameshot-documentation.pdf`. Half a percent of the saving removes the only case where this could
lose something a reader wanted. Ebook and office formats are kept on the same judgement. `.svg`
needs no exemption at all: it is text, so the NUL rule keeps it regardless.

**An entry whose checkout is narrower than its HEAD has to say so**, or a later grep that finds
nothing reads as an answer rather than as a question about what was checked out. `add` records
`text-only: yes`, and `check` reports both directions of drift — an entry claiming it over a full
checkout, and a sparse checkout nothing records, which also catches a path-based `sparse-checkout`
someone applied by hand.

`update` needs no special case: a shallow fetch and hard reset leave `core.sparseCheckout` and the
pattern list intact, confirmed on a real refresh.

**`--images` is for a game whose art is the point.** The user, 2026-12-09: "it might be useful to
keep the sprites or image assets, but not videos or audio". It is text-only with every image format
let back in (PNG, BMP, GIF, PCX, TGA, JPEG, ICO, LBM, WebP and kin), while video (MP4, Smacker,
Bink, FLIC...) and audio (WAV, OGG, VOC, MIDI, tracker modules...) stay on the server. The entry
records `images: yes` beside `text-only: yes`, and `check` reports a sparse list that disagrees with
it. **Switch an existing clone with `mode`, never by re-adding it**: it rewrites the sparse list and
the record together, fetching only the newly wanted blobs. Checked live 2026-12-09 on
`opentyrian/opentyrian`: `--images` kept its six icons, `mode --text-only` removed them, and `check`
found nothing.

**A project that needs the other files says so once, in its lens** (`guide lens`):

```toml
# .research/lens-<name>.toml
checkout = "all-files" # or "images", or "text-only"
```

Every `add` run at or below that directory then clones that way, and says which file asked. A flag
beats the lens, and the lens beats `RESEARCH_TEXT_ONLY`. Adding a repo the library already holds
**widens** it to what the lens asks and never narrows it, since another project may rely on what is
there. `mode <entry>` with no flag applies the lens to one clone. It covers clones only: `unpack`
and `svn` snapshots stay text-only. Added 2026-12-13, the user: "there should be an option to keep
non-text stuff in a config for the repo" (a game's study needs sprites and sound that a text-only
clone leaves on the server).

## When there is no git repo to clone

Some projects worth reading publish no clonable git: a self-hosted forge that wants a login, a
Subversion repository, a source tarball on a download page. Get the source anyway. Hand-grabbed code
still beats prose about it, for the same reason a clone does. Two commands cover the shapes seen so
far, and both keep what `add` keeps, land in `docs/<name>/` and write a `source-snapshot` provenance
file with `text-only: yes`:

```shell
uv run $S/scripts/library.py unpack <archive> --name <host>--<project>-<version> --url <u> --ref <version>
uv run $S/scripts/library.py svn <http url of a directory>/   # named <host>--<path>-r<revision>
uv run $S/scripts/library.py svn <url>/ --resume              # after a dropped connection
```

- **`docs/`, never `repos/`.** `check` treats anything under `repos/` without a `.git` as a clone
  that failed partway, which is the right reading there.
- **`unpack` takes an archive you downloaded** (any `.tar.*` or `.zip`) and opens the archives
  inside it, up to three levels deep, each into `<name>.d/` beside where it sat. That inner layer is
  the point: Tales of Maj'Eyal 1.7.6 ships its Lua as `.team` zips inside the tarball. Measured
  2026-11-26, a 477 MB download unpacked in 29 s to 6,040 files and 109 MB, 2,790 of them Lua, and
  unpacking the outer layer alone keeps almost none of it. `--skip <text>` leaves out paths
  containing the text. Write one starting with `-` as `--skip=-gfx.team`, since argparse otherwise
  reads it as a flag, and PowerShell splits an unquoted `-gfx.team` into two arguments besides. That
  split silently skipped every `.team` archive in the first, hand-run extraction. A single wrapper
  directory is hoisted away, members that would land outside the entry are refused, and a name the
  filesystem cannot hold fails alone rather than taking the snapshot with it.
- **A self-hosted GitLab may refuse anonymous reads entirely.** Its explore page lists no public
  projects and the clone asks for a login. ToME's `git.net-core.org` did that on 2026-11-26, and the
  release source tarball on the project's own site was the way in.
- **`svn` needs no svn client.** It walks the server's HTTP directory index, plain or XML, and
  records the revision the index states. Files whose extension says binary are never fetched.
  SourceForge took about 7 s a file and dropped connections (`WinError 10060`) partway through
  Liberal Crime Squad's trunk, so it retries six times with a growing pause and keeps every file
  that arrived. A run that still lost some writes its provenance, exits 1 and names `--resume`,
  which fetches only what is missing. If someone commits during the walk, the `note` says which two
  revisions the files may mix. Liberal Crime Squad's trunk finished at r864: 289 files, 5.3 MB.
  SourceForge's "download snapshot" zip returned 404.
