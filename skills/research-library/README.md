# research-library

Cloned source outside your repos, for your agent to grep instead of the web.

When a coding agent needs to know how a library behaves, it usually searches the web or fetches a
docs page. What comes back is a summary of a summary: rendered prose that may describe another
version, or a feature that was never built. The code, the tests and the changelog have the real
answer. And an agent reads a local tree far better than it pages through a website one fetch at a
time.

research-library gives your agent one directory, `~/research` by default, outside all your projects.
It holds shallow clones of the repos you keep referring to, plus PDFs and mirrored docs sites. The
agent checks there first, clones what's missing with one command, and searches it locally. Every
project on the machine shares the same copies.

It works with any agent that reads [Agent Skills](https://agentskills.io): Claude Code, Codex,
Cursor, Copilot, Gemini CLI and others.

## What you get

- One command to add a repo. It clones shallow, names the entry `<host>--<owner>--<repo>` from the
  clone's real remote, and writes a small provenance file recording the URL, commit and date. You
  always know which version you are reading.
- Clones hold text only, by default. Images, video and compiled files stay on the server, since grep
  skips them anyway. On one real repo that took the clone from 141 MB to 3 MB, with the same 257
  searchable files in both.
- Source with no git to clone, too. One command unpacks a release archive text-only, opening the
  archives inside it; another mirrors a Subversion tree over its web view, with no svn client and
  resuming after a dropped connection.
- One command to keep a web page, such as an article, a devlog post or a wiki page. It saves the
  HTML, the article's text under a header of its title, author and dates, the whole page's text
  beside it, and the provenance file. A wiki page comes through the wiki's own API, with its
  wikitext and revision. A site that refuses the tool is read in your installed Chrome, running the
  page's own scripts and nothing more, or else from the Wayback Machine, recorded as a dated
  snapshot. When nothing works it fails loudly rather than guessing.
- A check for the links in a note or report: each cited URL is already in the library, live, dead
  but archived, or dead and never archived, which is how an invented URL shows up before anyone
  relies on it.
- Assets kept whole when the images are the point: tilesets, sprite sheets, sample art. One command
  downloads them, unpacks any archive with every file kept, and records the page and the licence.
  Where a site only offers a button (Kenney, itch.io), an optional browser script clicks through the
  free download for you; it never logs in or pays. Every stored file is listed with its hash and
  exact origin, next to a snapshot of the page as it was, so anything you use can be traced back.
- Whole wikis, sprites included. Fan wikis (Fandom, wiki.gg, Miraheze and any other MediaWiki) hold
  a game's sprites, tilesets and screenshots. `wiki-info` reports a wiki's size and licence,
  `wiki --images --dry-run` counts and sizes what the filters would keep, and `wiki --images` takes
  the articles and the files through the wiki's own API, politely and resumably, with each file's
  hash and licence (`unknown` when the wiki says nothing) recorded and marked study-only.
- YouTube, politely. A video's or channel's facts with the day read, what it says, its top comments
  pictures at chosen seconds, and its sound, whole or as a clip of where a phrase is said (for
  private study; YouTube's terms do not allow downloading). Every session on the machine waits in
  one queue, a minute or more between requests, a refusal stops all of them, and what was answered
  once is read from disk.
- What is on screen in a video. `watch` has Google's Gemini API watch a public video and answer a
  question, on a free key you create in a project with no billing account. It stays under the free
  day's 8 hours, stops on any limit or payment answer, and refuses while YouTube has refused this
  machine.
- Holdings that move. `export` copies chosen entries to another folder, project or disk with their
  licences and manifests, `--link` hard-links instead of copying, and `import` merges a tree back
  into a library without overwriting anything it disagrees with.
- Several drives. A library can be several roots read as one: a primary on the fast drive for repos
  and small things, a bulk root on a bigger one for mirrored wikis and archives, an archive root for
  cold storage. `archive` grabs something large into the bulk root, `prune` drops what is not needed
  and records what it dropped, `move` sends an entry between roots with its provenance, and a root
  that is unplugged is reported plainly instead of failing every command.
- One dossier per subject. `dossier.py` gathers a game's or product's store page and screenshots,
  its most helpful reviews mined by keyword, its Wikipedia and fan-wiki pages, and the professional
  reviews a project lists, with each quote checked against the saved page, into a file of YAML front
  matter, hand-written sections and generated blocks. A project keeps only its list of subjects.
- Updates that don't destroy anything. One command refreshes every clone, and it leaves alone a
  clone that someone deliberately deepened to read its history. Saved pages are asked again
  conditionally, and a page that really changed keeps its old text beside the new.
- A disk report that says which entries are big and why: history, vendored code, or binaries nobody
  can search.
- Third-party content kept out of your repos. Anything inside a project's working tree gets read as
  trusted project context by every repo-wide search, which is how a cloned README becomes a prompt
  injection. Outside the repo, it is read only when a task names it.

## Its second job: judging a dependency

Before you add a package, the agent can check it against the registry, GitHub and the project's own
source instead of a search summary. PyPI, npm, crates.io, apt and GitHub-release-only tools are all
covered. Real output, trimmed:

```
$ uv run package_health.py pypi httpx
httpx 0.28.1  —  The next generation HTTP client.

maintenance
  releases         67 stable releases, 0 in the last year
  first / last     2019-07-19 … 2024-12-06
  since last       662d
  pre-releases     9, latest 2026-08-31   — not counted above; a dev line moving is not the stable line moving
  last push        2026-03-29 (184d ago)
  not scored       15525 stars, 2643 forks
  humans/365d      4 over 5 commits
  bus factor       2

ships (0.28.1)
  linux x86_64     pure-Python wheel, installs anywhere
```

Over 15,000 stars, a pre-release last month, and no stable release in almost two years. Whether that
matters depends on what you need from it. The point is that you see it before choosing, and that
stars are listed as "not scored" on purpose.

It also reports what installing actually downloads (wheel or source build, npm platform packages,
install scripts that run code on your machine), each version floor compared with your machine, and
how far an apt package lags behind upstream. And who else depends on it, the size of what it pulls
in, and whether the version you would pin has a known vulnerability, from deps.dev and OSV:

```
$ uv run package_health.py npm express --at 4.17.1
reach and risk (npm:express at 4.17.1; deps.dev, OSV)
  dependents       1,494 direct, 3,218 in all at 4.17.1 — deps.dev's crawl, not a census
  downloads        908,533,126 last month (api.npmjs.org)
  dependency tree  30 direct, 49 in all, resolved by deps.dev
  VULNERABLE       2 known at 4.17.1 (OSV):
    GHSA-qw6h-vgh9-j6wx (LOW, fixed in 4.20.0, 5.0.0) express vulnerable to XSS via response.redirect()
    GHSA-rv95-896h-c2vc (MODERATE, fixed in 4.19.2, 5.0.0-beta.3) Express.js Open Redirect in malformed URLs
```

## Why not just let the agent search

Search is fine for finding which project to look at. It is a poor way to learn what that project
does. Two cases from building this skill: a docs page described a GNOME keybinding schema that did
not exist in the installed version, and a project's README advertised a lookup feature whose name
appears nowhere in its code. One grep settled each. A summary would have repeated both.

## Install

```shell
npx skills add TheodoreAD/agent-skills --global --skill research-library
```

Nothing else is needed. The first time it is used the agent asks where the library should go and
runs `library.py init`, which creates `~/research` (or wherever `RESEARCH_HOME` points). From then
on, ask things like "how does httpx decide whether to follow a redirect?" or "is this package still
maintained?". It loads by itself on questions like those. No line in your own `AGENTS.md` is needed:
measured with no global instructions file at all, questions about how a library behaves selected it
8 of 8 times, and it answered them from a clone with no web fetch.

Needs [uv](https://docs.astral.sh/uv/), which runs the scripts with their pinned dependencies and
fetches Python 3.11 or newer if the machine lacks it, and git. `gh`, logged in, for the GitHub half
of the package report.

## What it touches

It writes only inside the library directory, never into a project. It uses the network for the
clone, Subversion, page and asset URLs you give it and for public, read-only registry and GitHub
APIs, through your own `gh` login. The complete list, command by command, is in
[`references/disclosure.md`](references/disclosure.md).

## Read more

- [`SKILL.md`](SKILL.md): what your agent reads on every use — the order to look for a source in,
  and which command does what. Each moment's full procedure is a file in `references/`, printed by
  `library.py guide <moment>`.
- [`references/rationale.md`](references/rationale.md): why a shared library, the naming rule, and
  why embeddings and RAG were looked at and left out.
- [`references/dependency-health.md`](references/dependency-health.md): what each package-health
  number hides, and each registry's traps.
