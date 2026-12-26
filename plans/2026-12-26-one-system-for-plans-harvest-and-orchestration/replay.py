# ruff: noqa: B007, C901, E501 - a measuring script, kept as it ran
"""Replay our sessions under other compaction limits, and show what a takeover read. Reads only.

usage: replay.py <days>
Model: every reply adds what it really added; at the limit the session falls to the median size seen
right after a real compaction. A compaction costs one read of the whole and a write of what stays.
"""

import json
import statistics as st
import sys
import time

import how_full as h

LIMITS = [300, 367, 467, 567, 767, 967]


def series(path):
    """Growth per reply, output cost, and what each real compaction left."""
    grown, outs, after, model, last, cut = [], [], [], "", 0, False
    for kind, _, size, cost, name, wrote in h.replies(path):
        if kind == "compact":
            cut = True
            continue
        model = model or name
        if cut:
            after.append(size)
            cut = False
            grown.append(0)
        else:
            grown.append(max(0, size - last))
        last = size
        outs.append(cost)
    return grown, after, model


def cost(grown, limit, left, price):
    size, total, cuts = 0, 0.0, 0
    for step in grown:
        if size + step > limit and size > left:
            total += (size * price[2] + left * price[1] + 6000 * price[3]) / 1e6
            size, cuts = left, cuts + 1
        total += (size * price[2] + step * price[1]) / 1e6
        size += step
    return total, cuts


def main():
    since = time.time() - float(sys.argv[1]) * 86400
    names = {r.stem: json.loads(r.read_text(encoding="utf-8")).get("name") for r in h.RECORDS.glob("*.json")}
    sets = {"opus": [], "sonnet": []}
    left = {"opus": [], "sonnet": []}
    paths = {}
    for path in h.PROJECTS.glob("*/*.jsonl"):
        if path.stem not in names or path.stat().st_mtime < since:
            continue
        paths[names[path.stem]] = path
        grown, after, model = series(path)
        kind = next((k for k in sets if k in model), None)
        if kind and len(grown) > 10:
            sets[kind].append(grown)
            left[kind] += after
    for kind, sessions in sets.items():
        stays = int(st.median(left[kind]))
        print(
            f"\n{kind}: {len(sessions)} sessions, {len(left[kind])} real compactions, each left {stays // 1000}k (median)"
        )
        base = None
        for limit in LIMITS:
            got = [cost(g, limit * 1000, stays, h.PRICE[kind]) for g in sessions]
            total = sum(c for c, _ in got)
            base = base or total
            print(
                f"  {limit}k: cost {total:.0f}, compactions {sum(n for _, n in got)}, sessions never compacted {sum(n == 0 for _, n in got)}"
            )
    print("\nWhat a driver took in during its first 25 replies (thousand characters)")
    for name in ("main-3", "main-4", "main-5", "main-6"):
        path = paths.get(name)
        if not path:
            print(name, "no transcript")
            continue
        uses, got, count, seen = {}, [], 0, set()
        for line in path.open(encoding="utf-8", errors="replace"):
            try:
                row = json.loads(line)
            except ValueError:
                continue
            message = row.get("message") or {}
            if message.get("usage") and message.get("id") not in seen:
                seen.add(message.get("id"))
                count += 1
            if count > 25:
                break
            content = message.get("content")
            if isinstance(content, str):
                got.append((len(content), "message"))
            for block in content if isinstance(content, list) else []:
                if block.get("type") == "tool_use":
                    i = block["input"]
                    uses[block["id"]] = (
                        block["name"]
                        + " "
                        + str(
                            i.get("file_path")
                            or i.get("skill")
                            or i.get("description")
                            or i.get("pattern")
                            or i.get("to")
                            or ""
                        )[-70:]
                    )
                    if block["name"] in ("Write", "Edit", "SendMessage"):
                        got.append((len(json.dumps(i)), "wrote: " + uses[block["id"]]))
                elif block.get("type") == "tool_result":
                    got.append((len(json.dumps(block.get("content"))), uses.get(block.get("tool_use_id"), "?")))
                elif block.get("type") == "text" and row.get("type") == "user":
                    got.append((len(block["text"]), "text, or a skill: " + block["text"][:50].replace("\n", " ")))
        print(f"{name}: {sum(n for n, _ in got) // 1000}k in all")
        for size, what in sorted(got, reverse=True)[:9]:
            print(f"   {size / 1000:.0f}k  {what}")


main()
