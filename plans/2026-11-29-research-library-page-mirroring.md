---
status: landed
updated: 2026-11-29
source_repo: personal/ataraxia
source_session: f32afb1a-06c9-488f-a21c-c02b197c57b6.jsonl
source_moment: 2026-11-29
source_plan:
---

# research-library: a command to mirror one web page into pages/

## Context

`library.py` clones repos (`add`), unpacks archives (`unpack`) and walks Subversion (`svn`), but a
web page for a project with no repo is saved by hand, then `provenance` writes its metadata. On
2026-11-29 a research subagent saved eleven Caves of Qud and Cogmind pages (wiki, devlogs, the
Cogmind manual, blog posts) and wrote the script below for it: raw HTML as `page.html`, readable
text as `page.txt`, and MediaWiki wikitext kept as-is with `--raw-wiki`. `library.py check` passed
on all eleven.

The user, asked whether to keep it, chose to file it here so a session in this repo can turn it into
a command.

## Evidence

- The entries it made: `$RESEARCH_HOME/pages/qud-wiki-options`, `qud-wiki-controls`,
  `qud-wiki-reputation`, `qud-wiki-ten-things`, `qud-devlog-2021-05-14-points-of-interest`,
  `qud-devlog-2022-05-06-nearby-objects`, `qud-devlog-2023-11-24-poi-button`, `cogmind-manual`,
  `cogmind-blog-map-dynamics-2-0`, `cogmind-blog-message-log`, `cogmind-blog-item-searching`.
- The script, verbatim, written by the subagent (not reviewed beyond reading it):

```python
"""Mirror one web page into a research-library pages/ entry: page.html (raw) + page.txt (text).

Usage: python -I mirror_page.py <url> <entry dir> [--raw-wiki]

--raw-wiki: the URL returns MediaWiki wikitext (action=raw); saved as page.txt as-is, no HTML.
"""

import sys
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9",
    "Accept-Language": "en-US,en;q=0.9",
}
SKIP = {"script", "style", "noscript", "svg", "head", "nav", "footer", "form"}
BLOCK = {
    "p",
    "div",
    "br",
    "li",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "tr",
    "pre",
    "blockquote",
    "section",
    "article",
    "ul",
    "ol",
    "table",
}


class Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in SKIP:
            self.skip += 1
        elif tag in BLOCK:
            self.out.append("\n")
        if tag == "li" and not self.skip:
            self.out.append("- ")
        if tag in {"h1", "h2", "h3", "h4"} and not self.skip:
            self.out.append("#" * int(tag[1]) + " ")
        if tag == "img" and not self.skip:
            alt = dict(attrs).get("alt")
            if alt:
                self.out.append(f"[image: {alt}]")

    def handle_endtag(self, tag):
        if tag in SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag in BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def main() -> None:
    url, dest = sys.argv[1], Path(sys.argv[2])
    raw_wiki = "--raw-wiki" in sys.argv
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=60) as r:
        body = r.read().decode("utf-8", errors="replace")
    dest.mkdir(parents=True, exist_ok=True)
    if raw_wiki:
        (dest / "page.txt").write_text(body, encoding="utf-8")
    else:
        (dest / "page.html").write_text(body, encoding="utf-8")
        p = Text()
        p.feed(body)
        lines = [ln.rstrip() for ln in "".join(p.out).splitlines()]
        text, blank = [], 0
        for ln in lines:
            blank = blank + 1 if not ln.strip() else 0
            if blank <= 1:
                text.append(ln.strip() if ln.strip() else "")
        (dest / "page.txt").write_text("\n".join(text).strip() + "\n", encoding="utf-8")
    print(dest, (dest / "page.txt").stat().st_size)


if __name__ == "__main__":
    main()
```

## Open questions

One page per call, decided 2026-11-29 when building it: a list into one entry would need a per-file
origin record to say which text came from which URL, which `asset` has and a page set does not, and
one call per page keeps every entry's `url` true. The Cogmind posts become three entries, which the
`<host>--<slug>` names group together anyway.

## Recommended direction

- A `library.py page <url> --name <slug>` that writes `pages/<slug>/page.html` and `page.txt` and
  the `site-mirror` provenance in one step, as `add` does for clones, so the metadata half is never
  skipped.
- [PITFALL: the script sends a browser's User-Agent. The machine's rule is to identify an automated
  client generically, not impersonate a browser; use a plain client name, and treat a site that
  refuses it as one to fetch another way.]
- Keep `--raw-wiki` (MediaWiki's `action=raw` gives the page's own text, cleaner than parsing
  rendered HTML); detect it from the URL rather than a flag if that is reliable.

## Done 2026-11-29

`library.py page <url> [--name] [--raw-wiki] [--note] [--dry-run]` writes `pages/<host>--<slug>/`
with `page.html`, `page.txt` and a `site-mirror` `SOURCE.md` in one call. The kind stays
`site-mirror`, as the eleven hand-saved pages already were, so the store's kind vocabulary did not
change. The slug comes from the last path segment, or from a wiki's `title=`. A URL with
`action=raw` is detected and kept as wikitext. It fetches through the library's existing
`LiveFetcher`, which sends this library's `USER_AGENT` and retries, so the pitfall about
impersonating a browser is closed.

The text extraction goes beyond the ad-hoc script in two ways. Both were found on a real page,
docs.python.org's Unicode HOWTO:

- **Navigation marked by role:** it skips `<div role="navigation">` and the other page-furniture
  roles as well as `<nav>`. A skipped element ends at the end tag of its own name, counting only
  that name's nesting, because real pages leave `</li>` out.
- **List markers:** a `-` or `#` waits for the item's first real text, rather than landing on a line
  of its own.

Verified by six tests in `tests/unit/test_library.py` (`test_page_*`), and by real runs into a
throwaway store: the Unicode HOWTO (723 lines of text, starting at `# Unicode HOWTO`) and
`en.wikipedia.org/w/index.php?title=Roguelike&action=raw` (kept as wikitext). `check --strict`
passed on both.

## Migrated to

- **How and when to use it**: SKILL.md's paragraph "One web page … is `library.py page <url>`",
  which also carries the User-Agent rule from this plan's PITFALL.
- **Why one URL per call**: `cmd_page`'s docstring in `scripts/library.py`, and a `Rejected:`
  trailer on commit `8d85720`, which also records why there is no `article` kind.
- **Why the text extraction skips by role and counts only its own tag**: `_PageText`'s docstring and
  `_PAGE_SKIP_ROLES`' comment.

Deliberately not migrated: the subagent's script, kept verbatim above. The command replaces it, and
`plans.py archive --show 2026-11-29-research-library-page-mirroring.md` reads it back.
