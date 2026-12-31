"""Where each agent harness keeps its conversations, for `backup.py register-transcripts`.

An allow-list: only the files that hold a conversation or the record of one are named, so a harness
folder's credentials, tokens and settings are never picked up, including ones a later version adds.
Each entry is (name, folders under a home directory, file patterns inside such a folder). The folders
cover Windows and Linux; one that does not exist is passed over.
"""

from collections.abc import Iterator
from pathlib import Path

_EDITORS = (
    "AppData/Roaming/Code/User",
    "AppData/Roaming/Code - Insiders/User",
    ".config/Code/User",
    ".config/Code - Insiders/User",
    ".vscode-server/data/User",
)

HARNESSES: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "claude-code",
        (".claude",),
        (
            "projects/**/*",
            "history.jsonl",
            "plans/**/*.md",
            "jobs/*/timeline.jsonl",
            "jobs/*/state.json",
        ),
    ),
    (
        "claude-desktop",
        # the app's `local_*.json` files are left out: they carry its MCP server settings
        ("AppData/Roaming/Claude", "AppData/Local/Claude-Data/*", ".config/Claude"),
        (
            "local-agent-mode-sessions/*/*/local_*/audit.jsonl",
            "local-agent-mode-sessions/*/*/local_*/.claude/projects/**/*",
            "local-agent-mode-sessions/*/*/agent/memory/**/*",
        ),
    ),
    (
        "codex",
        (".codex",),
        (
            "sessions/**/*",
            "archived_sessions/**/*",
            "attachments/**/*",
            "history.jsonl",
            "session_index.jsonl",
            "thread_history_*.sqlite",
            "memories_*.sqlite",
        ),
    ),
    (
        "gemini",
        (".gemini",),
        (
            "antigravity*/conversations/**/*",
            "antigravity*/brain/**/*",
            "antigravity*/annotations/**/*",
            "antigravity*/implicit/**/*",
            "antigravity*/conversation_summaries.db",
            "antigravity*/history.jsonl",
            "tmp/*/chats/**/*",
            "tmp/*/logs.json",
        ),
    ),
    (
        "copilot-cli",
        (".copilot",),
        (
            "session-state/*/events.jsonl",
            "session-state/*/workspace.yaml",
            "session-state/*/plan.md",
            "session-state/*/checkpoints/**/*",
            "session-state/*/files/**/*",
            "history-session-state/**/*",
            "session-store.db",
            "command-history-state.json",
        ),
    ),
    (
        "cursor",
        (".cursor",),
        ("chats/**/store.db", "chats/**/meta.json", "projects/*/agent-transcripts/**/*"),
    ),
    (
        "vscode-chat",
        _EDITORS,
        (
            "workspaceStorage/*/chatSessions/**/*",
            "workspaceStorage/*/workspace.json",
            "globalStorage/emptyWindowChatSessions/**/*",
        ),
    ),
)
# SQLite's side files: the database is copied as one consistent snapshot, which holds what they hold.
SIDECARS = ("-wal", "-shm", "-journal")
# a workspace's own description is kept only to say which project a chat belongs to
_COMPANIONS = {"workspaceStorage/*/workspace.json"}


def files(base: Path, patterns: list[str] | tuple[str, ...]) -> Iterator[tuple[str, Path]]:
    """The files under `base` that the patterns name, each once, in a stable order."""
    found: dict[str, Path] = {}
    for pattern in patterns:
        for path in base.glob(pattern):
            if path.is_symlink() or not path.is_file() or path.name.endswith((*SIDECARS, ".lock", ".key")):
                continue
            found[path.relative_to(base).as_posix()] = path
    yield from sorted(found.items())


def find(home: Path) -> list[tuple[str, Path, list[str]]]:
    """(name, folder, patterns) for every harness that has a conversation under this home."""
    found: list[tuple[str, Path, list[str]]] = []
    for name, folders, patterns in HARNESSES:
        telling = [p for p in patterns if p not in _COMPANIONS]
        bases = [base for folder in folders for base in sorted(home.glob(folder)) if base.is_dir()]
        held = [base for base in bases if any(True for _ in files(base, telling))]
        for number, base in enumerate(held, 1):
            found.append((name if number == 1 else f"{name}-{number}", base, list(patterns)))
    return found
