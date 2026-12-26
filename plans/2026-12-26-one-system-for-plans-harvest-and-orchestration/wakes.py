# ruff: noqa: C901, E501 - a measuring script, kept as it ran
"""Where orchestration spends: wake-ups, cold wakes, compactions and takeovers. Reads only.

usage: wakes.py <days>
"""

import json
import statistics as st
import sys
import time
from collections import defaultdict
from datetime import datetime

import how_full as h


def rows(path):
    with path.open(encoding="utf-8", errors="replace") as lines:
        for line in lines:
            try:
                yield json.loads(line)
            except ValueError:
                continue


def when(row):
    stamp = row.get("timestamp")
    return datetime.fromisoformat(stamp).timestamp() if stamp else None


def main():
    since = time.time() - float(sys.argv[1]) * 86400
    names = {r.stem: json.loads(r.read_text(encoding="utf-8")).get("name") for r in h.RECORDS.glob("*.json")}
    cold, cold_total, cuts, wakes, total = [], 0.0, defaultdict(list), {}, 0.0
    for path in h.PROJECTS.glob("*/*.jsonl"):
        if path.stem not in names or path.stat().st_mtime < since:
            continue
        name, last, seen, cause = names[path.stem], None, set(), "?"
        spent = defaultdict(lambda: [0, 0, 0.0])
        for row in rows(path):
            if row.get("subtype") == "compact_boundary":
                meta = row.get("compactMetadata") or {}
                cuts[name].append(
                    (meta.get("trigger"), (meta.get("preTokens") or 0) // 1000, (meta.get("postTokens") or 0) // 1000)
                )
                continue
            message = row.get("message") or {}
            if row.get("type") == "user" and not row.get("isSidechain"):
                body = message.get("content")
                text = (
                    body
                    if isinstance(body, str)
                    else " ".join(b.get("text", "") for b in body or [] if b.get("type") == "text")
                )
                is_result = isinstance(body, list) and any(b.get("type") == "tool_result" for b in body)
                if not is_result and text:
                    cause = (
                        "a session's message"
                        if "cross-session-message" in text[:900]
                        else "a background command"
                        if "task-notification" in text[:1500]
                        else "the user or its brief"
                    )
                    spent[cause][0] += 1
                continue
            usage = message.get("usage")
            if row.get("isSidechain") or not usage or message.get("id") in seen:
                continue
            seen.add(message.get("id"))
            price = next((p for k, p in h.PRICE.items() if k in message.get("model", "")), None)
            if not price:
                continue
            read, wrote = usage.get("cache_read_input_tokens", 0), usage.get("cache_creation_input_tokens", 0)
            cost = (
                usage.get("input_tokens", 0) * price[0]
                + wrote * price[1]
                + read * price[2]
                + usage.get("output_tokens", 0) * price[3]
            ) / 1e6
            total += cost
            spent[cause][1] += 1
            spent[cause][2] += cost
            now = when(row)
            if last and now and now - last > 3300 and wrote > 50000:
                cold.append((name, round((now - last) / 3600, 1), wrote // 1000, round(wrote * price[1] / 1e6, 2)))
                cold_total += wrote * price[1] / 1e6
            last = now or last
        wakes[name] = spent
    print(f"all: ${total:.0f} at list prices. Cold wakes: {len(cold)}, ${cold_total:.0f}")
    for item in sorted(cold, key=lambda c: -c[3])[:10]:
        print("  cold:", *item)
    both = [c for cs in cuts.values() for c in cs if c[1] and c[2]]
    for low, high in ((0, 400), (400, 700)):
        some = [c for c in both if low <= c[1] < high]
        if some:
            print(
                f"compactions from {low}k to {high}k: {len(some)}, before {st.median(c[1] for c in some):.0f}k, after {st.median(c[2] for c in some):.0f}k; by hand {sum(c[0] == 'manual' for c in some)}"
            )
    print("\nwhat woke whom: times, replies that followed, $")
    every = defaultdict(lambda: [0, 0, 0.0])
    for name, spent in wakes.items():
        for cause, got in spent.items():
            for i in range(3):
                every[cause][i] += got[i]
        if name.startswith("main"):
            print(" ", name, {c: (g[0], g[1], round(g[2], 1)) for c, g in spent.items()})
    print("  everybody", {c: (g[0], g[1], round(g[2])) for c, g in every.items()})


main()
