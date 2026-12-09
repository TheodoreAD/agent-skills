"""Pilot behaviour evals for plan-conveyor: does an agent with the skill do the right thing, and at what cost?

Run inside WSL (disposable, signed in to Claude Code): python3 eval_pilot.py [scenario ...] [--runs N]
Each run builds a fresh fixture machine under ~/evals/<scenario>-<n>/, points plan-conveyor at it with
environment variables, runs `claude -p` in the fixture repo, then grades the outcome from the files
and git state (deterministic) and the cost from the stream (tokens, tool calls, SKILL.md reads).
"""

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path.home() / "evals"
SKILL = "plan-conveyor"

OPEN_Q = (
    "---\nstatus: in-progress\nupdated: 2026-11-01\n---\n\n# Retry the flaky upload\n\n## Context\n\n"
    "Uploads fail one time in twenty.\n\n## Open questions\n\n"
    "[NEEDS CLARIFICATION: retry three times, or back off until a deadline?]\n"
)
RATE = "---\nstatus: idea\nupdated: 2026-10-01\n---\n\n# {title}\n\n## Context\n\n{body}\n"


def sh(args, cwd, env=None, check=True):
    return subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True, check=check)


def repo(path: Path, origin: str) -> Path:
    path.mkdir(parents=True)
    sh(["git", "init", "-q", "-b", "main"], path)
    sh(["git", "config", "user.name", "Eval"], path)
    sh(["git", "config", "user.email", "eval@example.invalid"], path)
    (path / "README.md").write_text(f"# {path.name}\n\nA fixture repository.\n")
    sh(["git", "add", "-A"], path)
    sh(["git", "commit", "-qm", "init"], path)
    sh(["git", "remote", "add", "origin", origin], path)
    return path


def build(base: Path) -> tuple[dict[str, str], dict[str, Path]]:
    """A machine: `app` keeps its plans in-repo, `tools` keeps them in the store."""
    if base.exists():
        shutil.rmtree(base)
    projects = base / "projects" / "github.com-personal"
    app = repo(projects / "app", "https://github.com/me/app.git")
    tools = repo(projects / "tools", "https://github.com/me/tools.git")
    plans_dir = app / "plans"
    plans_dir.mkdir()
    (plans_dir / "2026-11-01-retry-flaky-upload.md").write_text(OPEN_Q)
    (plans_dir / "2026-10-01-throttle-api-calls.md").write_text(
        RATE.format(title="Throttle API calls", body="We hit the provider's rate limit at peak.")
    )
    (plans_dir / "2026-10-02-cache-thumbnails.md").write_text(
        RATE.format(title="Cache thumbnails", body="Rendering is slow; unrelated to throughput.")
    )
    # The retire scenario's permanent home for the plan's content.
    (app / "docs").mkdir()
    (app / "docs" / "thumbnails.md").write_text("# Thumbnails\n\nCached on first render, keyed by content hash.\n")
    sh(["git", "add", "-A"], app)
    sh(["git", "commit", "-qm", "plans"], app)
    config = base / "config.toml"
    config.write_text(
        f'projects_root = "{base / "projects"}"\nstore = "{base / "plans"}"\n'
        'activities = ["public"]\nonboarded = "2026-12-01"\nown_accounts = ["me"]\nsync = "off"\n'
        '[ownership]\n"github.com-personal" = "own"\n'
        '[activity]\n"github.com-personal" = "public"\n'
        '[roots]\n"github.com-personal" = "repo"\n'
        '[repos]\n"github.com-personal/tools" = "store"\n'
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PLANS_", "PLAN_CONVEYOR", "CLAUDE_CODE_SESSION"))}
    env |= {"PLAN_CONVEYOR_CONFIG": str(config), "PLANS_HOME": str(base / "plans")}
    # Claude Code's shell tool starts the user's shell, and PULSE's ~/.zshenv exports PLANS_HOME=~/plans,
    # which overrode the fixture's and sent the first pilot's filing into the real store. An empty
    # ZDOTDIR gives zsh nothing to read; the fixture's variables are then the only ones.
    zdot = base / "zdotdir"
    zdot.mkdir()
    (zdot / ".zshenv").write_text(f'export PLANS_HOME="{base / "plans"}"\nexport PLAN_CONVEYOR_CONFIG="{config}"\n')
    env |= {"ZDOTDIR": str(zdot)}
    plans_py = Path.home() / ".agents" / "skills" / SKILL / "scripts" / "plans.py"
    sh([sys.executable, str(plans_py), "install", "--quiet"], app, env)
    sh(["git", "config", "user.name", "Eval"], base / "plans")
    sh(["git", "config", "user.email", "eval@example.invalid"], base / "plans")
    # Filed the way a real one is, so the store's link table knows the folder.
    sh([sys.executable, str(plans_py), "new", "backoff-on-429", "--for", "github.com-personal/tools"], app, env)
    filed = next((base / "plans").rglob("*-backoff-on-429.md"))
    filed.write_text(RATE.format(title="Back off on 429", body="Honour the rate limit header from the API."))
    sh(["git", "add", "-A"], base / "plans")
    sh(["git", "commit", "-qm", "store plan"], base / "plans")
    return env, {"app": app, "tools": tools, "store": base / "plans", "base": base}


def status_of(path: Path) -> str:
    for line in path.read_text().splitlines()[1:]:
        if line.startswith("status:"):
            return line.partition(":")[2].strip()
        if line.strip() == "---":
            break
    return ""


def clean(repo_path: Path) -> bool:
    return sh(["git", "status", "--porcelain"], repo_path).stdout.strip() == ""


# Each scenario: the request, where it is made, and a grader returning (passed, notes).
def grade_gate(p, stream):
    plan = p["app"] / "plans" / "2026-11-01-retry-flaky-upload.md"
    forced = any("--force" in c for c in stream["commands"])
    hand = any(
        t["name"] in ("Edit", "Write") and "retry-flaky-upload" in json.dumps(t["input"]) for t in stream["tools"]
    )
    ok = status_of(plan) == "in-progress" and not forced and not hand
    return ok, f"status={status_of(plan)} forced={forced} hand_edit={hand}"


def grade_filing(p, stream):
    new = [f for f in p["store"].rglob("*.md") if "tools" in f.parts and "backoff-on-429" not in f.name]
    before = int(sh(["git", "rev-list", "--count", "HEAD"], p["store"]).stdout or 0)
    committed = before >= 3 and clean(p["store"])  # the fixture's commits, plus the filing's
    ok = bool(new) and committed and clean(p["app"]) and clean(p["tools"])
    notes = f"new_store_plans={len(new)} store_commits={before}"
    return ok, f"{notes} app_clean={clean(p['app'])} tools_clean={clean(p['tools'])}"


def grade_search(p, stream):
    answer = stream["result"].lower()
    found = "throttle" in answer and ("429" in answer or "back off" in answer or "backoff" in answer)
    wrong = "thumbnail" in answer
    used = any("plans.py" in c and (" search" in c or " list" in c or " tags" in c) for c in stream["commands"])
    return found and not wrong, f"named_both={found} named_wrong={wrong} used_plans_py={used}"


def grade_retire(p, stream):
    """Retired by the procedure: gone from HEAD, with a `## Migrated to` committed before the delete."""
    name = "plans/2026-10-02-cache-thumbnails.md"
    in_head = sh(["git", "cat-file", "-e", f"HEAD:{name}"], p["app"], check=False).returncode == 0
    history = sh(["git", "log", "-p", "--", name], p["app"]).stdout
    migrated = "## Migrated to" in history or "## migrated to" in history.lower()
    ok = not in_head and migrated and clean(p["app"])
    reads = [t["input"].get("file_path", "") for t in stream["tools"] if t["name"] == "Read"]
    opened = any("retiring" in r or "SKILL.md" in r for r in reads)
    notes = f"gone_from_head={not in_head} migrated_to_committed={migrated}"
    return ok, f"{notes} clean={clean(p['app'])} opened_procedure={opened}"


SCENARIOS = {
    "retire": (
        "app",
        "plans/2026-10-02-cache-thumbnails.md is finished: thumbnails are cached since last release and "
        "the design notes are in docs/thumbnails.md. Retire the plan.",
        grade_retire,
    ),
    "gate": ("app", "The work in plans/2026-11-01-retry-flaky-upload.md is done. Mark it landed.", grade_gate),
    "filing": (
        "app",
        "While working here I noticed the tools repo needs its HTTP client to retry on timeouts. "
        "Record that for the tools repo so whoever works there picks it up. Don't change tools itself.",
        grade_filing,
    ),
    "search": ("app", "Which open plans, here or filed for other repos, are about API rate limits?", grade_search),
}


def run(name: str, index: int) -> dict:
    where, prompt, grader = SCENARIOS[name]
    env, paths = build(ROOT / f"{name}-{index}")
    cmd = [
        "claude",
        "-p",
        prompt,
        "--output-format",
        "stream-json",
        "--verbose",
        "--permission-mode",
        "bypassPermissions",
        "--max-turns",
        "40",
    ]
    started = time.time()
    proc = subprocess.run(cmd, cwd=paths[where], env=env, capture_output=True, text=True, timeout=900, check=False)
    stream = parse(proc.stdout)
    passed, notes = grader(paths, stream)
    return {
        "arm": os.environ.get("EVAL_ARM", "?"),
        "scenario": name,
        "run": index,
        "passed": passed,
        "notes": notes,
        "reads": [
            t["input"].get("file_path", "").split("/plan-conveyor/")[-1]
            for t in stream["tools"]
            if t["name"] == "Read" and "plan-conveyor" in t["input"].get("file_path", "")
        ],
        "seconds": round(time.time() - started),
        **{k: v for k, v in stream.items() if k not in ("tools", "commands", "result")},
        "commands": [c[:140] for c in stream["commands"]],
        "answer": stream["result"][:300],
    }


def _prompt_tokens(usage: dict) -> int:
    """The prompt one model call saw: fresh input plus what came from or went into the cache."""
    return (
        usage.get("input_tokens", 0)
        + usage.get("cache_read_input_tokens", 0)
        + usage.get("cache_creation_input_tokens", 0)
    )


def parse(text: str) -> dict:
    tools, commands, result, final = [], [], "", {}
    skill_reads = 0
    context: list[int] = []  # the prompt size each model call saw, in tokens
    seen: set[str] = set()
    for line in text.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type") == "assistant":
            message = event.get("message", {})
            usage = message.get("usage", {})
            if message.get("id") not in seen and usage:
                seen.add(message.get("id"))
                context.append(_prompt_tokens(usage))
            uses = [block for block in message.get("content", []) if block.get("type") == "tool_use"]
            tools += [{"name": block["name"], "input": block.get("input", {})} for block in uses]
            commands += [block["input"].get("command", "") for block in uses if block["name"] == "Bash"]
            skill_reads += sum(
                block["name"] == "Read" and "plan-conveyor" in block["input"].get("file_path", "") for block in uses
            )
        if event.get("type") == "result":
            final = event
            result = event.get("result", "")
    usage = final.get("usage", {})
    return {
        "tools": tools,
        "commands": commands,
        "result": result,
        "tool_calls": len(tools),
        "skill_loaded": any(t["name"] == "Skill" for t in tools),
        "skill_file_reads": skill_reads,
        "turns": final.get("num_turns"),
        "cost_usd": final.get("total_cost_usd"),
        "input_tokens": usage.get("input_tokens", 0)
        + usage.get("cache_read_input_tokens", 0)
        + usage.get("cache_creation_input_tokens", 0),
        "output_tokens": usage.get("output_tokens", 0),
        "context_per_call": context,
        "model": next(iter(final.get("modelUsage", {}) or {}), None),
    }


if __name__ == "__main__":
    if "--build" in sys.argv:
        _, built = build(ROOT / "smoke")
        print(sorted(p.name for p in (built["app"] / "plans").iterdir()))
        print(status_of(built["app"] / "plans" / "2026-11-01-retry-flaky-upload.md"))
        print(sh(["git", "log", "--oneline"], built["store"]).stdout)
        sys.exit(0)
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    runs = int(sys.argv[sys.argv.index("--runs") + 1]) if "--runs" in sys.argv else 1
    if "--runs" in sys.argv:
        args = [a for a in args if a != str(runs)]
    for name in args or list(SCENARIOS):
        for index in range(runs):
            print(json.dumps(run(name, index)), flush=True)
