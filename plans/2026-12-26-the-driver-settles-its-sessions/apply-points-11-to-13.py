# ruff: noqa: E501
from pathlib import Path


def swap(path, pairs):
    text = path.read_text(encoding="utf-8")
    for old, new in pairs:
        assert text.count(old) == 1, (path.name, text.count(old), old[:90])
        text = text.replace(old, new)
    path.write_text(text, encoding="utf-8", newline="\n")


swap(
    Path("skills/parallel-agents-taudelta/scripts/sessions.py"),
    [
        (
            """def repository(runner: Runner, folder""",
            '''def need_trust(folder: str) -> None:
    """Claude Code asks a person whether it may trust a folder, and a session that waits there never gets its
    task. It counts what lies in a trusted folder as trusted. Its record of that is only read here."""
    home = os.environ.get("CLAUDE_CONFIG_DIR") or Path.home()
    try:
        known = json.loads((Path(home) / ".claude.json").read_text(encoding="utf-8"))["projects"]
        yes = [parts(name) for name, said in known.items() if said.get("hasTrustDialogAccepted")]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return  # it keeps that in another way, so nothing can be said
    here = parts(folder)
    if not any(here[: len(one)] == one for one in yes):
        raise Refused(
            f"Claude Code does not trust {folder} yet: the user has to start it there once and answer that"
            " themselves. Nothing was started"
        )


def repository(runner: Runner, folder''',
        ),
        (
            """    same_side(folder)
    session = str(uuid.uuid4())
""",
            """    same_side(folder)
    need_trust(folder)
    session = str(uuid.uuid4())
""",
        ),
        (
            """def reply_reasons(path""",
            '''def never_began(record: Record, terminal: dict[str, Any] | None, running: dict[str, dict[str, Any]]) -> bool:
    """It ended without a transcript, so it never got its task and there is nothing to read or to review."""
    ended = record["session"] not in running and (terminal is None or terminal.get("state") != "live")
    return ended and transcript(record["session"]) is None


def reply_reasons(path''',
        ),
        (
            """    terminal = terminal_of(runner, record)
    if terminal is None:
        if record["session"] in running:
""",
            """    terminal = terminal_of(runner, record)
    if never_began(record, terminal, running):
        return reasons
    if terminal is None:
        if record["session"] in running:
""",
        ),
        (
            """    reasons = reasons_to_keep(runner, record, args.read, claude_sessions(runner), args.user_asked, bool(args.answered))
    checked = {**record, "worktree": None} if args.keep_worktree else record
    open_ones = [] if args.unreviewed else unreviewed(checked)
    reviewed = CLOSING.is_file() and not (args.unreviewed or open_ones)
""",
            """    running = claude_sessions(runner)
    reasons = reasons_to_keep(runner, record, args.read, running, args.user_asked, bool(args.answered))
    checked = {**record, "worktree": None} if args.keep_worktree else record
    unasked = args.unreviewed or never_began(record, terminal_of(runner, record), running)
    open_ones = [] if unasked else unreviewed(checked)
    reviewed = CLOSING.is_file() and not (unasked or open_ones)
""",
        ),
        (
            """    if terminal_of(runner, record) is not None:
        runner(["hc", "kill", record["terminal"], "--json"])
        for _ in range(10):
            if record["session"] not in claude_sessions(runner):
                break
            sleep(1)
        else:
            raise Refused("it was told to end and still runs; nothing else was touched")
        runner(["hc", "rm", record["terminal"], "--json"])
""",
            """    if (terminal := terminal_of(runner, record)) is not None:
        if terminal.get("state") == "live":
            runner(["hc", "kill", record["terminal"], "--json"])
            for _ in range(10):
                if record["session"] not in claude_sessions(runner):
                    break
                sleep(1)
            else:
                raise Refused("it was told to end and still runs; nothing else was touched")
        runner(["hc", "rm", record["terminal"], "--json"])
""",
        ),
        (
            """    return at - path.stat().st_mtime if path else 0
""",
            """    return at - (path.stat().st_mtime if path else datetime.fromisoformat(record["started"]).timestamp())
""",
        ),
        (
            """    if left_items(reply) is None:
        reasons.append("it does not say""",
            """    if left_items(reply) is None and not never_began(record, terminal_of(runner, record), running):
        reasons.append("it does not say""",
        ),
    ],
)

T = Path("tests/unit/test_sessions.py")
with T.open("a", encoding="utf-8", newline="\n") as tests:
    tests.write("""

# --- a session that never began ------------------------------------------------------------------------


def trust(machine: Machine, folder: Path, accepted: bool) -> None:
    home = Path(sessions.os.environ["CLAUDE_CONFIG_DIR"])
    home.mkdir(parents=True, exist_ok=True)
    said = {"projects": {folder.as_posix(): {"hasTrustDialogAccepted": accepted}}}
    (home / ".claude.json").write_text(json.dumps(said), encoding="utf-8")


def test_nothing_is_started_where_claude_code_would_first_ask_a_person(machine: Machine):
    trust(machine, machine.repo, accepted=False)
    with pytest.raises(sessions.Refused, match="does not trust .* yet: the user has to start it there once"):
        begin(machine)
    assert machine.started == []
    assert sessions.records() == []
    assert not (machine.repo / ".claude" / "worktrees").exists()


def test_a_folder_inside_a_trusted_one_is_trusted(machine: Machine):
    trust(machine, machine.repo.parent, accepted=True)
    begin(machine)
    assert len(machine.started) == 1


def ended_before_it_began(machine: Machine, tab: bool) -> Path:
    tree = begin(machine)
    (machine.transcripts / f"{job_session()}.jsonl").unlink()
    machine.running.pop(job_session())
    machine.terminals["t1"]["state"] = "ended"
    if not tab:
        machine.terminals.clear()
    return tree


@pytest.mark.parametrize("tab", [True, False])
def test_a_session_that_never_began_is_closed_without_a_reply_or_a_review(machine: Machine, tab: bool):
    tree = ended_before_it_began(machine, tab)
    closing_says(check="this session is not known here")

    assert act(machine, "close", "job", "--verdict", "enough", "--nothing-left") == 0

    assert not tree.exists()
    assert machine.terminals == {}
    assert sessions.records()[0]["state"] == "closed"


def test_one_that_never_began_and_still_waits_in_its_tab_stays(machine: Machine):
    ended_before_it_began(machine, tab=True)
    machine.terminals["t1"]["state"] = "live"
    with pytest.raises(sessions.Refused, match="transcript was not found"):
        act(machine, "close", "job", "--verdict", "enough", "--nothing-left")


def test_work_in_the_worktree_of_one_that_never_began_keeps_it(machine: Machine):
    tree = ended_before_it_began(machine, tab=False)
    uncommitted(machine, tree)
    with pytest.raises(sessions.Refused, match="uncommitted"):
        act(machine, "close", "job", "--verdict", "enough", "--nothing-left")


def test_tidy_closes_one_that_never_began_when_its_starter_is_gone(machine: Machine, another: Callable[[], None]):
    tree = ended_before_it_began(machine, tab=False)
    record = sessions.records()[0]
    sessions.save({**record, "started": "2026-12-01T00:00:00+00:00"})
    another()
    act(machine, "tidy")
    assert not tree.exists()
""")


swap(
    Path("skills/parallel-agents-taudelta/scripts/sessions.py"),
    [
        (
            """    main = record["folder"]
    # The second is Claude Code's own lock, on a worktree from before this script made them. That session is over.
    listing = runner(["git", "-C", main, "worktree", "list", "--porcelain"]).split("\\n\\n")
    own = next(
        (entry for entry in listing if parts(entry.split("\\n")[0].removeprefix("worktree ")) == parts(folder)), ""
    )
""",
            """    main = record["folder"]
    own = known_to_git(runner, main, folder)
    if not own:  # its session took it out of git itself
        if files := remove_empty(Path(folder)):
            return f"git does not know {folder} any more, and it holds {files} files: look at them"
        if not runner(["git", "-C", main, "branch", "--list", branch]).strip():
            return "worktree and branch were gone already"
    # The second is Claude Code's own lock, on a worktree from before this script made them. That session is over.
""",
        ),
        (
            """    for attempt in range(5):
        try:
            runner(["git", "-C", main, "worktree", "remove", folder])
""",
            """    for attempt in range(5 if own else 0):
        try:
            runner(["git", "-C", main, "worktree", "remove", folder])
""",
        ),
        (
            """def remove_worktree(runner""",
            """def known_to_git(runner: Runner, main: str, folder: str) -> str:
    \"\"\"What `git worktree list` says of a folder; "" when it is no worktree.\"\"\"
    listing = runner(["git", "-C", main, "worktree", "list", "--porcelain"]).split("\\n\\n")
    return next(
        (entry for entry in listing if parts(entry.split("\\n")[0].removeprefix("worktree ")) == parts(folder)), ""
    )


def remove_empty(folder: Path) -> int:
    \"\"\"Removes a folder in which there is no file, or returns how many there are. A link counts as one and is
    not followed.\"\"\"
    files, folders = 0, [folder]
    for at in folders:  # it grows while it is read
        for entry in os.scandir(at):
            facts = entry.stat(follow_symlinks=False)
            if stat.S_ISDIR(facts.st_mode) and not getattr(facts, "st_reparse_tag", 0):
                folders.append(Path(entry.path))
            else:
                files += 1
    if not files:
        for at in reversed(folders):
            at.rmdir()
    return files


def remove_worktree(runner""",
        ),
        (
            """    if tree and Path(tree).is_dir():
        problems += uncommitted(runner, tree)
""",
            """    # In a folder git does not know, it would answer for the checkout around it.
    if tree and Path(tree).is_dir() and known_to_git(runner, record["folder"], tree):
        problems += uncommitted(runner, tree)
""",
        ),
    ],
)
with T.open("a", encoding="utf-8", newline="\n") as tests:
    tests.write("""

@pytest.mark.parametrize("files", [0, 2])
def test_a_worktree_its_session_took_out_of_git_goes_when_no_file_is_in_it(machine: Machine, files: int):
    tree = begin(machine)
    git(machine.repo, "worktree", "unlock", str(tree))
    git(machine.repo, "worktree", "remove", "--force", str(tree))
    git(machine.repo, "branch", "-D", "worktree-job")
    (tree / "deep" / "er").mkdir(parents=True)
    for number in range(files):
        (tree / "deep" / f"{number}.txt").write_text("x", encoding="utf-8")
    (machine.repo / "new.txt").write_text("the user's own change in the checkout around it", encoding="utf-8")

    assert act(machine, *CLOSE) == 0

    assert tree.exists() is bool(files)
    left = sessions.records()[0]["left"]
    assert ("holds 2 files" in left) if files else (left == "worktree and branch were gone already")
""")
