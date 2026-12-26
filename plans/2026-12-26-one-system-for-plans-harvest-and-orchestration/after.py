"""Size and cost of the 20 replies after a compaction, against those after a driver's handover. Reads only."""

import json
import statistics as st
import sys
import time

import how_full as h

since = time.time() - float(sys.argv[1]) * 86400
names = {r.stem: json.loads(r.read_text(encoding="utf-8")).get("name") for r in h.RECORDS.glob("*.json")}
groups = {}
for path in h.PROJECTS.glob("*/*.jsonl"):
    if path.stem not in names or path.stat().st_mtime < since:
        continue
    name, got = names[path.stem], list(h.replies(path))
    starts = [(i + 1, "compaction") for i, g in enumerate(got) if g[0] == "compact"]
    if name in ("main-2", "main-3", "main-4", "main-5", "main-6"):
        starts.append((0, "handover"))
    for at, kind in starts:
        run = [g for g in got[at : at + 21] if g[0] == "reply"]
        if len(run) < 21:
            continue
        before = got[at - 2][2] if kind == "compaction" and at > 1 else 0
        size = "" if kind == "handover" else (" near 367k" if before < 420000 else " near 567k")
        model = "opus" if "opus" in run[0][4] else "sonnet"
        key = kind + size + ", " + model
        groups.setdefault(key, []).append(
            (run[0][2] / 1000, run[10][2] / 1000, run[20][2] / 1000, sum(r[3] for r in run))
        )
print("start | after 10 | after 20 (thousand tokens) | $ of those 21 replies, medians")
for key, rows in sorted(groups.items()):
    print(
        f"{key} (n={len(rows)}):",
        *(f"{st.median(r[i] for r in rows):.0f}" for i in range(3)),
        f"${st.median(r[3] for r in rows):.2f}",
    )
