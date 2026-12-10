# Judging a candidate dependency

`$S` below is this skill's directory, `~/.agents/skills/research-library`. Shell variables do not
survive between an agent's commands, so write the path out in full on each call.

Picking a library or a tool is the same activity as SKILL.md's "grep the real source, don't trust
docs/README prose", one step earlier: the question is what the source says, not what the summary
claims. **Judge a package from its own registry metadata and file list rather than from a search
summary** — this is what to look at once you are there.

**Judge each candidate against an absolute bar, on its own, before any head-to-head.** Popularity is
a weak signal past a threshold and is never a tiebreaker — a less popular project that clears the
bar beats a more popular one that does not. Stated 2026-08-30 while choosing between two Telegram
libraries, and it is the reason the script prints stars under `not scored`.

```shell
uv run $S/scripts/package_health.py pypi <name>
uv run $S/scripts/package_health.py pypi anyio --clone $RESEARCH_HOME/repos/github.com--agronholm--anyio
uv run $S/scripts/package_health.py pypi shellcheck-py --upstream koalaman/shellcheck
uv run $S/scripts/package_health.py npm @biomejs/biome
uv run $S/scripts/package_health.py crates ripgrep
uv run $S/scripts/package_health.py apt ripgrep
uv run $S/scripts/package_health.py github BurntSushi/ripgrep
```

Run through uv, `S=~/.agents/skills/research-library`. **The source is a required subcommand** —
`pypi`, `npm`, `crates`, `apt` or `github`, with no default, so name it every time; the retired
`package_health.py <name> <owner/repo>` form exits 2 naming its replacement. When one tool is
offered through several channels — a PyPI or npm wrapper, a crate, an apt package, a release binary
— run each channel's source and compare what they ship and cost. The package's own GitHub repo is
read from its metadata and the report's `repo from` line says where; pass `--repo <owner/repo>` when
that lookup is wrong or missing. Registries over HTTPS, GitHub through `gh api` so it uses your own
token and rate limit. `--json` for the whole answer on every source.

The axes every source reports where they apply, and what each is for:

- **Maintenance** — releases on the **stable** line and their median gap, last push against last
  release (which separates "actively developed, slow to release" from "stalled"), human contributor
  count and bus factor over the last year, time to close an issue, archived flag, licence, yanked or
  deprecated releases.
- **Typing**, for dynamically typed ecosystems only — PyPI's `py.typed` (with `--clone`) and npm's
  own types against a separate `@types/…` against neither. For Python, also the project's own
  type-checker config and its strictness, which predicts what leaks. Then measure: run **your**
  checker in **your** mode over a small real usage sample. Nothing else tells you what your gate
  will say.
- **Battle-tested** — with `pypi --clone`: test-to-source ratio against hand-written source
  (`--generated <glob>` marks a mechanical layer), whether coverage is enforced in CI or only
  reported, and what the CI workflows actually cover.
- **Fit** — runtime dependency count and names (never the raw `requires_dist`, which is mostly
  extras), version ceilings and whether they bind the distributed artifact or only the dev lockfile,
  licence compatibility, and whether the thing can be exercised offline.
- **Ships** — what installing the latest stable release actually downloads, and its size: the
  adoption cost. What that means differs per source; see below.
- **Floors** — every minimum version the metadata states, never inferred, each compared with this
  machine where that is cheap: `requires_python` against this `python3`, the glibc floor a
  `manylinux` tag or a `libc6` dependency states against this machine's glibc, `engines.node`
  against this `node`, a crate's MSRV, the libc family an asset name states. `NOT MET HERE` is the
  finding; `not compared` says why it was not.
- **Reach and risk**, on `pypi`, `npm` and `crates` — from deps.dev and OSV, keyless, each line
  degrading on its own to `not answered` rather than failing the report. Who depends on it (deps.dev
  counts per version, so a release a few days old borrows the newest older count and says so), last
  month's downloads, the size of the resolved dependency tree, **known vulnerabilities at the judged
  version** with severity and the versions that fix them (`VULNERABLE` is the finding; an unanswered
  OSV prints nothing rather than "none"), the SPDX licence, deprecation, provenance, and the source
  repo's OpenSSF Scorecard with its date and the checks scoring 0, plus OSS-Fuzz coverage.
  `--at <version>` asks all of it at the version you would pin rather than the latest. [PITFALL: a
  Scorecard is rerun irregularly — httpx's was 108 days old on 2026-12-10, and its `Maintained: 0`
  described the repo then, not now. Read the date and the zero checks, never the bare score.]
  `github <owner/repo>` adds the Scorecard and what the repo publishes, by each package's own source
  link (the Go proxy's mirror of every repo is left out).
- **The library keeps the answer.** `library.py health` asks the same questions about every repo
  entry's package and writes a dated snapshot into its `SOURCE.md` (dependents, last month's
  downloads, vulnerabilities, Scorecard, SPDX licence), so `index --grep vulnerable` finds them
  offline and `INDEX.md` shows each entry's package and verdict. The package is the entry's
  `package:` field, which `add pypi:<name>` records, else the one deps.dev links to the repo, named
  like it (`package-from: deps.dev` says so). A pinned entry (`version:`) is judged at its own
  version: the code held there is the old code. Entries checked within `--stale-days` (30) are left
  alone unless named or `--force`d; `--limit` and `--dry-run` bound a first run over a large
  library.
- **Upstream**, with `--upstream <owner/repo>` on `pypi` and `npm` — for a wrapper, name the project
  it repackages, which is not the wrapper's own repo. It reports upstream's latest stable GitHub
  release, the wrapper version spelled to match it and the lag in days, and that release's Linux
  x86_64 assets with any checksum or signature file beside them. `NO MATCHING WRAPPER
  RELEASE`
  means the spelling differs or the wrapper is behind: compare the two versions printed.
  `GitHub digest` is GitHub's hash of the upload, not a publisher's checksum.

What each source adds:

- **`pypi <name>`** — the wheels and sdist, their tags, sizes and upload dates. Read the
  `linux
  x86_64` line before adopting a wrapper around a binary: a wheel present means the binary
  is inside it; `SDIST ONLY` or `NO WHEEL for this machine` means pip builds it, or a build hook
  downloads it, on every install. `--clone <path>` adds what no API answers — `py.typed`, the
  test-to-source ratio, the CI inventory, the licence files actually present.
- **`npm <name>`** — judged on `dist-tags.latest`, never the newest publish. `install scripts`
  (`RUNS AT INSTALL` means code executes on your machine at install time), `provenance`, and the
  **platform package** that actually carries a binary — resolved by default, because a wrapper like
  `@biomejs/biome` is 779 kB and its Linux package 64.7 MB. `install size` is the two together.
- **`crates <name>`** — crates.io's own stable version, the crate's size and `bin_names`, and the
  MSRV (`undeclared` when null). A crate is source that `cargo install` compiles; when it has
  binaries, a `prebuilt binary` section lists the latest GitHub release's Linux assets.
- **`apt <name>`** — a different question, and the report says so: an apt package is maintained by
  the **distro**. It reports this machine's candidate and who maintains it (`main` is
  Canonical-supported; `universe` gets Canonical security fixes only with Ubuntu Pro; a third-party
  repo is its publisher's), sizes, the **lag** behind upstream's stable GitHub releases (upstream
  read from the package's `Homepage`, or `--upstream`), and a **cross-release** view of which Ubuntu
  and Debian releases carry which version — for choosing between apt and a release binary, and for
  what the next LTS brings.
- **`github <owner/repo>`** — for a tool with no registry at all, a Go or Rust binary shipped only
  as release assets: the maintenance axis, the stable-release cadence from the releases list, and
  the latest stable release's Linux x86_64 assets.

**Four of the report's lines are traps wearing the shape of an answer, so read them as written:**
`open issues+PRs` is GitHub's field and counts both; a `PRE-RELEASE ONLY` or `pre-releases` line
means a dev version is moving while the stable one may not be; a `shallow clone` line means any
history question needs `git fetch --deepen` first; an npm `tarball` size is the wrapper alone, and
`install size` is the number that counts. Confirmed 2026-09-02 on `httpx`: read naively, PyPI says 4
releases in the last year with the newest yesterday. On the stable line it is **zero in the last
year, the last one 634 days ago** — the opposite answer to "is this maintained for me".

Everything the numbers hide — the bot that dominates a bus factor, the dual-licensed project the API
reports as GPL, why a version cap is not a cost until its historical lag says so, how to prove
offline-testability, and each registry's own traps — is in
[`references/dependency-health.md`](dependency-health.md). Read it before writing a recommendation,
not before running the script.
