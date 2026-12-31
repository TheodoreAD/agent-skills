"""`session-bash-audit`'s pattern detectors, against hand-written commands.

The skill's own rule: test the regex against hand-written cases before trusting its count. Every
case here is a shape a real transcript produced, and the first group is the one that flattered the
number — a `|` inside a quoted regex alternation counted as a pipe to `head`/`tail`.
"""

import importlib.util
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

AUDIT_PY = Path(__file__).resolve().parents[2] / "skills" / "session-bash-audit" / "scripts" / "audit.py"


def _load():
    spec = importlib.util.spec_from_file_location("audit_script", AUDIT_PY)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["audit_script"] = module
    spec.loader.exec_module(module)
    return module


audit = _load()


def tags_of(cmd: str) -> set[str]:
    return {name for name, (predicate, _why) in audit.PATTERNS.items() if predicate(cmd)}


@pytest.mark.parametrize(
    "cmd",
    [
        'rg -n "^#|head|tail|pipe" contributing/global-agents-md.md',
        "rg -n 'head|tail|READ_ONLY' scripts/prompts.py",
        'rg -n "tail|head" ~/.claude/settings.json',
        'git commit -m "plans: a piped gate | tail is not a rule"',
    ],
)
def test_a_pipe_inside_quotes_is_not_a_pipe(cmd):
    """Confirmed 2026-09-05: a session measured at 4% `head/tail` had three hits, every one an `rg`
    pattern naming the very tags it was being counted as. The real rate was 0%."""
    assert "head/tail" not in tags_of(cmd)
    assert "exit-masked" not in tags_of(cmd)
    assert "search|head" not in tags_of(cmd)


@pytest.mark.parametrize(
    ("cmd", "expected"),
    [
        ("inv quality.precommit 2>&1 | tail -3", {"head/tail", "exit-masked"}),
        ("git log --oneline | head -5", {"head/tail"}),
        ("rg -n foo . | head -20", {"head/tail", "search|head"}),
        ('echo "a | tail" | tail -1', {"head/tail"}),
        ("pytest -q > log 2>&1; rg -n FAILED log | head -3", {"head/tail", "redirect-then-filter", "search|head"}),
    ],
)
def test_a_real_pipe_still_counts(cmd, expected):
    assert expected <= tags_of(cmd)


def test_a_heredoc_body_is_not_a_command():
    cmd = "python3 - <<'PY'\nprint('x | head')\nPY"
    assert "head/tail" not in tags_of(cmd)
    assert "heredoc" in tags_of(cmd)


ESCAPED_QUOTE_SAMPLES = [
    # The two 2026-09-27 samples, each one `rg` call that was tagged `chain5`.
    r'rg -n "help:\"|gcloud|services enable|Remove|os\.Remove|Stdin|\"-\"" main.go cmd.go',
    r"""rg -o --no-filename -N "['\"](gmail|calendar|tasks)\.[a-zA-Z]+['\"]" src --glob '*.go'""",
]


@pytest.mark.parametrize("cmd", ESCAPED_QUOTE_SAMPLES)
def test_an_escaped_quote_does_not_close_a_double_quoted_string(cmd):
    assert len(audit.split_chain(cmd)) == 1
    assert not {tag for tag in tags_of(cmd) if tag.startswith("chain")}


@pytest.mark.parametrize(
    "cmd",
    [
        *ESCAPED_QUOTE_SAMPLES,
        'rg -n "a|b" f | tail -1',
        "echo 'it | is' > f && ls",
        r"echo 'back\slash | kept' ; ls",  # no escapes inside single quotes
        r'git commit -m "say \"x | y\"" -- a b',
        r'printf "%s\n" "a;b" | rg x',
        "cd ../other && git status",
    ],
)
def test_split_chain_and_strip_quoted_agree_on_where_quotes_are(cmd):
    """Two readers of the same quoting, which had drifted once: `QUOTED_RE` honoured `\\` inside
    double quotes and `split_chain` did not. Blanking the quotes first must not change the segment
    count, which holds only while both put the quote boundaries in the same places."""
    assert len(audit.split_chain(cmd)) == len(audit.split_chain(audit.strip_quoted(cmd)))


@pytest.mark.parametrize(
    ("cmd", "tagged"),
    [
        # The 2026-09-26 shapes: a cd kept from persisting, and `time` given a whole chain.
        ("bash -c 'cd \"$RESEARCH_HOME/repos/x\" && git fetch && git show HEAD | rg foo'", True),
        ("bash -c 'time (uv venv /tmp/v && uv pip install pkg)'", True),
        ("sh -ec 'make all'", True),
        ("zsh -lc 'echo hi'", True),
        ("cd ../other && bash -c 'ls'", True),
        # The prefix the harness sees is docker, not bash.
        ("docker run --rm img bash -c 'pytest -q'", False),
        # Named, not run.
        ('git commit -m "why bash -c prompts" -- a', False),
        ("rg -n 'bash -c' AGENTS.md", False),
        ("bash scripts/setup.sh", False),
    ],
)
def test_bash_c_counts_the_wrapper_the_harness_sees(cmd, tagged):
    assert ("bash-c" in tags_of(cmd)) is tagged


def test_bash_c_is_in_the_session_view():
    """It had a pattern and no session row, so a session using it read 0% on every row shown."""
    assert "bash-c" in audit.SESSION_ROWS
    assert "bash-c" in audit.SAMPLE_TAGS, "a new row's samples print on the commit that adds it"
    assert "bash-c" not in audit.EXPECTATIONS, "reported, not judged — not decided"


@pytest.mark.parametrize(
    ("cmd", "tagged"),
    [
        ("cat plans/a.md", True),
        ("head -20 plans/a.md", True),
        # The 2026-09-28 spelling that read 0: `-n` with the count.
        ("tail -n 3 plans/a.md plans/b.md", True),
        ("head -n 40 SKILL.md", True),
        ("tail -f server.log", False),  # following a log is not viewing a file
        ("git log --oneline | head -5", False),  # a pipe, which head/tail counts instead
    ],
)
def test_cat_view_counts_both_spellings_of_a_line_count(cmd, tagged):
    assert ("cat-view" in tags_of(cmd)) is tagged


def test_strip_quoted_keeps_the_shell_shape():
    assert audit.strip_quoted('rg -n "a|b" f | tail -1') == 'rg -n "" f | tail -1'
    assert audit.strip_quoted("echo 'it | is' > f") == 'echo "" > f'


# --------------------------------------------------------------------------------------------
# a heredoc hides its body, not the commands after it


def test_the_gate_run_after_a_heredoc_is_still_a_command():
    """`strip_heredoc` cut at the marker and returned everything before it, so a patch heredoc
    followed by the gate handed the table `python3 -` and nothing else. Measured 2026-09-06 over 7
    days: 1,267 tag hits lost across 30 sessions, 437 of them `head/tail` and 381 `exit-masked`, and
    per session the correction reached +12pp. One understated session is sample 6 of the published
    adherence corpus — 27% recorded against a real 37%."""
    cmd = "python3 - <<'PY'\nprint('x')\nPY\ninv quality.precommit 2>&1 | tail -30"
    tags = tags_of(cmd)
    assert "exit-masked" in tags
    assert "head/tail" in tags
    assert "heredoc" in tags


def test_two_heredocs_in_one_call_both_close():
    cmd = "cat > a <<'EOF'\nbody | head -1\nEOF\ncat > b <<'EOF'\nmore | head -1\nEOF\nsed -n '1,5p' a"
    tags = tags_of(cmd)
    assert "sed-n" in tags, "the command after the second body is still a command"
    assert "head/tail" not in tags, "neither body is"


def test_an_unterminated_heredoc_still_cuts_to_the_end():
    """Nothing after an unclosed body can be told from body, so the old behaviour is right there —
    a transcript entry truncated mid-write is the case that produces one."""
    assert audit.strip_heredoc("python3 - <<'PY'\nprint('x')\ninv precommit | tail -3") == "python3 - "


def _transcript_calls(*cmds: str):
    calls = [_call(cmd) for cmd in cmds]
    audit.tag_heredoc_rewrites(calls)
    return calls


def test_a_heredoc_script_counts_as_a_miss_only_when_no_diff_was_read_before_the_commit():
    """Since 2026-11-08 the home instructions sanction a script making a mechanical rewrite across
    many sites, if its `git diff` is read before the gate or the commit. The `heredoc` row counted it
    as a miss anyway. A whole-file write through `cat >` is still Write's job."""
    rewrite = "python3 - <<'PY'\nimport pathlib\nfor p in pathlib.Path('plans').glob('*.md'): pass\nPY"
    read, unread, written = (
        _transcript_calls(rewrite, "git diff --stat", "git commit -m x"),
        _transcript_calls(rewrite, "inv quality.precommit", "git diff"),
        _transcript_calls("cat > notes.md <<'EOF'\nhello\nEOF"),
    )
    assert {"heredoc", "heredoc-rewrite"} <= read[0].tags
    assert "heredoc-rewrite-unread" not in read[0].tags
    assert "heredoc-rewrite-unread" in unread[0].tags, "the gate ran before the diff was read"
    assert "heredoc-write" in written[0].tags
    assert "heredoc-rewrite" not in written[0].tags
    for row in ("heredoc-write", "heredoc-rewrite", "heredoc-rewrite-unread"):
        assert row in audit.SESSION_ROWS
        assert row not in audit.EXPECTATIONS, "reported, not judged — not decided"


def test_every_row_is_in_the_session_view_or_left_out_by_name():
    """`sed-i` was counted and never shown, so a session that broke the Edit rule read as clean."""
    shown, left_out = set(audit.SESSION_ROWS), set(audit.NOT_IN_SESSION_VIEW)
    assert set(audit.PATTERNS) - shown - left_out == set()
    assert shown & left_out == set()
    assert left_out <= set(audit.PATTERNS)
    assert "sed-i" in shown


@pytest.mark.parametrize(
    ("cmd", "rows"),
    [
        ('rg -L "pip install" snippets', {"rg-L"}),
        ("cd repo && rg -nL TODO", {"rg-L"}),
        ("rg -h 'def main' src", {"rg-h"}),
        ("git ls-files | rg -oh 'v[0-9]+' notes", {"rg-h"}),
        ("rg -I TODO src", {"rg-I"}),
        ("rg -h", set()),
        ("rg -h | head -5", set()),
        ("rg -l TODO src", set()),
        ("rg -i todo -tsh", set()),
        ("rg -ghtml -n title .", set()),
        ("ls -lhL", set()),
        ("du -sh . | rg total", set()),
        ("git commit -m 'rg -L lists the wrong set'", set()),
    ],
)
def test_the_letters_rg_reads_differently_from_grep(cmd: str, rows: set[str]):
    assert {tag for tag in _transcript_calls(cmd)[0].tags if tag in ("rg-L", "rg-h", "rg-I")} == rows


def test_a_here_string_is_not_a_heredoc():
    """`<<<` feeds one line to stdin and has no terminator, so reading it as a heredoc cut the
    command there and tagged `heredoc`. The only instance in the 7 days to 2026-09-06 was a `<<<`
    inside a quoted `rg` pattern, which quoting does not protect: `strip_heredoc` runs first."""
    cmd = "rg -o '<<< finished=[^>]*>>>' log | tail -1"
    assert "heredoc" not in tags_of(cmd)
    assert "head/tail" in tags_of(cmd), "and the rest of the command survives"


def test_a_dash_heredoc_closes_on_an_indented_terminator():
    """`<<-WORD` allows leading whitespace on the closing line and plain `<<WORD` does not, which is
    the shell's own rule. The strict form for plain `<<` is deliberate: resuming inside a body whose
    text happens to be the delimiter puts body text back into the table."""
    assert "head/tail" in tags_of("cat > f <<-EOF\n\tbody\n\tEOF\nrg x f | head -3")
    assert "head/tail" not in tags_of("cat > f <<EOF\n  EOF\nstill body | head -3\nEOF")


# --------------------------------------------------------------------------------------------
# a counter keyed on a bare tool name must not match its own prose


@pytest.mark.parametrize(
    ("cmd", "row"),
    [
        ('git commit -m "audit: rg -rn ate the bundle and rewrote every match"', "rg-replace"),
        ("python3 plans.py commit -m '2026-09-02-rg-replace-flag-used-twice.md'", "rg-replace"),
        ('git commit -m "prefer fd; find . -name x needs -not -path excludes"', "find-not-fd"),
        ("audit.py --days 30 --samples 0 | rg 'find-not-fd|grep-r-not-rg|find-exempt'", "find-not-fd"),
        ("audit.py --days 30 | rg 'grep-r-not-rg|grep/find'", "grep-r-not-rg"),
        ("python3 -c \"\nimport pathlib\np.write_text('run git -C x commit here')\n\"", "git-C-mutating"),
        ("python3 -c \"\nimport pathlib\np.write_text('run git -C x commit here')\n\"", "git-mutating"),
        ('rg -o -N -m1 "Bash\\(git -C \\* add\\) has a wildcard" log', "git-C-mutating"),
    ],
)
def test_a_tool_name_inside_quotes_is_not_an_invocation(cmd, row):
    """The bias is one-directional and lands where it hurts: the count rises exactly when someone is
    working on the audit, writing about the anti-pattern, or reading the report — which is exactly
    when the number is read. Measured over the seven days to 2026-09-05: `rg-replace` 39 tagged / 32
    real (~8% over), `find-not-fd` 41 / 37 (~10% over), every false positive from prose. The last
    two rows are the sharpest case, a session grepping the audit's own output for these row names
    and being counted as violating the rule the row measures — the `|` inside the quoted alternation
    read as a segment boundary, and `find-exempt` after it read as a `find`.
    """
    assert row not in tags_of(cmd)


@pytest.mark.parametrize(
    ("cmd", "expected"),
    [
        ("rg -rn pattern src/", {"rg-replace"}),
        ("rg -ril needle .", {"rg-replace"}),
        ("cd ../other-repo && rg -rn pattern .", {"rg-replace"}),
        ("git log --oneline | rg -rn pattern", {"rg-replace"}),
        ("rg --replace X pattern src/", {"rg-replace"}),
        ("find . -name '*.py'", {"find-not-fd"}),
        ("grep -rn needle src/", {"grep-r-not-rg"}),
        ('git -C "/tmp/a b" commit -m "x"', {"git-C-mutating", "git-mutating"}),
        ("cd /tmp/s && git init probe && git -C probe commit -m x", {"git-C-mutating", "git-mutating"}),
    ],
)
def test_a_real_invocation_still_counts(cmd, expected):
    """Anchoring must not cost the finding. `cd <path> && rg` is the one chain shape ~/.agents/AGENTS.md
    blesses and did occur in the corpus; it needs no special case, because `&&` is already one of
    the segment boundaries."""
    assert expected <= tags_of(cmd)


def test_printf_is_the_find_only_capability_the_exempt_row_exists_for():
    """`-printf` was missing from both rows' flag lists, so a call using find's own formatter was
    tagged a violation and never as exempt. The two rows are read as a ratio, so one call in the
    wrong row moves the number twice."""
    tags = tags_of("find tests -name 'test_*.py' -printf '%f\\n'")
    assert "find-exempt" in tags
    assert "find-not-fd" not in tags


# --------------------------------------------------------------------------------------------
# the own-repo tags compare against the slug the harness actually writes


@pytest.mark.parametrize(
    ("target", "project"),
    [
        ("/home/u/projects/my_repo", "-home-u-projects-my-repo"),
        ("/home/u/projects/a.b/c+d", "-home-u-projects-a-b-c-d"),
        ("/home/u/projects/x", "-home-u-projects-x"),
        ("C:\\Users\\u\\projects\\x", "C--Users-u-projects-x"),
    ],
)
def test_the_slug_replaces_every_non_alphanumeric(target, project):
    """Read from the Claude Code binary 2026-09-05: `replace(/[^a-zA-Z0-9]/g, "-")`. The tags
    replaced only `/` and `.`, so an underscore, a space or a Windows separator slugged to a
    directory the harness never writes and both own-repo rows reported zero — on every platform,
    not only the Windows one the skill had been warning about."""
    assert audit.slug_matches(target, project)
    assert audit._cd_tag(f"cd {target} && ls", project) == {"cd-own-repo"}
    assert audit._git_c_tag(f"git -C {target} status", project) == {"git-C-own-repo"}


def test_a_different_directory_is_still_not_the_own_repo():
    assert audit._cd_tag("cd /home/u/projects/other && ls", "-home-u-projects-my-repo") == {"cd-other"}
    assert audit._git_c_tag("git -C /home/u/projects/other log", "-home-u-projects-my-repo") == set()


def test_a_slug_past_the_cap_matches_on_its_prefix():
    """Past 200 characters the harness cuts the slug and appends a hash nobody can recompute, so
    equality has to become a prefix match — otherwise a deep path silently never matches."""
    deep = "/home/u/" + "/".join(["directory"] * 30)
    slug = audit.project_slug(deep)
    assert len(slug) > audit.SLUG_CAP
    assert audit.slug_matches(deep, slug[: audit.SLUG_CAP] + "-abc123")
    assert not audit.slug_matches(deep, slug[: audit.SLUG_CAP - 1] + "-abc123")


def test_short_project_no_longer_knows_the_authors_root(monkeypatch):
    monkeypatch.setattr(audit.Path, "home", classmethod(lambda cls: Path("/home/u")))
    assert audit.short_project("-home-u-projects-some-root-repo-tasks") == "some-root-repo-tasks"
    assert audit.short_project("-home-u-projects-flat-repo") == "flat-repo"
    assert audit.short_project("-home-u-elsewhere-thing") == "elsewhere-thing"
    assert audit.short_project("-tmp-scratch-x") == "-tmp-scratch-x"


# --------------------------------------------------------------------------------------------
# a baseline is irreplaceable, so writing one may not destroy one


@pytest.fixture
def _no_git(monkeypatch):
    """`instrument_commit` shells out; every test here is about the writer, not about git."""
    monkeypatch.setattr(audit, "instrument_commit", lambda: "abc1234")


@pytest.mark.usefixtures("_no_git")
def test_a_zero_expectation_is_judged_on_the_count(tmp_path, capsys):
    """It was `after <= 0.02`, which is not a definition of zero at any scale, and it hid the
    finding at both ends. Over the 7 days to 2026-09-06 every zero row passed for the busiest model
    while carrying hundreds of instances — `git-C-mutating` 288, `git-C-own-repo` 231, `echo-exit`
    146, `cd-own-repo` 94, all OK — and on a 157-call session one real `rg -rn` printed `1%(OK)`
    beside a session view printing the count. A verdict that cannot be falsified hides a finding,
    which is worse than one that overstates it."""
    calls = [_call("rg -rn cd src")] + [_call("ls") for _ in range(199)]
    baseline = tmp_path / "b.json"
    audit.save_baseline(calls, baseline, days=7.0, note="")

    audit.compare(calls, baseline, audit.EXPECTATIONS, "shipped")

    line = next(ln for ln in capsys.readouterr().out.splitlines() if "rg-replace-bundle" in ln)
    assert "rg-replace-bundle=1(MISS)" in line, "one instance in 200 calls is 0.5%, which the old band passed"


@pytest.mark.usefixtures("_no_git")
def test_a_zero_row_shows_no_delta_because_the_test_is_absolute(tmp_path, capsys):
    """A percentage-point delta on a row living near zero rounds to `-0pp` and says nothing, and a
    count delta is worse than nothing across different denominators: a 160-call session against a
    15,000-call corpus baseline would read `-288` as though it had improved."""
    clean = [_call("ls") for _ in range(200)]
    baseline = tmp_path / "b.json"
    audit.save_baseline([_call("rg -rn cd src"), *clean], baseline, days=7.0, note="")

    audit.compare(clean, baseline, audit.EXPECTATIONS, "shipped")

    line = next(ln for ln in capsys.readouterr().out.splitlines() if "rg-replace-bundle" in ln)
    assert "rg-replace-bundle=0(OK)" in line
    assert "pp" not in line.split("rg-replace-bundle=")[1].split()[0]


@pytest.mark.usefixtures("_no_git")
def test_writing_a_baseline_refuses_to_destroy_one(tmp_path):
    """The default path is UTC-dated, so a run at 02:13 local wrote the name the previous
    afternoon's baseline already had, and destroyed it with no prompt, no backup and no mention that
    anything was there — the only line of output being `baseline written to …`, last in a report
    several hundred lines long. A baseline measures a corpus that has since moved on, so it cannot
    be re-taken; every other writer in this corpus that can overwrite asks or diffs first.
    """
    path = tmp_path / "2026-09-04.json"
    audit.save_baseline([], path, days=4.0, note="pipefail live")

    with pytest.raises(SystemExit) as refusal:
        audit.save_baseline([], path, days=7.0, note="a later run")

    assert "refusing to overwrite" in str(refusal.value)
    assert "pipefail live" in str(refusal.value), "the refusal has to name what it would have destroyed"
    assert json.loads(path.read_text(encoding="utf-8"))["note"] == "pipefail live"


@pytest.mark.usefixtures("_no_git")
def test_force_is_how_a_baseline_is_destroyed_on_purpose(tmp_path):
    path = tmp_path / "2026-09-04.json"
    audit.save_baseline([], path, days=4.0, note="first")
    audit.save_baseline([], path, days=4.0, note="second", force=True)
    assert json.loads(path.read_text(encoding="utf-8"))["note"] == "second"


@pytest.mark.usefixtures("_no_git")
def test_a_baseline_records_the_instrument_that_wrote_it(tmp_path):
    """Two baselines a day apart were compared as though one instrument made both, while a pattern
    commit had landed 22 minutes before the second was written. A `--compare` straddling such a
    commit attributes a pattern change to the change being measured, in the direction that flatters
    it, and nothing in the JSON let a reader notice."""
    path = tmp_path / "b.json"
    audit.save_baseline([], path, days=4.0, note="")
    assert json.loads(path.read_text(encoding="utf-8"))["instrument"] == "abc1234"


@pytest.mark.usefixtures("_no_git")
def test_saved_carries_the_local_moment_not_a_bare_utc_date(tmp_path):
    """The corpus is local-time sessions, the plans are local-dated, and the user's day is local, so
    a bare UTC date in `saved` claimed the wrong one: both files on the machine that produced this
    finding recorded 2026-09-04, one of them written on the 5th. The filename stays UTC-dated, so an
    artefact already on disk keeps its scheme."""
    path = tmp_path / "b.json"
    audit.save_baseline([], path, days=4.0, note="")
    saved = json.loads(path.read_text(encoding="utf-8"))["saved"]
    assert datetime.fromisoformat(saved).tzinfo is not None


def _replaying_corpus(root: Path) -> None:
    """A parent transcript and the one its resume wrote, which repeats the parent's two calls."""

    def write(name: str, calls: list[tuple[str, str]]) -> None:
        lines = [
            json.dumps(
                {
                    "timestamp": f"2026-09-09T20:0{i}:00Z",
                    "message": {
                        "model": "claude-opus-5",
                        "content": [{"type": "tool_use", "id": tid, "name": "Bash", "input": {"command": cmd}}],
                    },
                }
            )
            for i, (tid, cmd) in enumerate(calls)
        ]
        (root / "-home-u-repo").mkdir(parents=True, exist_ok=True)
        (root / "-home-u-repo" / f"{name}.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")

    parent = [("toolu_a", 'git commit -m "x | tail"'), ("toolu_b", "ls")]
    write("b494b3ef-parent", parent)
    write("6794e240-resumed", [*parent, ("toolu_c", "git status")])


def test_a_call_a_resumed_transcript_replayed_is_counted_once_and_credited_to_its_parent(monkeypatch, tmp_path):
    """Measured 2026-09-13 over seven days: 649 of 9,012 calls, 7.2%, sat in more than one transcript,
    because a resumed session's transcript repeats its parent's history. `cut-message` read 7 over 5
    distinct calls. All 649 kept their `tool_use` id, which is what makes the id the key."""
    _replaying_corpus(tmp_path)
    monkeypatch.setattr(audit, "PROJECTS_DIR", tmp_path)

    calls, replayed = audit.load_calls(days=36500, project_filter=None)

    assert replayed == 2
    assert sorted((c.tool_use_id, c.session) for c in calls) == [
        ("toolu_a", "b494b3ef-parent"),
        ("toolu_b", "b494b3ef-parent"),
        ("toolu_c", "6794e240-resumed"),
    ]


def test_a_call_without_an_id_is_never_merged():
    """Two id-less calls are not evidence of a replay; merging them would lose a real call."""
    first, second = _call("ls"), _call("ls")
    kept, replayed = audit.drop_replayed([first, second])
    assert replayed == 0
    assert len(kept) == 2


@pytest.mark.usefixtures("_no_git")
def test_a_baseline_taken_before_the_dedupe_says_so_on_compare(tmp_path, capsys):
    """A baseline is a measurement that cannot be re-taken, so one saved before the dedupe is not
    adjusted — but a delta against it is partly the fix, and the comparison has to say which kind of
    baseline it is reading. The recorded count is that mark."""
    calls = [_call("ls") for _ in range(60)]
    after = tmp_path / "after.json"
    audit.save_baseline(calls, after, days=7.0, note="", replayed=649)
    assert json.loads(after.read_text(encoding="utf-8"))["replayed_dropped"] == 649

    before = tmp_path / "before.json"
    payload = json.loads(after.read_text(encoding="utf-8"))
    del payload["replayed_dropped"]
    before.write_text(json.dumps(payload), encoding="utf-8")

    audit.compare(calls, after, audit.EXPECTATIONS, "shipped")
    assert "predates replay dedupe" not in capsys.readouterr().out
    audit.compare(calls, before, audit.EXPECTATIONS, "shipped")
    assert "predates replay dedupe" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("cmd", "carries"),
    [
        ('git commit -m "plans: a subject" -- plans/x.md', True),
        ("git -C /r commit --message 'subject'", True),
        ('gh pr create --title t --body "the body"', True),
        ("git commit -F msg.txt", False),
        ("git commit --amend --no-edit", False),
        ("rg -n 'git commit -m \"x\"' transcript.jsonl", False),
    ],
)
def test_a_message_carrying_call_is_the_population_cut_message_is_drawn_from(cmd, carries):
    """The denominator the 2026-09-13 re-read had to compute by hand: 7 cut in 559 before a wording
    change, 0 in 12 after. A search for the shape is not the shape, the same rule every row keeps."""
    assert audit.carries_message(cmd) is carries


def test_the_session_view_prints_cut_message_against_its_population(capsys):
    calls = [_call('git commit -m "one said "the removals" twice" -- a.md'), _call('git commit -m "fine" -- b.md')]
    calls += [_call("ls")]
    audit._print_session_rows(calls)
    line = next(ln for ln in capsys.readouterr().out.splitlines() if "cut-message" in ln)
    assert "of 2 message-carrying calls" in line


@pytest.mark.usefixtures("_no_git")
def test_compare_says_when_the_two_windows_differ_and_counts_do_not_compare(tmp_path, capsys):
    """Confirmed 2026-09-13: `--days 3 --compare` against a baseline saved at `days=6.0` printed
    `cut-message=3(MISS)` with no remark, beside a remembered 6 — read as a halving. The verdict is
    absolute and stays; what was missing is that the output said the spans differ, and a population
    to set the count against."""
    calls = [_call('git commit -m "a "quoted" word" -- a.md')] + [_call('git commit -m "ok" -- b.md')] * 59
    baseline = tmp_path / "b.json"
    audit.save_baseline(calls, baseline, days=6.0, note="")

    audit.compare(calls, baseline, audit.EXPECTATIONS, "shipped", days=3.0)
    out = capsys.readouterr().out
    assert "windows differ: this run --days 3, the baseline --days 6" in out
    assert "cut-message=1/60(MISS)" in out

    audit.compare(calls, baseline, audit.EXPECTATIONS, "shipped", days=6.0)
    assert "windows differ" not in capsys.readouterr().out

    audit.compare(calls, baseline, audit.EXPECTATIONS, "shipped")
    assert "this run is one session" in capsys.readouterr().out


def test_no_checkout_means_no_instrument_rather_than_a_wrong_one(monkeypatch, tmp_path):
    """The installed copy is not in a checkout, and `None` there is the useful answer — a SHA
    borrowed from whatever repo the file happened to sit under would be worse than none."""

    def untracked(argv, **kwargs):
        assert argv[0] == "git"
        return subprocess.CompletedProcess(argv, 1, "", "not in a git dir")

    monkeypatch.setattr(audit.subprocess, "run", untracked)
    assert audit.instrument_commit() is None


# --------------------------------------------------------------------------------------------
# the session view: one row per line, count first, and every row printed


def _call(cmd: str, result: str = ""):
    call = audit.Call(
        cmd=cmd, model="m", project="p", session="s", subagent=False, timestamp="", error=False, result=result
    )
    audit.classify(call)
    return call


# --------------------------------------------------------------------------------------------
# truncation events: the shape versus the harm
#
# Every other row counts how often a session composed a call that *could* lose data. This counts
# the loss, and it only became answerable because the agent shell sets `pipefail`: before that a
# writer killed by SIGPIPE returned 0 through the filter and was indistinguishable from a clean run.


def test_only_the_two_statuses_that_mean_cut_are_counted():
    """`141` is death by SIGPIPE and `120` a Python process failing to flush stdout at shutdown for
    the same reason — the shape every script in this repo had before it handled SIGPIPE. Both are
    unambiguous. A failing gate behind a filter also returns non-zero under `pipefail`, and that is
    the gate failing rather than the output being cut; merging them would destroy the distinction
    this row exists to make."""
    cut = audit.truncation_events(
        [
            _call("inv quality.precommit 2>&1 | head -20", "Exit code 120\nsome output"),
            _call("git log | head -5", "Exit code 141"),
            _call("pytest 2>&1 | tail -5", "Exit code 1\nFAILED test_x"),
            _call("rg pattern | head", "Exit code 1"),
            _call("ls | head", ""),
        ]
    )
    assert [c.exit_code for c in cut] == [120, 141]


def test_an_exit_code_in_the_output_is_not_the_calls_own():
    """Anchored at the start, because a command whose *output* discusses exit codes is not a command
    that exited with one — `rg 'Exit code 141' transcript.jsonl` is the obvious way to hit this."""
    assert _call("rg 'exit'", "Exit code 0\nthe docs say Exit code 141 means SIGPIPE").exit_code == 0
    assert _call("rg 'exit'", "the docs say Exit code 141 means SIGPIPE").exit_code is None


def test_the_cut_count_prints_beside_the_shape_it_belongs_to(capsys):
    """Measured 2026-09-08 over 30 days: 9,224 calls tagged `head/tail`, **9** of which actually cut
    output — 0.10%. So the habit's cost is overwhelmingly the re-run and the masked exit, not lost
    bytes, and the two numbers have to be readable together or the row's own "hides failures" claim
    reads as the common case.

    Beside the row rather than as a new `SESSION_ROWS` entry: a new row is absent from every stored
    baseline and reads as a regression on the first `--compare`.
    """
    calls = [_call("git log | head -5", "Exit code 141"), *(_call("ls | head") for _ in range(9))]
    audit._print_session_rows(calls)
    row = next(line for line in capsys.readouterr().out.splitlines() if "head/tail" in line)
    assert "1 actually cut output" in row


def test_the_session_view_prints_every_row_including_the_zeros(capsys):
    """A session could commit `rg-replace` and read an adherence line that never mentioned it, in
    either direction — `RATE_COLUMNS` was built for the per-model corpus table and the session view
    inherited it. A row nobody prints cannot be read as zero; a row printed as `0` can."""
    audit._print_session_rows([_call("ls")])
    out = capsys.readouterr().out
    for row in ("rg-replace", "find-not-fd", "grep-r-not-rg", "find-exempt"):
        assert f"{row:24}     0" in out, f"{row} has to print its zero"
    for row in audit.EXPECTATIONS:
        assert row in out, "a verdict without a printed number behind it is the defect this fixes"


def test_a_single_instance_prints_as_a_count_not_as_zero_percent(capsys):
    """Rates print as `:.0%`, so at a median session of 247 calls one instance is 0.40% and rounds
    away. Measured 2026-09-06 over 67 sessions: of the 30 with an `rg-replace` hit, 13 would print
    `0%`. The count is what the reader acts on; the rate stays because `--compare` judges it."""
    calls = [_call("rg -rn pattern src")] + [_call("ls") for _ in range(299)]
    audit._print_session_rows(calls)
    row = next(line for line in capsys.readouterr().out.splitlines() if "rg-replace" in line)
    assert "1" in row.split()[1], "the count says one"
    assert row.split()[2] == "0%", "and the rate still rounds to zero, which is why the count is there"


def test_the_masked_row_separates_a_gate_from_a_listing(capsys):
    """The raw `exit-masked` rate ranks sessions backwards on consequence: masking forty listings has
    no reader, masking one gate run and saying "green" does. A count rather than a listing of the
    calls — at corpus scale the gate half is 50% of the masked population, non-empty for 55 of 67
    sessions, median 14 distinct shapes."""
    calls = [
        _call("inv quality.precommit 2>&1 | tail -30"),
        _call("pytest tests/unit 2>&1 | tail -3"),
        _call("plans.py list 2>&1 | head -60"),
    ]
    assert len(audit.masked_gate(calls)) == 2
    audit._print_session_rows(calls)
    row = next(line for line in capsys.readouterr().out.splitlines() if "exit-masked" in line)
    assert "2 wrapped a gate, 1 a listing" in row


def test_the_confidentiality_scan_is_a_gate_not_a_listing():
    """The 2026-09-13 miss: three of these reported as listings, the zero-gates branch in reach."""
    scan = "python3 ~/.agents/skills/plan-conveyor/scripts/plans.py scan --path ~/plans 2>&1 | head -5"
    assert len(audit.masked_gate([_call(scan), _call("plans.py scan --mode staged 2>&1 | tail -3")])) == 2


@pytest.mark.parametrize(
    ("cmd", "bundled"),
    [
        ("rg -rn cd src", True),
        ("rg -ril todo .", True),
        ("rg -nr pat f", True),
        ("rg -o -r '' 'v[0-9]+' notes.md", False),
        ("rg --replace '' -o pat f", False),
        ("rg -il todo .", False),
    ],
)
def test_only_a_bundled_r_is_the_accident(cmd, bundled):
    """A flag group of two or more letters containing `r` means `-r` took the rest of the group as
    its replacement string, and nobody wants that. A lone `-r` is the deliberate `rg -o -r ''`
    extraction idiom — 13 of the parent row's 86 hits over the 30 days to 2026-09-06 — which is why
    `EXPECTATIONS` scores the bundle and leaves `rg-replace` itself unjudged."""
    tags = tags_of(cmd)
    assert ("rg-replace-bundle" in tags) is bundled
    assert "rg-replace" in tags or not bundled


def test_exit_masked_is_reported_and_never_judged():
    """It measures a hazard, not a defect. Whether a masked exit code cost anything depends on the
    shell: under `pipefail` a pipeline reports the rightmost non-zero status, so nothing was hidden.
    The transcript records the command and not the shell, so no verdict computed from it can be
    sound — `head/tail` scores the habit instead, from output loss, which holds on every machine."""
    assert "exit-masked" in audit.SESSION_ROWS
    assert "exit-masked" not in audit.EXPECTATIONS


def test_the_bundle_is_the_row_that_carries_the_expectation():
    assert audit.EXPECTATIONS["rg-replace-bundle"] == "zero"
    assert "rg-replace" not in audit.EXPECTATIONS, (
        "the parent row counts deliberate --replace too, so zero there is a verdict nobody can satisfy"
    )


def test_every_judged_row_is_a_row_that_gets_computed():
    """`EXPECTATIONS` judged `find-not-fd` while `rates()` computed `RATE_COLUMNS` plus two, and that
    row was in neither. `compare` read it as absent from both runs and skipped it as "a pattern added
    since this baseline was saved" — every time, silently, permanently. A judged row that is never
    computed is the same defect as a computed row that is never displayed."""
    computed = audit.rates([_call("ls")])
    assert not [tag for tag in audit.EXPECTATIONS if tag not in computed]


def test_a_reader_can_score_against_their_own_expectations(tmp_path, monkeypatch):
    """The shipped set is one author's reading of one `~/.agents/AGENTS.md` — `find-not-fd` is `down`
    because that file prefers `fd`. A reader whose instructions differ gets rows that are still true
    and a verdict scoring them against rules they never adopted, and cannot retune it without
    forking, because editing an installed skill is what `skill-authoring-taudelta` forbids."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    shipped, source = audit.load_expectations(None)
    assert shipped == audit.EXPECTATIONS
    assert "shipped" in source

    theirs = tmp_path / "expectations.json"
    theirs.write_text('{"chain": "down"}', encoding="utf-8")
    loaded, source = audit.load_expectations(theirs)
    assert loaded == {"chain": "down"}, "the file replaces the set rather than patching it"
    assert str(theirs) in source, "the verdict has to say which document it was scored against"

    # And the same file found by its documented location, with nothing passed.
    (tmp_path / "config" / "session-bash-audit").mkdir(parents=True)
    (tmp_path / "config" / "session-bash-audit" / "expectations.json").write_text('{"heredoc": "down"}')
    assert audit.load_expectations(None)[0] == {"heredoc": "down"}


def test_an_expectations_file_fails_loudly_rather_than_scoring_nothing(tmp_path):
    """A row nothing computes is the defect this script already carries a comment about: `find-not-fd`
    was judged and never computed, and `compare` skipped it silently every run for weeks."""
    bad_row = tmp_path / "row.json"
    bad_row.write_text('{"chian": "down"}', encoding="utf-8")
    with pytest.raises(SystemExit, match="no such row"):
        audit.load_expectations(bad_row)

    bad_verdict = tmp_path / "verdict.json"
    bad_verdict.write_text('{"chain": "sideways"}', encoding="utf-8")
    with pytest.raises(SystemExit, match="only down and zero"):
        audit.load_expectations(bad_verdict)

    with pytest.raises(SystemExit, match="no expectations file"):
        audit.load_expectations(tmp_path / "absent.json")


def test_the_replace_row_names_the_spelling_that_produced_it():
    """`-rn` loses line numbers and rewrites the matched text; `-ril` turns a case-insensitive
    file-list search into a case-sensitive line search. One count cannot say which is happening, and
    a lone `-r` is the deliberate extraction idiom — 13 of 86 hits over the 30 days to 2026-09-06,
    which is why the row cannot be scored as one number."""
    flags = audit.rg_replace_flags(
        [
            _call("rg -rn cd src"),
            _call("rg -ril todo ."),
            _call("rg -o -r '' 'v[0-9]+' notes.md"),
        ]
    )
    assert flags == {"-rn": 1, "-ril": 1, "-r": 1}


# --------------------------------------------------------------------------------------------
# `--session` is the mode a harvest runs, so a flag it accepts has to work there or refuse


def _transcript(tmp_path: Path, calls: list[tuple[str, str]]) -> Path:
    """A minimal transcript: one assistant message per (timestamp, command)."""
    path = tmp_path / "0f0e0d0c-1111-2222-3333-444455556666.jsonl"
    lines = [
        json.dumps(
            {
                "timestamp": stamp,
                "message": {
                    "model": "claude-opus-5",
                    "content": [{"type": "tool_use", "id": f"t{i}", "name": "Bash", "input": {"command": cmd}}],
                },
            }
        )
        for i, (stamp, cmd) in enumerate(calls)
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _run(monkeypatch, argv: list[str]) -> None:
    monkeypatch.setattr(sys, "argv", ["audit.py", *argv])
    audit.main()


def test_session_mode_honours_the_json_dump_it_used_to_swallow(monkeypatch, tmp_path):
    """`--session` returned before the tail of `main()`, so `argparse` accepted `--json`, the report
    printed, no file was written and nothing said so. Found 2026-09-06 by a harvest, whose adherence
    step is always a `--session` run — the machine-readable form was unavailable in exactly the mode
    that wanted it, and a caller after the tags had to re-derive them by hand.

    The dump is the `--until`-filtered set the report was about, not the whole transcript: a run
    measuring itself excludes its own sweep, and a JSON disagreeing with the rates beside it would
    be worse than none.
    """
    transcript = _transcript(
        tmp_path,
        [
            ("2026-09-06T10:00:00+03:00", "rg -n pattern src && git status"),
            ("2026-09-06T12:00:00+03:00", "python3 audit.py --session x"),
        ],
    )
    out = tmp_path / "calls.json"

    _run(monkeypatch, ["--session", str(transcript), "--until", "2026-09-06T11:00:00+03:00", "--json", str(out)])

    dumped = json.loads(out.read_text(encoding="utf-8"))
    assert [c["cmd"] for c in dumped] == ["rg -n pattern src && git status"]
    assert "chain2" in dumped[0]["tags"], "the tags are the reason a caller asks for the dump"


def test_save_baseline_in_session_mode_refuses_rather_than_being_skipped(monkeypatch, tmp_path, capsys):
    """The same early return also swallowed `--save-baseline`. Skipping it is right on the merits —
    one session's rates are not a corpus baseline — but silence made a flag that does nothing look
    like a flag that worked, which this corpus holds to be worse than an error."""
    transcript = _transcript(tmp_path, [("2026-09-06T10:00:00+03:00", "ls")])

    with pytest.raises(SystemExit) as refusal:
        _run(monkeypatch, ["--session", str(transcript), "--save-baseline", str(tmp_path / "b.json")])

    assert refusal.value.code == 2
    assert "not a baseline" in capsys.readouterr().err
    assert not (tmp_path / "b.json").exists()


# --------------------------------------------------------------------------------------------
# the parallel-session four
#
# `~/.agents/AGENTS.md` credits four rules with every survival on the one evening this machine's concurrency
# was measured, and none of them was in the table until 2026-09-10 — so "the rules are holding" was
# an assumption. Three became rows; the fourth is a sequencing question and deliberately did not.


def test_a_blanket_stage_is_tagged_and_a_named_path_is_not():
    """One working tree, several sessions: a parallel session's edit landing between your last
    `git status` and your commit ships under your message, and `status --short` beforehand reports
    the staged set rather than what changes while you read it."""
    assert "git-add-all" in _call("git add -A").tags
    assert "git-add-all" in _call("git add .").tags
    assert "git-add-all" in _call("git add --all").tags
    assert "git-add-all" in _call("git add -u").tags

    assert "git-add-all" not in _call("git add plans/2026-09-09-a.md").tags
    assert "git-add-all" not in _call("git add ./plans/a.md tests/unit/b.py").tags
    # A message naming the trap is not the trap — every row keyed on a command name is matched with
    # quoted spans blanked, and this row is no exception.
    assert "git-add-all" not in _call('git commit -m "stage by path, never git add -A"').tags


def test_an_undo_by_relative_ref_is_tagged_and_one_by_sha_is_not():
    """`HEAD~1` silently retargets when another session commits in the interval: it resolves to your
    commit and the reset discards theirs, with no error, because both readings are valid git."""
    assert "git-undo-relative" in _call("git reset --soft HEAD~1").tags
    assert "git-undo-relative" in _call("git reset --hard HEAD^").tags
    assert "git-undo-relative" in _call("git reset @~2").tags

    assert "git-undo-relative" not in _call("git reset --soft 4002efd").tags
    assert "git-undo-relative" not in _call("git reset --soft $(git rev-parse HEAD)").tags


def test_a_store_write_by_git_is_tagged_by_the_path_it_names():
    """`plans.py commit` builds the commit from HEAD plus the named paths through a private index.
    The row is separate from `git-C-mutating` because this was never really a cross-repo lapse —
    `plan-conveyor` sends every session to that directory, and until 2026-09-09 its command took one
    file, so the deviation bought one commit instead of N and was argued for in the open.

    Paths are built from the real `Path.home()` rather than written out, because the check is
    "directly under home" and a literal `/home/u/plans` passes on nobody's machine."""
    home = Path.home()
    assert "store-write-by-git" in _call(f"git -C {home}/plans commit -m 'x'").tags
    assert "store-write-by-git" in _call(f"git -C {home}/plans-sensitive add -- a.md").tags
    assert "store-write-by-git" in _call("git -C ~/plans rm -- b.md").tags
    # A bare push skips the scan `plans.py push` runs first: seven of these went uncounted 2026-11-25.
    assert "store-write-by-git" in _call("git -C ~/plans push").tags
    assert "store-write-by-git" in _call(f"git -C {home}/plans push origin main").tags

    # Read-only verbs are how a session inspects a store it must not write to, and are not the miss.
    assert "store-write-by-git" not in _call(f"git -C {home}/plans status --short").tags
    assert "store-write-by-git" not in _call(f"git -C {home}/plans log --oneline -3").tags
    # The reason "directly under home" is in the check rather than just the basename: this is an
    # ordinary repo that reads like a store, and tagging it would manufacture a violation out of a
    # name somebody chose.
    assert "store-write-by-git" not in _call(f"git -C {home}/projects/plans-viewer commit -m 'x'").tags


def test_a_store_declared_by_environment_is_recognised_wherever_it_sits(monkeypatch, tmp_path):
    """The default layout is a fallback, not the definition — `plan-conveyor` routes both tiers by
    config, and a store moved off home would otherwise be invisible to this row on the one machine
    where it matters."""
    moved = tmp_path / "elsewhere" / "planning-store"
    assert "store-write-by-git" not in _call(f"git -C {moved} commit -m 'x'").tags

    monkeypatch.setenv("PLANS_HOME", str(moved))
    assert "store-write-by-git" in _call(f"git -C {moved} commit -m 'x'").tags


def test_prose_that_closes_its_own_quote_is_tagged_in_both_shapes_it_failed_as():
    """Both real commands, 2026-09-09, three hours apart in two repos by two sessions that were not
    looking for it — and they came out opposite ways. The first landed a commit truncated
    mid-sentence, because the remainder held a `/` that zsh tried as a path. The second never ran at
    all, because the remainder held a `?` that zsh globbed and `nomatch` aborted on.

    So the failure is not "the commit lands truncated"; it is that the shell reinterprets the rest of
    your paragraph and what it does next depends on characters later in your own sentence."""
    landed = 'git commit -m "absorb\'s own report said "the removals" in the plural one line above/"'
    aborted = 'git commit -m "a prune deciding "still ours?" from the registry alone"'

    assert "cut-message" in _call(landed).tags
    assert "cut-message" in _call(aborted).tags


def test_a_correctly_quoted_message_is_not_tagged_however_long():
    """The row has to survive the shape this corpus writes every day: a multi-paragraph body, a
    pathspec after it, and an apostrophe in ordinary prose."""
    fine = 'git commit -m "subject\n\nA body that spans paragraphs and uses git\'s own name." -- a.md b.md'
    assert "cut-message" not in _call(fine).tags
    assert "cut-message" not in _call("git commit -m 'single quoted, with a \"quoted phrase\" inside'").tags
    # A pathspec that genuinely needs quoting opens its quote on whitespace, so it cannot look like a
    # quote the author wrote inside a sentence.
    assert "cut-message" not in _call('git commit -m "subject" -- "a path with spaces.md"').tags


def test_reading_the_ahead_range_before_a_push_has_no_row_and_that_is_deliberate():
    """The fourth rule of the group is a question about the order of two calls, and every predicate
    here judges one command with no memory of the last. A row matching the push alone would score
    every push a miss, including the careful ones — a verdict nobody can satisfy is one that gets
    ignored, which is why `grep-r-not-rg` has no expectation either."""
    assert not any("ahead" in name or "before-push" in name for name in audit.PATTERNS)
    assert "git push" not in str(audit.PATTERNS.get("git-add-all", ""))


def test_an_escaped_quote_inside_a_message_is_not_a_cut(monkeypatch):
    """A backslash escapes the delimiter inside a double-quoted argument, so `\\"` is a quote the
    author put in their prose rather than the end of the argument. The first version searched for
    the next delimiter and stopped there, so an ordinary message quoting a phrase with escapes read
    as cut. Caught on this row's own first corpus run, 2026-09-10: 30 hits over 14 days against
    plans documenting two, and the samples were correct commands."""
    escaped = 'git commit -m "plan-conveyor: the store tier holds \\"unscoped\\" plans and nothing else"'
    assert "cut-message" not in _call(escaped).tags

    # The single-quoted form has no escape at all, so its first quote really does close — the two
    # delimiters take opposite rules and conflating them is what the walk exists to avoid.
    assert "cut-message" in _call("git commit -m 'a phrase 'glued' to a word'").tags


def test_a_commit_named_inside_a_search_pattern_is_not_a_commit():
    """The row that keys on a command name has to be gated on shell structure, not on the raw text —
    the same one-directional bias every other name-keyed row here documents, landing on exactly the
    session that is working on the audit. This is the real command from the row's first corpus run:
    an `rg` over a transcript whose pattern quotes the very shape being counted."""
    searching = (
        'rg -n -o \'"timestamp":"[^"]+"|git commit -m "contributing: the deps|"type":"tool_result"\' '
        "/home/me/.claude/projects/-home-x/cabd6f16.jsonl"
    )
    assert "cut-message" not in _call(searching).tags


def test_the_commit_this_row_was_written_from_is_tagged():
    """The one that produced the finding, 2026-09-09, reduced to its shape: a phrase quoted inside a
    double-quoted message, with prose continuing after it. It landed as a commit whose message
    stopped at `said the`, and the shell then failed on the remainder."""
    real = 'git commit -m "absorb\'s own report said "the removals" in the plural one line above"'
    assert "cut-message" in _call(real).tags


# --------------------------------------------------------------------------------------------
# a compacted session is two sessions, and the window that separates them


def _transcript_with_decoys(tmp_path: Path, entries: list[dict[str, object]]) -> Path:
    """A transcript of whole entries, for a test about what marks a compaction rather than calls."""
    path = tmp_path / "1a1b1c1d-5555-6666-7777-888899990000.jsonl"
    path.write_text("\n".join(json.dumps(e) for e in entries) + "\n", encoding="utf-8")
    return path


CONTINUATION = "This session is being continued from a previous conversation that ran out of context."


def test_the_compaction_turn_is_found_by_its_flag_not_by_the_sentence_it_contains(tmp_path):
    """Measured 2026-09-18 on a real 10 MB transcript: grepping the continuation sentence returns
    three entries, and two are the session's own assistant turns quoting it while discussing this
    check; a second transcript matched once with no compaction in it at all. `isCompactSummary` is
    set by the harness on the entry it writes and appears nowhere else."""
    path = _transcript_with_decoys(
        tmp_path,
        [
            {
                "type": "user",
                "isCompactSummary": True,
                "timestamp": "2026-09-16T12:09:22.256Z",
                "message": {"role": "user", "content": CONTINUATION + " The summary below covers…"},
            },
            {  # the session talking about compaction — the false positive a text match cannot avoid
                "type": "assistant",
                "timestamp": "2026-09-16T13:00:00.000Z",
                "message": {"role": "assistant", "content": [{"type": "text", "text": f"I read {CONTINUATION!r}"}]},
            },
            {  # the sentence arriving as tool output, from a session reading another transcript
                "type": "user",
                "timestamp": "2026-09-16T14:00:00.000Z",
                "message": {"role": "user", "content": [{"type": "tool_result", "content": CONTINUATION}]},
            },
        ],
    )

    assert audit.compaction_instants(path) == ["2026-09-16T12:09:22.256Z"]


def test_a_transcript_with_no_compaction_reports_none_rather_than_failing(tmp_path):
    path = _transcript_with_decoys(
        tmp_path,
        [{"type": "assistant", "timestamp": "2026-09-16T09:00:00.000Z", "message": {"content": []}}],
    )

    assert audit.compaction_instants(path) == []


def test_a_window_is_two_flags_and_each_end_reports_what_it_removed(monkeypatch, tmp_path, capsys):
    """The plan this came from had to run the audit twice and subtract, which returns counts and
    leaves every other section describing the whole prefix."""
    transcript = _transcript(
        tmp_path,
        [
            ("2026-09-13T08:00:00+03:00", "cat notes.md | head -5"),
            ("2026-09-13T12:00:00+03:00", "git status && git log"),
            ("2026-09-13T20:00:00+03:00", "python3 audit.py --session x"),
        ],
    )

    _run(
        monkeypatch,
        [
            "--session",
            str(transcript),
            "--since",
            "2026-09-13T10:00:00+03:00",
            "--until",
            "2026-09-13T18:00:00+03:00",
            "--samples",
            "0",
        ],
    )
    out = capsys.readouterr().out

    assert "# this session: 1 Bash calls" in out
    assert "excluding 1 at or after 2026-09-13T18:00:00+03:00" in out
    assert "excluding 1 before 2026-09-13T10:00:00+03:00" in out
    assert "cat-view" in out, "every row prints, including the zeros"
    assert "  cat-view                     0" in out, "the early cat call is outside the window"


def test_a_window_whose_ends_cross_is_refused_rather_than_reported_empty(monkeypatch, tmp_path):
    """An empty corpus reads as a missing transcript, and that is what gets debugged."""
    transcript = _transcript(tmp_path, [("2026-09-13T08:00:00+03:00", "git status")])

    with pytest.raises(SystemExit):
        _run(
            monkeypatch,
            ["--session", str(transcript), "--since", "2026-09-13T12:00:00+03:00", "--until", "2026-09-13T09:00:00"],
        )


def test_an_unstamped_call_sits_in_no_span_rather_than_in_every_one():
    """`_before` keeps an unplaceable call at both ends, because dropping it biases the rate it is
    used to judge. A span is the opposite case: counting it on both sides of a compaction makes the
    halves sum to more than the session that contains them."""
    stamped_early = _call("git status")
    stamped_early.timestamp = "2026-09-16T09:00:00+03:00"
    stamped_late = _call("git log | head -3")
    stamped_late.timestamp = "2026-09-16T18:00:00+03:00"
    unstamped = _call("ls")
    unstamped.timestamp = ""

    spans, unplaced = audit._split_by_compaction(
        [stamped_early, unstamped, stamped_late], ["2026-09-16T12:00:00+03:00"]
    )

    assert [len(s) for s in spans] == [1, 1]
    assert unplaced == 1


def test_the_segment_rows_print_only_when_the_split_actually_separates_calls(capsys):
    """A compaction with every call on one side of it prints the same rows twice under two headings,
    which buries the case the whole check exists for."""
    one_side = []
    for n in range(3):
        call = _call("git status")
        call.timestamp = f"2026-09-16T1{n}:00:00+03:00"
        one_side.append(call)

    audit._print_compaction_segments(one_side, ["2026-09-16T08:00:00+03:00"])

    assert capsys.readouterr().out == ""


def test_the_halves_of_a_compacted_session_print_beside_the_whole(monkeypatch, tmp_path, capsys):
    """The shape the seven-day job needed: 67% chains before its continuation turn and 1% after, with
    the whole-session row describing neither half."""
    transcript = _transcript(
        tmp_path,
        [
            ("2026-09-16T09:00:00+03:00", "git status && git log"),
            ("2026-09-16T09:30:00+03:00", "cat notes.md | head -5"),
            ("2026-09-16T18:00:00+03:00", "git status"),
        ],
    )
    entries = [json.loads(line) for line in transcript.read_text(encoding="utf-8").splitlines()]
    entries.append(
        {
            "type": "user",
            "isCompactSummary": True,
            "timestamp": "2026-09-16T12:00:00+03:00",
            "message": {"role": "user", "content": CONTINUATION},
        }
    )
    transcript.write_text("\n".join(json.dumps(e) for e in entries) + "\n", encoding="utf-8")

    _run(monkeypatch, ["--session", str(transcript), "--samples", "0"])
    out = capsys.readouterr().out

    assert "== this session, 3 calls ==" in out
    assert "== compacted 1x, at 2026-09-16T12:00:00+03:00 ==" in out
    assert "== before the first continuation turn, 2 calls ==" in out
    assert "== after continuation turn 1, 1 calls ==" in out


def test_a_job_id_that_also_names_a_transcript_is_asked_about(tmp_path, monkeypatch, capsys):
    """A resumed job's record leads to the resumption; the file named by the id is its first run."""
    job_id = "21c18768-649d-4753-9dca-e23e5b9555d3"
    projects = tmp_path / ".claude" / "projects"
    later, own = projects / "repo" / "296b7b18.jsonl", projects / "repo" / f"{job_id}.jsonl"
    later.parent.mkdir(parents=True)
    later.write_text("", encoding="utf-8")
    state = tmp_path / ".claude" / "jobs" / job_id[:8] / "state.json"
    state.parent.mkdir(parents=True)
    state.write_text(json.dumps({"sessionId": job_id, "linkScanPath": str(later)}), encoding="utf-8")
    monkeypatch.setattr(audit.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(audit, "PROJECTS_DIR", projects)
    assert audit.load_session(job_id)[1] == later

    own.write_text("", encoding="utf-8")
    with pytest.raises(SystemExit, match="Say which") as refused:
        audit.load_session(job_id)
    assert str(own) in str(refused.value)
    assert str(later) in str(refused.value)
    assert audit.load_session(str(own))[1] == own
