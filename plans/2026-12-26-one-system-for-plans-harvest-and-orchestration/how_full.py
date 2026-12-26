"""Context size over a session's life, from its transcript. Reads only.

usage: how_full.py <days>
One line a session started by, or driving, our orchestration, then the drivers in detail.
"""

import json
import sys
import time
from pathlib import Path

HOME = Path.home()
RECORDS = HOME / ".local/state/parallel-agents-taudelta/sessions"
PROJECTS = HOME / ".claude/projects"
# list prices in $ per million tokens: input, 1-hour cache write, cache read, output
PRICE = {"opus": (4, 8, 0.4, 20), "sonnet": (2.4, 4.8, 0.24, 12), "haiku": (0.8, 1.6, 0.08, 4)}


def replies(path: Path):
    seen: set[str] = set()
    with path.open(encoding="utf-8", errors="replace") as lines:
        for line in lines:
            if '"usage"' not in line and "compact_boundary" not in line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if row.get("subtype") == "compact_boundary":
                yield "compact", row.get("timestamp", ""), 0, 0.0, "", 0
                continue
            message = row.get("message") or {}
            usage = message.get("usage")
            if row.get("isSidechain") or not usage or message.get("id") in seen:
                continue
            seen.add(message.get("id"))
            read = usage.get("cache_read_input_tokens", 0)
            wrote = usage.get("cache_creation_input_tokens", 0)
            new, out = usage.get("input_tokens", 0), usage.get("output_tokens", 0)
            model = message.get("model", "")
            price = next((p for k, p in PRICE.items() if k in model), None)
            if not price:
                continue
            cost = (new * price[0] + wrote * price[1] + read * price[2] + out * price[3]) / 1e6
            yield "reply", row.get("timestamp", ""), read + wrote + new, cost, model, wrote


def main() -> None:
    since = time.time() - float(sys.argv[1]) * 86400
    names = {}
    for record in RECORDS.glob("*.json"):
        try:
            data = json.loads(record.read_text(encoding="utf-8"))
        except ValueError:
            continue
        names[record.stem] = data.get("name", "?")
    rows = []
    for path in PROJECTS.glob("*/*.jsonl"):
        if path.stem not in names or path.stat().st_mtime < since:
            continue
        got = list(replies(path))
        sizes = [g[2] for g in got if g[0] == "reply"]
        if not sizes:
            continue
        rows.append(
            (
                names[path.stem],
                [g for g in got if g[0] == "reply"][-1][4],
                len(sizes),
                sizes[0] // 1000,
                sizes[min(20, len(sizes) - 1)] // 1000,
                max(sizes) // 1000,
                sizes[-1] // 1000,
                sum(g[0] == "compact" for g in got),
                round(sum(g[3] for g in got), 1),
                sum(sizes) // len(sizes) // 1000,
            )
        )
    print("name | model | replies | start k | after 20 | peak k | last k | compactions | $ list | mean k")
    for row in sorted(rows, key=lambda r: -r[8]):
        print(" | ".join(str(c) for c in row))


if __name__ == "__main__":
    main()

