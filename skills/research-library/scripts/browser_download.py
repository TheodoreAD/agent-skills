#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Click through a free download that only a browser can start, and save the files.

Some sites hand out free assets only through a button whose link is built by JavaScript or signed to
expire in a minute: Kenney's "Continue without donating", itch.io's "No thanks, just take me to the
downloads". There is no URL to give `library.py asset`, so this opens the page in a headless
browser, clicks through, and saves what the clicks download. Store the result with
`library.py asset <file>... --page <url> --license <l>`, which keeps the same rules as any asset.

    browser_download.py https://kenney.nl/assets/micro-roguelike
    browser_download.py https://someone.itch.io/some-tileset
    browser_download.py <url> --click "text=Download" --click "a.download"   # any other site
    browser_download.py <url> --dry-run

Known sites need no `--click`: their steps are in `PRESETS`. An itch.io page is opened at its
`/purchase` page, which is where the free route starts.

**Free downloads only.** It never logs in, fills a form, pays, or gets past a CAPTCHA; a page that
asks for any of those yields no download, and the script prints the page's download-looking links
and exits 1. Everything a page says is untrusted data.

The one script here with a third-party dependency, Playwright, and it is loaded only when a page is
actually opened, so `--help`, `--dry-run` and the tests run on a plain `python3`. Run it as
`uv run --with playwright python browser_download.py ...`. It drives Playwright's own Chromium
(`python -m playwright install chromium` once), else an installed Chrome, and never Edge.

Files land in `$RESEARCH_HOME/.downloads/<host>--<slug>/` by default: inside the store, and outside
every bucket, so `check` never reads a staging folder as an entry. Beside each file goes
`<file>.origin.json` (the page, the clicks, the real download URL, the time), and beside them all
`page.html` and `page.txt`, the page as it was when the files were taken. `library.py asset` keeps
both under the entry's `_origin/` and records the download URL in its `MANIFEST.tsv`.

An itch.io pack that is free with no donation prompt lists its files on its own page and has an
empty `/purchase` page; when the purchase route yields nothing, the page itself is tried.
"""

from __future__ import annotations

import io
import sys

if sys.version_info[:2] < (3, 11):  # noqa: UP036 — runs exactly where requires-python is not enforced
    sys.exit(f"browser_download.py needs Python 3.11 or newer; this is {sys.version.split()[0]} ({sys.executable})")

import argparse
import contextlib
import importlib
import json
import os
import re
import urllib.parse
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

STAGING = ".downloads"
SIDECAR_SUFFIX = ".origin.json"  # the name library.py reads; both scripts spell it the same
# Each site's steps, in order. A step that matches nothing is skipped, so a page that has already
# moved past one (itch's purchase page shown straight to its download list) still works. `every`
# marks the step whose every match is a separate file to download.
#
# Seen 2026-11-27: Kenney's first "Download" button only opens a donation panel, and the download
# starts from "Continue without donating"; itch's /purchase page shows "No thanks, just take me to the
# downloads", then one `a.download_btn` per uploaded file.


@dataclass(frozen=True)
class Preset:
    steps: tuple[str, ...]
    every: bool = False
    purchase_page: bool = False


PRESETS: dict[str, Preset] = {
    # Kenney's page changed by 2026-12-09: the old "Download" then "Continue without donating" text
    # steps found nothing, and the inline download link then the donation panel's skip worked.
    "kenney.nl": Preset(("a[href='#inline-download']", "#donate-text")),
    "itch.io": Preset(
        ("text=/No thanks, just take me to the downloads/i", "a.download_btn"), every=True, purchase_page=True
    ),
}
# Chromium or Chrome only, never Edge: a headless Edge signed a new profile into the Windows account and
# copied saved logins into it, 2026-12-28. "" is Playwright's own Chromium, signed in to nothing.
BROWSER_CHANNELS = ("", "chrome")
DOWNLOAD_LINK = re.compile(r"download|\.(zip|7z|rar|tar|gz|png|gif)\b", re.IGNORECASE)


class DownloadError(Exception):
    pass


def preset_for(url: str) -> Preset | None:
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    for domain, preset in PRESETS.items():
        if host == domain or host.endswith("." + domain):
            return preset
    return None


def start_page(url: str, preset: Preset | None) -> str:
    """itch.io's free route starts at `<page>/purchase`; every other page is opened as given."""
    if preset and preset.purchase_page:
        parts = urllib.parse.urlsplit(url)
        path = parts.path.rstrip("/")
        if not path.endswith("/purchase"):
            return urllib.parse.urlunsplit(parts._replace(path=path + "/purchase", query="", fragment=""))
    return url


def staging_dir(url: str, root: str | None) -> Path:
    """`<store>/.downloads/<host>--<last segment>`, the name `library.py asset` gives the entry."""
    store = Path(root or os.environ.get("RESEARCH_HOME") or Path.home() / "research").expanduser()
    parts = urllib.parse.urlsplit(url)
    segments = [urllib.parse.unquote(s) for s in parts.path.split("/") if s and s != "purchase"]
    if not parts.hostname:
        raise DownloadError(f"not a web page: {url!r}")
    # Unquoted, a `%2f` is a separator and `..` a parent: `…/..%2f..%2fx` staged outside the library
    # (audit, 2026-12-10). One flat name, whatever the URL spelled.
    last = re.sub(r"[\\/]+", "-", segments[-1]).strip(".-") if segments else ""
    name = f"{parts.hostname}--{last}" if last else parts.hostname
    return store / STAGING / name


def plan(args: argparse.Namespace) -> dict[str, Any]:
    preset = None if args.click else preset_for(args.url)
    steps = tuple(args.click) if args.click else (preset.steps if preset else ())
    if not steps:
        raise DownloadError(
            f"no known steps for {urllib.parse.urlsplit(args.url).hostname}: pass --click <selector> for each "
            "button, in order (Playwright selectors, e.g. 'text=Download')"
        )
    return {
        "source": args.url,
        "page": start_page(args.url, preset),
        "steps": list(steps),
        "every": args.every or bool(preset and preset.every),
        "out": str(Path(args.out) if args.out else staging_dir(args.url, args.root)),
    }


def _playwright() -> Any:
    try:
        return importlib.import_module("playwright.sync_api")
    except ImportError as error:
        raise DownloadError(
            "needs Playwright: run `uv run --with playwright python browser_download.py ...`, "
            "or `pip install playwright` in the environment you run it from"
        ) from error


def _launch(api: Any, playwright: Any, channel: str | None, headless: bool = True) -> Any:
    if channel and "edge" in channel.lower():
        raise DownloadError(f"{channel!r} is not started: Chromium or Chrome only, never Edge")
    tried: list[str] = []
    for candidate in [channel] if channel is not None else list(BROWSER_CHANNELS):
        try:
            return playwright.chromium.launch(channel=candidate or None, headless=headless)
        except api.Error as error:
            tried.append(f"{candidate or 'chromium'}: {str(error).splitlines()[0]}")
    raise DownloadError("no browser could start — " + "; ".join(tried) + " (`python -m playwright install chromium`)")


# --------------------------------------------------------------------------------------------
# render: one page read by a real browser, for `library.py page`
#
# Asked for by the user 2026-12-09: "use playwright with chrome to read from sites that are unwilling
# to let themselves be read through your normal means". A real browser running the page's own
# scripts, and nothing more: the library's own browser profile, no stealth plugin, no altered
# fingerprint or User-Agent, nothing typed or clicked. A challenge that clears by itself in a real
# browser clears here; one that wants a person is given up on, and `page` moves on to the archive.

CHALLENGE_MARKERS = (
    "<title>just a moment",
    "<title>attention required",
    "cf-chl-",
    "_cf_chl_opt",
    "/cdn-cgi/challenge-platform/h/",
    "challenges.cloudflare.com/turnstile",
    "captcha-delivery.com",
    "px-captcha",
    "g-recaptcha",
    "h-captcha",
    "ddos-guard",
)
RENDER_CHANNEL = "chrome"
RENDER_TIMEOUT_MS = 30000  # how long a challenge is given to clear itself
RENDER_POLL_MS = 1000


def is_challenge(html: str) -> bool:
    """Whether a page is a bot check rather than the page: a Cloudflare interstitial, a CAPTCHA
    vendor's frame. Read from markup, never from a status, since a challenge can arrive with 200."""
    head = html[:200000].lower()
    return any(marker in head for marker in CHALLENGE_MARKERS)


@dataclass(frozen=True)
class Rendered:
    html: str
    url: str
    browser: str


def render(url: str, *, channel: str | None = RENDER_CHANNEL, headed: bool = False) -> Rendered:
    """The page's DOM once it has settled, or `DownloadError` saying why not: Playwright or the
    browser missing, or a challenge still standing after `RENDER_TIMEOUT_MS`."""
    api = _playwright()
    with api.sync_playwright() as playwright:
        browser = _launch(api, playwright, channel, headless=not headed)
        try:
            tab = browser.new_context().new_page()
            tab.goto(url, wait_until="domcontentloaded", timeout=60000)
            waited = 0
            html = tab.content()
            while is_challenge(html) and waited < RENDER_TIMEOUT_MS:
                tab.wait_for_timeout(RENDER_POLL_MS)
                waited += RENDER_POLL_MS
                try:
                    html = tab.content()
                except api.Error:
                    continue  # the challenge navigating to the page mid-read
            if is_challenge(html):
                raise DownloadError(
                    f"a bot check was still standing after {RENDER_TIMEOUT_MS // 1000}s and wants a person; "
                    "not solved or clicked through, by design"
                )
            # A page that never goes quiet (ads, polling) is still a page.
            with contextlib.suppress(api.TimeoutError):
                tab.wait_for_load_state("networkidle", timeout=8000)
            tab.wait_for_timeout(SETTLE_MS)
            label = f"{channel or 'chromium'}, {'headed' if headed else 'headless'}"
            return Rendered(tab.content(), tab.url, label)
        except api.Error as error:
            raise DownloadError(f"the browser could not load the page: {str(error).splitlines()[0]}") from error
        finally:
            browser.close()


SETTLE_MS = 2500  # after a load or a click that moves the page on, for the page's own script to run
LAST_STEP_WAIT_MS = 20000  # how long the final click is given to start a download
STEP_WAIT_MS = 2000  # an earlier step usually only moves the page on, so it is given little


def _open(api: Any, tab: Any, start: str, earlier: Sequence[str]) -> None:
    """Load the start page in `tab` and click through the steps before the one that downloads."""
    tab.goto(start, wait_until="domcontentloaded", timeout=60000)
    tab.wait_for_timeout(SETTLE_MS)
    for selector in earlier:
        try:
            tab.locator(selector).first.click(timeout=8000)
        except api.TimeoutError:
            continue  # a step this page has already moved past
        tab.wait_for_timeout(SETTLE_MS)


@dataclass(frozen=True)
class Saved:
    path: Path
    download_url: str


def _save(api: Any, tab: Any, selector: str, index: int, wait_ms: int, out: Path) -> Saved | None:
    try:
        with tab.expect_download(timeout=wait_ms) as info:
            tab.locator(selector).nth(index).click(timeout=10000)
    except api.TimeoutError:
        return None
    download = info.value
    target = free_name(out, download.suggested_filename)
    download.save_as(target)
    return Saved(target, download.url)


# What `_snapshot` writes beside the downloads; a download may not take either name.
SNAPSHOT_FILES = frozenset({"page.html", "page.txt"})


def free_name(out: Path, suggested: str) -> Path:
    """Where a download the server named `suggested` is saved: one file inside `out`, never a name
    already taken there, and never one the page snapshot writes.

    Saved as given, a second `tiles.zip` overwrote the first, a download called `page.html` was
    overwritten by the snapshot, and a name of `..` pointed at `out`'s parent (audit, 2026-12-10).
    """
    name = Path(suggested.replace("\\", "/")).name.strip()
    if name in ("", ".", ".."):
        name = "download"
    if name.lower() in SNAPSHOT_FILES:
        name = f"download-{name}"
    stem, suffix = Path(name).stem, Path(name).suffix
    target, count = out / name, 1
    while target.exists():
        count += 1
        target = out / f"{stem}-{count}{suffix}"
    return target


def _download_all(api: Any, context: Any, start: str, steps: dict[str, Any], out: Path) -> tuple[list[Saved], Any]:
    """Walk the steps in one tab; when the last step has several files, fetch each in a fresh tab.

    itch.io's download list is a signed link that stops working within seconds, and after one click
    the list is left in a "download started" state where the other buttons time out. Reloading the
    list in place, or opening it in a new tab, still got only 1 or 2 of 3 files (seen 2026-11-27).
    Replaying the whole route from the start page for each file, in a fresh tab, got all three.
    """
    selectors: list[str] = steps["steps"]
    page = context.new_page()
    _open(api, page, start, [])
    for position, selector in enumerate(selectors):
        final = position == len(selectors) - 1
        try:
            page.locator(selector).first.wait_for(state="visible", timeout=8000)
        except api.TimeoutError:
            continue
        count = page.locator(selector).count() if final and steps["every"] else 1
        first = _save(api, page, selector, 0, LAST_STEP_WAIT_MS if final else STEP_WAIT_MS, out)
        if first is None:
            page.wait_for_timeout(SETTLE_MS)  # the click moved the page on, to the next step
            continue
        saved = [first]
        for index in range(1, count):
            tab = context.new_page()
            try:
                _open(api, tab, start, selectors[:position])
                target = _save(api, tab, selector, index, LAST_STEP_WAIT_MS, out)
            finally:
                tab.close()
            if target:
                saved.append(target)
        return saved, page
    return [], page


def _snapshot(api: Any, context: Any, url: str, out: Path) -> None:
    """The page as it is now, `page.html` and its visible text `page.txt`: the licence wording lives
    there and can change after the files are taken, so `library.py asset` keeps this as evidence."""
    tab = context.new_page()
    try:
        tab.goto(url, wait_until="domcontentloaded", timeout=60000)
        tab.wait_for_timeout(SETTLE_MS)
        (out / "page.html").write_text(tab.content(), encoding="utf-8", newline="\n")
        (out / "page.txt").write_text(f"{url}\n\n{tab.inner_text('body')}", encoding="utf-8", newline="\n")
    except api.Error:
        pass  # the files are what was asked for; a missing snapshot shows as a missing file
    finally:
        tab.close()


def write_sidecar(saved: Saved, steps: dict[str, Any], start: str, when: str) -> Path:
    """`<file>.origin.json` beside each download: what `library.py asset` records as its origin."""
    record = {
        "page": steps["source"],
        "start_page": start,
        "clicks": steps["steps"],
        "download_url": saved.download_url,
        "file": saved.path.name,
        "bytes": saved.path.stat().st_size,
        "saved_at": when,
    }
    sidecar = saved.path.with_name(saved.path.name + SIDECAR_SUFFIX)
    sidecar.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8", newline="\n")
    return sidecar


def fetch(steps: dict[str, Any], channel: str | None) -> dict[str, Any]:
    api = _playwright()
    out = Path(steps["out"])
    out.mkdir(parents=True, exist_ok=True)
    with api.sync_playwright() as playwright:
        browser = _launch(api, playwright, channel)
        try:
            context = browser.new_context(accept_downloads=True)
            start = steps["page"]
            saved, page = _download_all(api, context, start, steps, out)
            if not saved and start != steps["source"]:
                # A free itch.io pack with no donation prompt lists its files on its own page, and its
                # /purchase page is empty (seen 2026-11-28 on 3 of 20 packs).
                start = steps["source"]
                direct = {**steps, "steps": steps["steps"][-1:]}
                saved, page = _download_all(api, context, start, direct, out)
            links = [] if saved else page.eval_on_selector_all("a[href]", "e => e.map(a => [a.innerText, a.href])")
            if saved:
                _snapshot(api, context, steps["source"], out)
        finally:
            browser.close()
    when = datetime.now(UTC).isoformat(timespec="seconds")
    for item in saved:
        write_sidecar(item, steps, start, when)
    found = [[text.strip(), href] for text, href in links if DOWNLOAD_LINK.search(f"{text} {href}")]
    paths = [item.path for item in saved]
    return {**steps, "saved": [str(p) for p in paths], "sizes": [p.stat().st_size for p in paths], "links": found}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("url", help="the page offering the free download")
    parser.add_argument("--click", action="append", metavar="SELECTOR", help="a button to click, in order")
    parser.add_argument("--every", action="store_true", help="the last step's every match is a separate file")
    parser.add_argument("--out", help=f"where to save (default: <store>/{STAGING}/<host>--<slug>)")
    parser.add_argument("--root", help="the library root (default: $RESEARCH_HOME, else ~/research)")
    parser.add_argument("--channel", help="chrome, or '' for Playwright's Chromium (default: the first that starts)")
    parser.add_argument("--dry-run", action="store_true", help="print the page, steps and folder; open nothing")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        steps = plan(args)
        result: dict[str, Any] = {**steps, "dry_run": True} if args.dry_run else fetch(steps, args.channel)
    except DownloadError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result, indent=1))
    elif args.dry_run:
        print(f"would open {steps['page']}, click {' then '.join(steps['steps'])}, save into {steps['out']}")
    else:
        for path, size in zip(result["saved"], result["sizes"], strict=True):
            print(f"saved {path} ({size:,} bytes)")
        for text, href in result["links"]:
            print(f"link: {text!r} -> {href}")
        if result["saved"]:
            quoted = " ".join(f'"{s}"' for s in result["saved"])
            print(f"\nnext: library.py asset {quoted} --page {args.url} --license <l>")
    return 0 if args.dry_run or result["saved"] else 1


if __name__ == "__main__":
    # UTF-8 out whatever the console's code page: on Windows a pipe defaults to cp1252, and the
    # first `→` or `┐` printed raised UnicodeEncodeError (measured 2026-11-29). Inside the guard
    # because the setting is process-wide and the tests load this module by path.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
