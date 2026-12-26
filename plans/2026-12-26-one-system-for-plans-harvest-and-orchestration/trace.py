# ruff: noqa: PTH123, SIM115 - a measuring script, kept as it ran
"""Where one thing was written, by whom and when: a regex followed through the transcripts. Reads only; needs rg.

usage: trace.py <regex> [width]
"""

import json
import re
import subprocess
import sys

import how_full as h

want, wide = re.compile(sys.argv[1], re.IGNORECASE | re.DOTALL), int(sys.argv[2]) if len(sys.argv) > 2 else 130
names = {r.stem: json.loads(r.read_text(encoding="utf-8")).get("name") for r in h.RECORDS.glob("*.json")}
found = subprocess.run(
    ["rg", "-l", "-i", "--no-messages", "-g", "*.jsonl", "-e", sys.argv[1], str(h.PROJECTS)],
    capture_output=True,
    text=True,
    encoding="utf-8",
    timeout=100,
    check=False,
).stdout.splitlines()
rows, seen = [], set()
for path in found:
    if "one-system" in path:
        continue
    sid = re.split(r"[\\/]", path)[-1][:-6]
    calls = {}
    for line in open(path, encoding="utf-8", errors="replace"):
        if '"type":"api-request' in line[:400]:
            continue
        hit = want.search(line)
        if not hit and '"tool_use"' not in line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        note = row.get("attachment") or {}
        blocks = (row.get("message") or {}).get("content") or []
        blocks = [{"type": "text", "text": blocks}] if isinstance(blocks, str) else blocks
        if note.get("type") == "queued_command":
            blocks = [
                {
                    "type": "text",
                    "text": note["prompt"] if isinstance(note["prompt"], str) else json.dumps(note["prompt"]),
                }
            ]
        who = ((row.get("origin") or note.get("origin") or {}).get("kind")) or row.get("type")
        for block in blocks:
            kind = block.get("type")
            if kind == "tool_use":
                i = block["input"]
                target = i.get("to") or i.get("file_path") or i.get("description") or i.get("skill") or ""
                calls[block["id"]] = f"{block['name']} {str(target)[-90:]}"
                text, what = json.dumps(i, ensure_ascii=False), "calls " + calls[block["id"]]
            elif kind == "tool_result":
                text, what = (
                    json.dumps(block.get("content"), ensure_ascii=False),
                    "reads: " + calls.get(block.get("tool_use_id"), "?"),
                )
            elif kind == "text":
                text = block["text"]
                what = (
                    "compaction summary"
                    if row.get("isCompactSummary")
                    else "says"
                    if row.get("type") == "assistant"
                    else f"gets from {who}"
                )
            else:
                continue
            got = want.search(text)
            if got and (key := (sid, what, text[:200])) not in seen:
                seen.add(key)
                rows.append(
                    (
                        row.get("timestamp", "")[5:16],
                        names.get(sid, sid[:8]),
                        what,
                        re.sub(r"\s+", " ", text[max(0, got.start() - 40) : got.end() + wide]),
                    )
                )
for row in sorted(rows):
    print(" | ".join(row))
print(len(rows), "places in", len({r[1] for r in rows}), "sessions")
