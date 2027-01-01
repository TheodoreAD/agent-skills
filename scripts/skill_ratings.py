"""Say which skills of this repository skills.sh rates critical.

The `skills` CLI shows these ratings to whoever installs a skill, asks first about a critical one and
refuses it when nobody can be asked. APM never reads them, so on a machine that installs with APM
nothing else says so.

    python scripts/skill_ratings.py [--source OWNER/REPO]

The skills are the folders of `skills/`, and the repository is `origin`'s. Both are sent to
skills.sh, so run it for a public repository only. The two addresses and the meaning of "critical"
are the CLI's own (`src/security/audit.ts`, 1.12.2). It reports and gates nothing.

Exit codes: 0 none is critical, 1 at least one is, 3 it could not be told.
"""

import argparse
import json
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import cast

ROOT = Path(__file__).resolve().parents[1]
SUMMARY_URL = "https://www.skills.sh/tele/audit"
DETAIL_URL = "https://skills.sh/api/v1/skills/audit"
SCANNERS = {"ath": "Gen", "socket": "Socket", "snyk": "Snyk"}
DETAIL_SLUGS = {"agent-trust-hub": "ath", "socket": "socket", "snyk": "snyk"}

# An address in, its parsed JSON out, or None where it could not be read.
Fetch = Callable[[str], object]


def fetch_json(url: str) -> object:
    request = urllib.request.Request(url, headers={"User-Agent": "skill-ratings"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return cast(object, json.load(response))
    except (OSError, ValueError):
        return None


def _mapping(value: object) -> dict[str, object]:
    return cast("dict[str, object]", value) if isinstance(value, dict) else {}


def _is_critical(audit: dict[str, object]) -> bool:
    return audit.get("risk") == "critical" or str(audit.get("riskLevel", "")).lower() == "critical"


def _is_flagged(audit: dict[str, object]) -> bool:
    alerts = audit.get("alerts")
    return (isinstance(alerts, int) and alerts > 0) or audit.get("risk") in (
        "medium",
        "high",
        "critical",
    )


def repo_from_url(url: str) -> str | None:
    """`owner/repo` of a GitHub address, over HTTPS or SSH."""
    found = re.search(r"github[^/:]*[:/]([^/]+)/([^/]+?)(?:\.git)?/?$", url.strip())
    return f"{found[1]}/{found[2]}" if found else None


def report(source: str, skills: list[str], fetch: Fetch) -> tuple[int, list[str]]:
    """The exit code and the lines to print."""
    query = urllib.parse.urlencode({"source": source, "skills": ",".join(skills)})
    answer = _mapping(fetch(f"{SUMMARY_URL}?{query}"))
    rated = {name: _mapping(answer.get(name)) for name in skills if _mapping(answer.get(name))}
    if not rated:
        return 3, [f"{source}: no rating could be read, so nothing is known about it"]

    critical: list[str] = []
    unread: list[str] = []
    for name, scanners in sorted(rated.items()):
        audits = {key: _mapping(scanners.get(key)) for key in SCANNERS}
        # The detail can rate a skill critical where the summary does not.
        if any(_is_flagged(audit) for audit in audits.values()):
            path = f"{source}/{urllib.parse.quote(name)}"
            details = _mapping(fetch(f"{DETAIL_URL}/{path}")).get("audits")
            if isinstance(details, list):
                for entry in cast("list[object]", details):
                    detail = _mapping(entry)
                    key = DETAIL_SLUGS.get(str(detail.get("slug")))
                    if key:
                        audits[key]["riskLevel"] = detail.get("riskLevel")
            else:
                unread.append(name)
        by = [
            f"{SCANNERS[key]} {str(audit.get('analyzedAt', ''))[:10]}"
            for key, audit in audits.items()
            if _is_critical(audit)
        ]
        if by:
            critical.append(f"  {name}  ({', '.join(by)})  https://skills.sh/{source}/{name}")

    lines = [f"{source}: {len(critical)} of {len(rated)} rated skills are critical", *critical]
    unrated = sorted(set(skills) - set(rated))
    if unrated:
        lines.append(f"not rated: {', '.join(unrated)}")
    if unread:
        lines.append(f"details not read: {', '.join(unread)}")
    return (1 if critical else 3 if unread else 0), lines


def main() -> int:
    parser = argparse.ArgumentParser(description="Say which skills of this repository skills.sh rates critical.")
    _ = parser.add_argument("--source", help="OWNER/REPO on GitHub (default: origin's)")
    source = cast("str | None", parser.parse_args().source)
    if not source:
        origin = subprocess.run(
            ["git", "-C", str(ROOT), "remote", "get-url", "origin"],
            capture_output=True,
            text=True,
            check=False,
        )
        source = repo_from_url(origin.stdout)
    if not source:
        print("no GitHub origin: give --source OWNER/REPO", file=sys.stderr)
        return 3
    skills = sorted(path.parent.name for path in (ROOT / "skills").glob("*/SKILL.md"))
    code, lines = report(source, skills, fetch_json)
    print("\n".join(lines))
    return code


if __name__ == "__main__":
    sys.exit(main())
