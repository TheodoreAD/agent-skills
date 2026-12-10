---
status: landed
updated: 2026-12-10
---

# Research library requires uv and reads whole wikis and blogs

## Context

The user asked on 2026-12-10 for the library to keep non-software material: papers, wiki articles
"or entire wikis if possible", and blogs, with the article's own images and never videos, ads or
banners. Article images in `page` landed first (`aeec5fb`). What the library had before that:

- **Papers**: a PDF through `page` (kept as `page.pdf` with its text through pypdf), and `api arxiv`
  for metadata. An `arxiv.org/abs/<id>` URL saved the abstract page only.
- **Wiki articles**: one page at a time through the MediaWiki API. No whole-wiki command.
- **Blogs**: one page at a time, or `page --from-list` over a list made by hand. No discovery from a
  feed or a sitemap.

Measured on the real library that day: 235 pages, 2 docs, 111 assets, 4 `page.wiki` entries, no
`page.pdf` entry, and no page with its images.

The user then asked whether the skill should require uv so it can use third-party libraries rather
than maintain hand-rolled code, and chose (2026-12-10) **uv runs the scripts**: each script declares
its dependencies inline (PEP 723) and ships a `<script>.lock` beside it, so `skills update` moves
the code and the pinned versions together. The user's words: "you may amend the global rule for
skills that have very large code files already, it's not tenable", and "the 350ms is barely
noticeable, since this skill won't be used many times per minute". Something larger than one skill,
such as an MCP server with many optional tools, may be reconsidered later.

Measured on Windows, uv 0.13.9, a script declaring feedparser and trafilatura: 3.8 s and 46 MB of
cache on the first run, 0.3–0.4 s on every later run (offline too), against 0.05 s for bare Python.
`uv lock --script` resolved 16 packages and wrote `probe.py.lock` beside the script.

## What a library would replace, measured

`library.py` is 4,759 lines and `package_health.py` 2,433. By section, the code a library could take
over is smaller than the total suggests:

- **HTML to text** (`page.txt`, ~130 lines plus the parser classes): trafilatura is the candidate.
  It has to match what the hand parser now does — infobox and table text, the image region choice —
  on a measured re-run over saved pages before it replaces anything.
- **robots.txt** inside the politeness layer (446 lines): protego reads wildcards the stdlib parser
  does not. The pause per host and `Retry-After` handling stay ours either way.
- **New code not written**: feed parsing (RSS 0.9x–2.0, Atom, their malformed variants) is
  feedparser's job, and is the first dependency taken.

Everything else — naming, provenance, clones, check, index, package health against registry APIs —
is the skill's own logic and no library replaces it.

**plan-conveyor stays standard-library**, asked by the user 2026-12-10 to do the same "if you find
that we could drop a good amount of its code". `plans.py` is 12,671 lines; its largest sections are
store sync (2,146), the command layer (2,008), attachments (1,213) and migration (1,151), all the
skill's own logic. The hand-rolled parts a library could take are the frontmatter reader (~110
lines, a deliberately narrow YAML subset whose round-trip a YAML library would not preserve) and the
comment-preserving config writer (~80 lines, which `tomlkit` could replace but which also rewrites a
commented example in place, something `tomlkit` does not do). About 200 lines of 12,671, for a skill
an agent calls at the start of every session and many times within it, where 0.35 s per call does
add up. Not worth it.

## Recommended direction

1. **uv as the runner** (in progress): a `# /// script` block and a `uv run --script` shebang on
   `library.py`, `library.py.lock` beside it, every command in SKILL.md and the references spelled
   `uv run <path>`, `compatibility:` naming uv. `tests/unit/test_script_floor.py` keeps the
   standard-library rule for scripts with no block and, for a script with one, checks that every
   third-party import is declared and that the lock exists. `skill-authoring-taudelta`'s rule and
   the global "Setting or changing a Python project's version floor" rule in power-user-linux-setup
   are amended to match.
2. **Blogs**: a `discover <url>` command that finds a site's feed (`<link rel="alternate">`, then
   `/feed`, `/rss`, `/atom.xml`, `/index.xml`) or its sitemap (robots.txt `Sitemap:`, then
   `/sitemap.xml`, following a sitemap index), filters by path prefix, and writes the URLs one per
   line for `page --from-list`. feedparser reads the feeds.
3. **Whole wikis**: a `wiki <url>` command over the MediaWiki API (`generator=allpages` with
   `prop=revisions`, 50 pages a request, `maxlag`, the continue token kept so a stopped run
   resumes), into one `docs/<host>--wiki` entry with a `.wiki` file per page and a title index. It
   refuses a wiki larger than a cap and names the wiki's dumps instead, and obeys robots.txt as a
   batch does.
4. **Papers**: an `arxiv.org/abs/<id>` URL also saves the PDF.
5. **Measured swaps**, each its own commit and only on evidence: trafilatura for `page.txt`, protego
   for robots.txt.

## Progress

Steps 1–4 landed on 2026-12-10, each pushed and reinstalled on Windows and in WSL:

- **The runner**: `0cafdf1` (the repo rule and gate), `002ee01` (the switch), and the global rule in
  power-user-linux-setup `2f13460`.
- **Blogs**: `474b22a`. Live: danluu.com 153 posts, gridsagegames.com/blog 227, jvns.ca 618.
- **Wikis**: `fc0ab75`. Live: RogueBasin 2,200 and ArchWiki 4,476 articles counted, 150 mirrored in
  7.7 s, Wikipedia refused by its robots.txt with the dumps named. A whole run to the end of a
  multi-thousand-article wiki has not been done.
- **Papers**: `cfe08de`, through `citation_pdf_url` rather than an arXiv special case. Live:
  arxiv.org/abs/1706.03762 kept its 2.1 MB PDF.
- **Fixes found on the way**: a page's image count is `figures:`, never the clone flag `images:`
  (`5403ad7`); a page named by its query keeps the id, and the Playwright hint runs through uv
  (`35431fe`).

**trafilatura for `page.txt`: measured and declined** (`d0615a0`). Over the real library's 166 saved
HTML pages, ours came out near-empty on 10 where trafilatura failed on 1, every one a wrapper around
the whole page whose class carried a furniture word. A Readability-style second pass without the
class rules fixed all 10, leaving ours at 0 such pages against trafilatura's 1, 133 of 166 within
20% of its length, and more headings and list items kept. The 10 real pages' `page.txt` still hold
the old extraction until re-extracted from their saved `page.html`.

The 10 real pages were then re-extracted from their saved `page.html` at the user's request. Their
old `page.txt` turned out not to be empty — they predated main-text extraction and held the whole
page — so the rewrite took out Steam's menus and footer and added the metadata header.

**protego for robots.txt: measured and adopted** (`1e3443d`). Over the robots.txt of the 101 hosts
the library holds pages from, 2,512 probe answers disagreed with the stdlib parser, from three
faults each seen on a library host: wildcards ignored (fallout.wiki), two `User-agent: *` groups not
merged (irontowerstudio.com), and `Disallow: /TR/?` read as all of `/TR/` (w3.org).

**The last gaps, closed the same day.** A refused paper page read through the browser or the Wayback
Machine now still follows its `citation_pdf_url` (`385acd6`; live, an OpenReview paper came from the
archive with its 3.4 MB PDF). Refreshing a changed page with figures crashed, because `images/` is a
directory, and now refetches them (`af3807d`). And `wiki` ran end to end on the whole of RogueBasin
into a throwaway root: 2,377 articles, 8.6 MB, 0.9 minutes, no resume state left, and `check` clean
but for the index, which needs a re-run after any new entry.

Every step of the recommended direction has landed. Nothing here needs a decision.

## Open questions
