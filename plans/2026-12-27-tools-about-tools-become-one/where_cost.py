# ruff: noqa: E501 - a measuring script, kept as it ran
"""Where the money of the last days went, by the repo a session worked in, at list prices. where_cost.py [days=30]
A reply counts once over all files. Reads transcripts in parallel; about ten seconds."""

import json
import re
import sys
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

PROJECTS = Path.home() / ".claude/projects"
PRICE = {"opus": (4, 8, 0.4, 20), "sonnet": (2.4, 4.8, 0.24, 12), "haiku": (0.1, 0.2, 0.01, 0.5)}  # $ per million


def one(job):
    path, since = job
    got, cwd = {}, None
    with path.open("rb") as lines:
        for line in lines:
            if b'"usage"' not in line or b'"type":"assistant"' not in line or b'"type":"api-request' in line[:400]:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            message = row.get("message") or {}
            usage, model = message.get("usage"), message.get("model", "")
            price = next((p for k, p in PRICE.items() if k in model), None)
            if not usage or not price or (row.get("timestamp") or "") < since:
                continue
            cwd = cwd or row.get("cwd")
            counts = [
                usage.get(k) or 0
                for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")
            ]
            got[message.get("id")] = sum(n * p for n, p in zip(counts, price, strict=True)) / 1e6
    return cwd or "", "subagents" in path.parts, got


def main():
    begun, days = time.time(), float(sys.argv[1]) if len(sys.argv) > 1 else 30
    since = (datetime.now(UTC) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S")
    paths = sorted(
        (p for p in PROJECTS.rglob("*.jsonl") if p.stat().st_mtime >= time.time() - days * 86400),
        key=lambda p: -p.stat().st_size,
    )
    seen, spent, files = set(), defaultdict(lambda: [0.0, 0.0]), defaultdict(int)
    with ProcessPoolExecutor(8) as pool:
        for cwd, sub, got in pool.map(one, [(p, since) for p in paths], chunksize=1):
            found = re.search(r"projects[\\/]personal[\\/]([^\\/]+)", cwd)
            name = found[1] if found else "elsewhere"
            files[name] += not sub
            for key, dollars in got.items():
                if key not in seen:
                    seen.add(key)
                    spent[name][sub] += dollars
    whole = sum(sum(v) for v in spent.values())
    for name, (main_, sub) in sorted(spent.items(), key=lambda kv: -sum(kv[1])):
        print(
            f"{name:26} ${main_ + sub:8.0f}  {100 * (main_ + sub) / whole:4.1f}%  subagents ${sub:6.0f}  sessions {files[name]}"
        )
    print(f"in all ${whole:.0f}, {time.time() - begun:.0f} s")


if __name__ == "__main__":
    main()
