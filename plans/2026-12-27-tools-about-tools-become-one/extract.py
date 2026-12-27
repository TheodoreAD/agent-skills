# ruff: noqa: C901 - a measuring script, kept as it ran
"""What agents called, read out of Claude Code's transcripts once, in parallel, and kept small. Reads only.

usage: extract.py [days=30] [workers=8]
One small JSON file per transcript under $XDG_CACHE_HOME/toolmap; a transcript that has not changed is not
read again. Kept per call: time, id, tool, and the argument that says what was used (skill, command, path).
"""

import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha1
from pathlib import Path

PROJECTS = Path.home() / ".claude/projects"
CACHE = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "toolmap"
VERSION = 1
WANT = {
    "Skill": "skill",
    "PowerShell": "command",
    "Bash": "command",
    "Read": "file_path",
    "Edit": "file_path",
    "Write": "file_path",
    "Agent": "model",
    "SendMessage": "to",
}


def one(path: Path) -> tuple[int, int]:
    stat = path.stat()
    mark = [VERSION, stat.st_size, stat.st_mtime]
    out = CACHE / f"{sha1(str(path).encode()).hexdigest()}.json"
    if out.exists():
        with out.open(encoding="utf-8") as old:
            if json.loads(old.readline())["mark"] == mark:
                return 0, 0
    agent = "subagents" in path.parts
    session = path.parts[path.parts.index("subagents") - 1] if agent else path.stem
    head = {"mark": mark, "session": session, "agent": agent, "cwd": None, "first": None, "start": None}
    calls, bad = [], 0
    with path.open("rb") as lines:
        for line in lines:
            needs_head = head["cwd"] is None or head["first"] is None
            if not (b'"tool_use"' in line or b"<command-name>" in line or (needs_head and b'"timestamp"' in line)):
                continue
            if b'"type":"api-request' in line[:400]:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                bad += 1
                continue
            head["cwd"] = head["cwd"] or row.get("cwd")
            at = row.get("timestamp") or ""
            head["start"] = head["start"] or at or None
            message = row.get("message") or {}
            content = message.get("content")
            if row.get("type") == "assistant":
                usage = message.get("usage") or {}
                if head["first"] is None and usage:
                    head["first"] = sum(
                        usage.get(k) or 0
                        for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
                    )
                for block in content if isinstance(content, list) else []:
                    if block.get("type") == "tool_use":
                        given = block.get("input") or {}
                        arg = str(given.get(WANT.get(block["name"], ""), "") or "")[:4000]
                        calls.append([at, block.get("id"), block["name"], arg])
            elif row.get("type") == "user" and isinstance(content, str) and "<command-name>" in content[:300]:
                name = content.split("<command-name>", 1)[1].split("<", 1)[0].strip("/ \n")
                calls.append([at, row.get("uuid"), "typed", name])
    tmp = out.with_suffix(f".{os.getpid()}.tmp")
    with tmp.open("w", encoding="utf-8") as new:
        new.write(json.dumps(head) + "\n")
        new.write(json.dumps(calls, ensure_ascii=False) + "\n")
    tmp.replace(out)
    return stat.st_size, bad


def main() -> None:
    days = float(sys.argv[1]) if len(sys.argv) > 1 else 30
    workers = int(sys.argv[2]) if len(sys.argv) > 2 else 8
    CACHE.mkdir(parents=True, exist_ok=True)
    since, begun = time.time() - days * 86400, time.time()
    paths = [p for p in PROJECTS.rglob("*.jsonl") if p.stat().st_mtime >= since]
    paths.sort(key=lambda p: -p.stat().st_size)
    with ProcessPoolExecutor(workers) as pool:
        done = list(pool.map(one, paths, chunksize=1))
    size, bad = sum(d[0] for d in done), sum(d[1] for d in done)
    print(
        f"{len(paths)} transcripts, {sum(d[0] > 0 for d in done)} read ({size >> 20} MB) in "
        f"{time.time() - begun:.0f} s; {bad} lines unreadable; kept in {CACHE}"
    )


if __name__ == "__main__":
    main()
