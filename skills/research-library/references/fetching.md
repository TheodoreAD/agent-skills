# Fetching politely, and checking what a note cites

How the commands that reach the network behave, and the check to run before handing over anything
that cites URLs.

**A page its site closes to robots is skipped.** A command that names one URL (`page`, `api`,
`asset`, `discover`, a one-entry `update --pages`) fetches nothing but robots.txt, says
`closed to robots: <url>` and exits **4**: not a failure, and not a missing page. Then:

1. **Look for another source, with some effort**, before anything else: two other searches worded
   differently, the publisher's or author's own copy, an archive (`page --archive` reads the Wayback
   Machine's and asks the closed site for nothing), a preprint or an accepted manuscript.
2. **If none serves, weigh the risk.** Where reading on could get the user's address blocked, or the
   site's terms forbid it, ask the user (in a session with a driver: the driver) and **do not use
   the flag before the answer**.
3. **Then** rerun with `--despite-robots "<what else was tried>"`. The words are required, and go
   into the entry's SOURCE.md as `despite-robots:`.

A page the user names themselves is read: pass the flag and say so
(`--despite-robots "the user named this page"`).

A redirect into a closed page is refused the same way. A closed figure or Markdown alternate beside
an open page is left out, and the entry names closed figures as `images-closed:`. When robots.txt
itself cannot be read (a 5xx, no answer), the one named page is still asked for.

**An API its site documents for programs is not a closed page**: it has terms and limits of its own,
and those are kept to. The list is `DOCUMENTED_APIS` in `scripts/library.py`, each with the address
of its documentation: arXiv's query API (one request every three seconds), English Wikipedia's and
PCGamingWiki's `api.php`. Anything not listed stays under robots.txt, another wiki's API included,
and `wiki` and `wiki-info`, which mirror a whole site, do not use the list.

**Fetching many URLs obeys robots.txt, with no override.** Every command that reads more than one
URL on its own (`svn`, `asset` with several URLs, `update --pages`, `cite-check`,
`manifest --capture-page`, `wiki`, `page --from-list`) reads each host's robots.txt once per run and
skips what it disallows (RFC 9309: a 4xx means no rules, a 5xx or no answer means disallow; `*` and
`$` wildcards, the most specific rule winning, and two groups for one agent merged, all read by
protego since 2026-12-10, after the stdlib parser got each of those wrong on hosts the library
uses), asks robots.txt again before following a redirect, waits at least a second between requests
to one host (longer when its `Crawl-delay` says so), and waits out a 429 or 503's `Retry-After` up
to two minutes. The User-Agent says which kind of fetch it is:
`research-library/1 (User-Specified; ...)` for a URL a person named, `(Autonomous; ...)` for a
crawl, a refresh or a cite-check. A skipped URL is reported as skipped, never as missing.

**One request gets 120 seconds in all**, a second more for every 10 kB that arrive, so a large
download is not cut off, and one page in a browser gets 300. What takes longer is tried once more
and then fails that URL alone; a list goes on to the next.

**YouTube has one queue for the whole machine** (`scripts/polite_youtube.py`), because a refusal is
against the address, not the session. On 2026-12-30 two sessions fetched at once, about 260 video
lookups unpaced and about 40 transcripts 8 s apart, and drew a 429; 75 s apart afterwards did not.
Every request to youtube.com, youtu.be, ytimg.com or googlevideo.com, by `transcript`, `page`,
`asset` or `cite-check`, takes a turn:

- one at a time across processes, 60 to 90 seconds apart, at most 150 in any 24 hours;
- a 429, or a bot check, stops every session for 2 hours, and a second one within a day for 24;
- nothing is retried, no browser is opened on YouTube, and no second route follows a refusal;
- `transcript` keeps what it was told, "no captions" for a week, and asks one language;
- the record is `state.json` and `log.jsonl` in `~/.local/state/research-library/youtube/`, the
  answers in `~/.cache/research-library/youtube/` (`$XDG_STATE_HOME`, `$XDG_CACHE_HOME`).

The limits are constants with no flag or variable: whoever is in a hurry is who they are for. They
cover this machine's one operating system, so a WSL distro beside it has a queue of its own.

**Before handing over a note, plan or report that cites URLs, run `library.py cite-check <file>`.**
It classifies every URL in it: `library` (with the entry's path; a URL below a cloned repo counts),
`live` (with where a redirect ended), `refused` (the site would not answer this client, so nothing
is known), `archived` (dead now, captured by the Wayback Machine once), `dead` (dead, and the
archive could not be asked) or `invented` (dead and never archived: likely a URL nobody ever
published). It exits 1 when any is `invented`; find the real source or drop the claim. `--save`
stores each live one as a page entry. Reserved example hosts (`example.com`, `.test`, `localhost`)
are not checked, and a URL robots.txt disallows is `disallowed`, not fetched.

## Finding what is already here, and the order of routes

Check `$RESEARCH_HOME/repos/`, `docs/`, `pages/` and `assets/` for existing material on the topic
before reaching for WebFetch/WebSearch or cloning a fresh copy. **Read `$RESEARCH_HOME/INDEX.md`
first** when it exists: one line per entry (name, what it is, kind, date, licence, URL), written by
`library.py index`, with `catalog.jsonl` beside it for scripts. `index --grep <word>` and
`index --kind page|repo|doc|asset` print the matching lines without rewriting anything. Rerun
`index` after adding entries; `check` reports an index that no longer lists what the store holds. A
`summary:` line in an entry's SOURCE.md is what the index shows; without one it takes the page's
title or the README's first heading. A project's own `AGENTS.md` may already point at the specific
entry relevant to that project. **Before reading inside a big entry, `library.py map <entry>`**: its
tree two levels down with file counts and approximate tokens (characters / 4) per directory, binary
bytes apart, and where its README, licence, docs and tests are, so you open the right files first.

**Which route, in what order.** Stop at the first that answers the question:

1. **The index and what is already here** — `INDEX.md`, then a grep over the entry. Zero network.
2. **A clone** (`add`) when the question is how something works: code, tests and changelogs answer
   what prose cannot. One clone beats any number of page fetches into the same project.
3. **A site's own structured source** — `api` for Hacker News, arXiv, the Internet Archive and
   Steam; `page` on a wiki URL, which goes through the wiki's API by itself; `screenshots` for a
   game's own store screenshots (a Steam name or appid, or an itch.io or GOG page's address; a press
   kit is `page` then `asset`), kept as an asset entry licensed study only (art research compares
   pictures, and these are the ones the game's makers chose to show).
4. **`page`** for one article, post or PDF, and **`transcript`** for a video. One call per URL; past
   five pages on one question, stop and ask whether a clone or an `api` query would answer it.
5. **A web search**, only to find _which_ source to fetch with 1-4, never as the answer itself. When
   a source could not be read, say so; a search snippet is not a substitute for it.
