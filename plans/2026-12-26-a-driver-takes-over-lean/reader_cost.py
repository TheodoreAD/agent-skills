"""What a subagent holds at its first reply, and costs in all, by model. Reads transcripts only."""

import json
import statistics as st
import sys
import time
from pathlib import Path

PRICE = {"opus": (4, 8, 0.4, 20), "sonnet": (2.4, 4.8, 0.24, 12), "haiku": (0.8, 1.6, 0.08, 4)}


def main() -> None:
    since = time.time() - float(sys.argv[1]) * 86400
    start = time.time()
    got: dict[str, list[tuple[int, int, float]]] = {}
    for path in (Path.home() / ".claude" / "projects").glob("*/*/subagents/**/*.jsonl"):
        if time.time() - start > 90:
            break
        if path.stat().st_mtime < since:
            continue
        seen: dict[str, tuple[int, float]] = {}
        model = ""
        for line in path.open(encoding="utf-8", errors="replace"):
            if '"usage"' not in line:
                continue
            try:
                message = json.loads(line).get("message") or {}
            except ValueError:
                continue
            usage = message.get("usage")
            name = next((k for k in PRICE if k in message.get("model", "")), None)
            if not usage or not name:
                continue
            model = name
            p = PRICE[name]
            new = usage.get("input_tokens", 0)
            wrote = usage.get("cache_creation_input_tokens", 0)
            read = usage.get("cache_read_input_tokens", 0)
            out = usage.get("output_tokens", 0)
            seen[message.get("id")] = (new + wrote + read, (new * p[0] + wrote * p[1] + read * p[2] + out * p[3]) / 1e6)
        if seen:
            rows = list(seen.values())
            got.setdefault(model, []).append((rows[0][0], len(rows), sum(c for _, c in rows)))
    for model, rows in got.items():
        print(
            model,
            "n",
            len(rows),
            "first reply k (median)",
            st.median(r[0] for r in rows) / 1000,
            "replies (median)",
            st.median(r[1] for r in rows),
            "cost $ (median)",
            round(st.median(r[2] for r in rows), 3),
        )


main()
