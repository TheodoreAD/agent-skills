# ruff: noqa: C901, E501 - a measuring script, kept as it ran
"""The parts of transcripts that cost or say something, read once in parallel and kept small. Reads transcripts only.

usage: events.py <days> <folder for the extract>
how_full.py's reader, widened: subagents' files, messages that arrive while a session works (the
`queued_command` attachments, which wakes.py did not see), who is speaking (`origin.kind`), tool calls and
the size of their results. A file that has not changed since the last run is not read again.
"""

import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import how_full as h

SKIP = ('"type":"file-history', '"type":"api-request', '"type":"data-flow', '"type":"queue-operation', '"type":"mode"')
ARGS = ("file_path", "skill", "command", "pattern", "to", "description", "path", "url", "query")


def text_of(content):
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text", "") for b in content or [] if isinstance(b, dict) and b.get("type") == "text")


def events(path: Path):
    seen, calls = set(), set()
    with path.open(encoding="utf-8", errors="replace") as lines:
        for line in lines:
            if any(s in line[:400] for s in SKIP):
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            at, kind = row.get("timestamp", ""), row.get("type")
            if row.get("subtype") == "compact_boundary":
                meta = row.get("compactMetadata") or {}
                yield {
                    "k": "compact",
                    "at": at,
                    "pre": meta.get("preTokens"),
                    "post": meta.get("postTokens"),
                    "why": meta.get("trigger"),
                }
                continue
            note = row.get("attachment") or {}
            if note:
                who = (note.get("origin") or {}).get("kind")
                if note.get("type") == "queued_command":
                    prompt = note.get("prompt")
                    said = text_of(prompt)
                    yield {
                        "k": "in",
                        "at": at,
                        "who": who or "?",
                        "from": (note.get("origin") or {}).get("name"),
                        "n": len(said),
                        "text": said[:3000],
                        "queued": 1,
                    }
                else:
                    yield {"k": "note", "at": at, "what": note.get("type"), "n": len(json.dumps(note))}
                continue
            message = row.get("message") or {}
            content = message.get("content")
            if kind == "user":
                results = (
                    [b for b in content if isinstance(b, dict) and b.get("type") == "tool_result"]
                    if isinstance(content, list)
                    else []
                )
                for block in results:
                    if block.get("tool_use_id") not in calls:
                        continue
                    calls.discard(block.get("tool_use_id"))
                    inner = block.get("content")
                    shown = text_of(inner)
                    pics = (
                        sum(b.get("type") == "image" for b in inner if isinstance(b, dict))
                        if isinstance(inner, list)
                        else 0
                    )
                    yield {
                        "k": "result",
                        "at": at,
                        "id": block.get("tool_use_id"),
                        "n": len(shown),
                        "pics": pics,
                        "err": bool(block.get("is_error")),
                    }
                said = text_of(content)
                if said and not results:
                    origin = row.get("origin") or {}
                    who = (
                        "summary"
                        if row.get("isCompactSummary")
                        else origin.get("kind") or ("meta" if row.get("isMeta") else "?")
                    )
                    yield {
                        "k": "in",
                        "at": at,
                        "who": who,
                        "from": origin.get("name"),
                        "n": len(said),
                        "text": said[:3000],
                    }
                continue
            usage = message.get("usage")
            if kind != "assistant" or not usage:
                continue
            if message.get("id") not in seen:
                seen.add(message.get("id"))
                price = next((p for k, p in h.PRICE.items() if k in message.get("model", "")), None)
                if price:
                    read, wrote = usage.get("cache_read_input_tokens", 0), usage.get("cache_creation_input_tokens", 0)
                    new, out = usage.get("input_tokens", 0), usage.get("output_tokens", 0)
                    yield {
                        "k": "reply",
                        "at": at,
                        "model": message["model"],
                        "size": read + wrote + new,
                        "read": read,
                        "wrote": wrote,
                        "out": out,
                        "$": [
                            round(n * p / 1e6, 5)
                            for n, p in ((new, price[0]), (wrote, price[1]), (read, price[2]), (out, price[3]))
                        ],
                    }
            for block in content if isinstance(content, list) else []:
                if block.get("type") == "tool_use" and block.get("id") not in calls:
                    calls.add(block["id"])
                    given = block.get("input") or {}
                    arg = next((str(given[a]) for a in ARGS if given.get(a)), "")
                    said = str(given.get("message", ""))
                    yield {
                        "k": "call",
                        "at": at,
                        "id": block["id"],
                        "tool": block["name"],
                        "arg": arg[:3000],
                        "n": len(json.dumps(given)),
                        "bg": bool(given.get("run_in_background")),
                        "msg": said[:3000],
                    }
                elif block.get("type") == "text" and block.get("text"):
                    yield {"k": "said", "at": at, "n": len(block["text"]), "text": block["text"][:3000]}


def one(job):
    path, out = job
    stat = path.stat()
    mark = {"path": str(path), "size": stat.st_size, "mtime": stat.st_mtime}
    if out.exists():
        with out.open(encoding="utf-8") as old:
            if json.loads(old.readline()) == mark:
                return 0
    with out.open("w", encoding="utf-8") as new:
        new.write(json.dumps(mark) + "\n")
        for event in events(path):
            new.write(json.dumps(event, ensure_ascii=False) + "\n")
    return 1


def load(folder: Path):
    """Every session as (session id, agent file or None, its events)."""
    for file in sorted(folder.glob("*.jsonl")):
        with file.open(encoding="utf-8") as lines:
            path = Path(json.loads(next(lines))["path"])
            got = [json.loads(line) for line in lines]
        agent = path.stem if "subagents" in path.parts else None
        yield (path.parts[path.parts.index("subagents") - 1] if agent else path.stem), agent, got


def main():
    since, folder = time.time() - float(sys.argv[1]) * 86400, Path(sys.argv[2])
    folder.mkdir(parents=True, exist_ok=True)
    paths = [p for p in h.PROJECTS.rglob("*.jsonl") if p.stat().st_mtime >= since]
    jobs = [
        (p, folder / f"{p.parent.parent.name[:8] if 'subagents' in p.parts else 'main'}-{p.stem}.jsonl") for p in paths
    ]
    jobs.sort(key=lambda j: -j[0].stat().st_size)
    begun = time.time()
    with ProcessPoolExecutor(8) as pool:
        done = sum(pool.map(one, jobs))
    print(
        f"{done} of {len(jobs)} files read in {time.time() - begun:.0f} s; {sum(f.stat().st_size for f in folder.glob('*')) >> 20} MB kept"
    )


if __name__ == "__main__":
    main()
