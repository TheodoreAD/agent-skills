# ruff: noqa: C901 - a measuring script, kept as it ran
"""The map of our tools: how often each was used, and what it costs. Reads the extract, git and the files.

usage: toolmap.py <tools.toml> [days=30] [--md]
Run extract.py first (seconds). The list names each tool and how to see that it was used; everything that can be
counted is counted here and never written into the list. A session counts once, with its subagents.
"""

import json
import re
import subprocess
import sys
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from statistics import median

from extract import CACHE

HOME = Path.home()


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8", timeout=50, check=False
    ).stdout


def load(since: str):
    """(session, is a subagent, repo folder it worked in, first context, calls) of every transcript, each call once."""
    seen = set()
    for file in sorted(CACHE.glob("*.json")):
        head, calls = (json.loads(part) for part in file.read_text(encoding="utf-8").splitlines())
        kept = []
        for at, cid, tool, arg in calls:
            if at >= since and cid not in seen:
                seen.add(cid)
                kept.append((at, tool, arg))
        yield head["session"], head["agent"], (head["cwd"] or "").replace("\\", "/"), head["first"], head["start"], kept


def used(tool: dict):
    skill = tool.get("skill")
    runs = [re.compile(p, re.MULTILINE) for p in tool.get("runs", [])]
    calls = set(tool.get("calls", []))
    body = f"skills/{skill}/SKILL.md" if skill else None

    def hit(name: str, arg: str) -> str | None:
        if skill and name in ("Skill", "typed") and arg.rsplit(":", maxsplit=1)[-1] == skill:
            return "load"
        if body and name == "Read" and arg.replace("\\", "/").endswith(body):
            return "load"
        if name in calls:
            return "run"
        if name in ("PowerShell", "Bash") and any(r.search(arg) for r in runs):
            return "run"
        return None

    return hit


def facts(tool: dict, roots: dict, since: str) -> dict:
    out = {"listing": 0, "body": 0, "commits": 0, "tests": 0}
    repo = Path(roots[tool["repo"]]).expanduser() if tool.get("repo") else None
    if repo and tool.get("skill"):
        text = (repo / "skills" / tool["skill"] / "SKILL.md").read_text(encoding="utf-8")
        found = re.search(r"^description:\s*(.*?)(?=^\w[\w-]*:|^---)", text, re.MULTILINE | re.DOTALL)
        out["listing"], out["body"] = len(found[1].strip()) if found else 0, len(text)
    if repo and tool.get("files"):
        out["commits"] = len(
            set(git(repo, "log", "--all", f"--since={since}", "--format=%s%ad", "--", *tool["files"]).splitlines())
        )
    if repo:
        out["tests"] = sum(len(list(repo.glob(g))) for g in tool.get("tests", []))
    return out


def main() -> None:
    begun = time.time()
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    listed = tomllib.loads(Path(args[0]).read_text(encoding="utf-8"))
    days = float(args[1]) if len(args) > 1 else 30
    since = (datetime.now(UTC) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S")
    tools, roots = listed["tool"], listed["roots"]
    with ThreadPoolExecutor(8) as pool:
        found = list(pool.map(lambda t: facts(t, roots, since), tools))
    hits = [used(t) for t in tools]
    stats = [{"loads": 0, "runs": 0, "in": set(), "out": set(), "sub": 0, "last": ""} for _ in tools]
    firsts, mains = {False: [], True: []}, set()
    for session, agent, cwd, first, start, calls in load(since):
        if calls:
            mains.add(session)
        if first and (start or "") >= since:
            firsts[agent].append(first)
        for at, name, arg in calls:
            for tool, hit, stat in zip(tools, hits, stats, strict=True):
                kind = hit(name, arg)
                if not kind:
                    continue
                stat["loads" if kind == "load" else "runs"] += 1
                home = f"/{Path(roots[tool['repo']]).name}" if tool.get("repo") else "\0"
                stat["in" if home in cwd else "out"].add(session)
                stat["sub"] += agent
                stat["last"] = max(stat["last"], at[:10])
    rows = []
    for tool, stat, fact in zip(tools, stats, found, strict=True):
        blind = not (tool.get("skill") or tool.get("runs") or tool.get("calls"))
        everyone = stat["in"] | stat["out"]
        rows.append(
            {
                "Tool": tool["name"],
                "What for": tool["for"],
                "Called by": tool.get("by", ""),
                "Sessions": "not seen in transcripts" if blind else len(everyone),
                "elsewhere": "" if blind else len(stat["out"] - stat["in"]),
                "Loads": stat["loads"] if tool.get("skill") else "",
                "Runs": "" if blind else stat["runs"],
                "Last": stat["last"],
                "Commits": fact["commits"],
                "Listed": fact["listing"] or "",
                "Opened": fact["body"] or "",
                "Needs": ", ".join(tool.get("needs", [])),
                "Claude Code": tool["tied"],
                "Seen by": tool["seen"],
                "Tests": fact["tests"] or "none",
                "Group": tool["group"],
            }
        )
    rows.sort(key=lambda r: (r["Group"], -(r["Sessions"] if isinstance(r["Sessions"], int) else -1)))
    print(f"{len(rows)} tools, {len(mains)} sessions with a call since {since[:10]}")
    print(f"first context, median: sessions {median(firsts[False]):,.0f}, subagents {median(firsts[True]):,.0f} tokens")
    for name, path in listed.get("always", {}).items():
        print(f"read by every session: {name} {len(Path(path).expanduser().read_text(encoding='utf-8')):,} characters")
    columns = [c for c in rows[0] if c != "Group"]
    group = None
    for row in rows:
        if row["Group"] != group:
            group = row["Group"]
            print(f"\n### {group}\n\n| " + " | ".join(f"**{c}**" for c in columns) + " |")
            print("|" + " --- |" * len(columns))
        print("| " + " | ".join(f"**{row[c]}**" if c == "Tool" else str(row[c]) for c in columns) + " |")
    print(f"\n({time.time() - begun:.0f} s)")


if __name__ == "__main__":
    main()
