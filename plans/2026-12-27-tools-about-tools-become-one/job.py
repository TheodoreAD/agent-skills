# ruff: noqa: C901, E501 - a measuring script, kept as it ran
"""One job from the user's sentence to the merge, from the transcripts of the sessions it went through. Reads only.

usage: job.py <from ISO> <to ISO> <regex of the job> <transcript or session id> ...
Prints, for each session: what came in, what was sent, skills, our scripts and tasks, commits, and every wait over
five minutes with what came before and after it. Then the totals.
"""

import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

PROJECTS = Path.home() / ".claude/projects"
# The run also matched one private repo's command, left out of this published copy.
OURS = re.compile(
    r"([\w-]+\.py)\s+([a-z][\w-]*)?|\binv(?:oke)?\s+([\w-]+\.[\w-]+)|\b(git (?:commit|merge|push|worktree add)|gh pr \w+|hc \w+)"
)
KNOWN = {
    "plans.py",
    "decisions.py",
    "desk.py",
    "sessions.py",
    "harvest.py",
    "closing.py",
    "checkpoint.py",
    "leftovers.py",
    "pr_scribe.py",
    "library.py",
    "backup_vaults.py",
}


def text(content) -> str:
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text", "") for b in content or [] if isinstance(b, dict) and b.get("type") == "text")


def flat(said: str, width: int = 260) -> str:
    return re.sub(r"\s+", " ", said)[:width]


def rows(path: Path, begin: str, end: str):
    names = {}
    with path.open(encoding="utf-8", errors="replace") as lines:
        for line in lines:
            if '"type":"api-request' in line[:400] or '"timestamp"' not in line:
                continue
            row = json.loads(line)
            at = row.get("timestamp") or ""
            if not begin <= at <= end:
                continue
            message, note = row.get("message") or {}, row.get("attachment") or {}
            content = message.get("content")
            if note.get("type") == "queued_command":
                yield at, "in", (note.get("origin") or {}).get("kind") or "?", text(note.get("prompt"))
            elif row.get("type") == "user":
                for block in content if isinstance(content, list) else []:
                    if block.get("type") == "tool_result":
                        yield at, "result", names.get(block.get("tool_use_id"), "?"), ""
                said = text(content)
                if said and not row.get("isMeta"):
                    yield at, "in", (row.get("origin") or {}).get("kind") or "user/brief", said
            elif row.get("type") == "assistant":
                for block in content if isinstance(content, list) else []:
                    if block.get("type") == "tool_use":
                        given = block.get("input") or {}
                        names[block["id"]] = block["name"]
                        yield at, "call", block["name"], json.dumps(given, ensure_ascii=False)
                    elif block.get("type") == "text":
                        yield at, "said", "", block["text"]


def main() -> None:
    begin, end, about = sys.argv[1], sys.argv[2], re.compile(sys.argv[3], re.IGNORECASE)
    for sid in sys.argv[4:]:
        path = next(PROJECTS.glob(f"*/{sid}*.jsonl"))
        used, waits, last, whole = Counter(), [], None, 0.0
        print(f"\n===== {path.stem[:8]} {path.parent.name[-30:]}")
        for at, kind, who, said in rows(path, begin, end):
            now = datetime.fromisoformat(at)
            if last and (gap := (now - last[0]).total_seconds()) > 300:
                waits.append((gap, last[0], last[1], f"{kind} {who} {flat(said, 90)}"))
            last = (now, f"{kind} {who} {flat(said, 90)}")
            whole = whole or now.timestamp()
            mark = at[5:16].replace("T", " ")
            if kind == "call" and who in ("PowerShell", "Bash"):
                command = json.loads(said).get("command", "")
                for script, verb, task, other in OURS.findall(command):
                    if script and script not in KNOWN:
                        continue
                    name = task or other or f"{script} {verb}".strip()
                    used[name] += 1
                    if about.search(command):
                        print(f"{mark} RUN  {name} :: {flat(command, 200)}")
            elif kind == "call" and who in ("Skill", "SendMessage", "Agent", "AskUserQuestion", "Write", "Edit"):
                given = json.loads(said)
                used[who if who != "Skill" else f"skill {given.get('skill')}"] += 1
                if who == "Skill" or about.search(said):
                    target = (
                        given.get("skill")
                        or given.get("to")
                        or given.get("file_path")
                        or given.get("description")
                        or ""
                    )
                    print(
                        f"{mark} {who} {target[-90:]} :: {flat(given.get('message') or given.get('new_string') or given.get('content') or '', 220)}"
                    )
            elif kind == "in" and about.search(said):
                print(f"{mark} IN {who} :: {flat(said, 420)}")
        print("  used:", ", ".join(f"{k} {n}" for k, n in used.most_common(60)))
        print(
            f"  waits over 5 min: {len(waits)}, {sum(w[0] for w in waits) / 60:.0f} min of {(last[0].timestamp() - whole) / 60 if last else 0:.0f}"
        )
        for gap, since, before, after in sorted(waits, reverse=True)[:12]:
            print(f"    {gap / 60:4.0f} min from {since:%d %H:%M} | {before} -> {after}")


if __name__ == "__main__":
    main()
