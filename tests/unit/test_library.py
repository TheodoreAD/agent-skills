"""The research library's conventions in `research-library/scripts/library.py`.

Naming is a pure function and is tested as one. Everything else takes a fake git runner and a
temporary store, so **no test shells out and no test touches the real `$RESEARCH_HOME`** — asserted
by the autouse fixture below rather than intended, because a test that clones for real would be slow
and a test that writes into the real library would corrupt the thing it is checking.
"""

import argparse
import gzip
import http.client
import importlib.util
import io
import json
import sys
import tarfile
import threading
import time
import urllib.parse
import urllib.request
import zipfile
from datetime import date, timedelta
from pathlib import Path
from typing import Protocol, final

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "skills" / "research-library" / "scripts" / "library.py"


def _load():
    spec = importlib.util.spec_from_file_location("library_script", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


library = _load()


@pytest.fixture(autouse=True)
def _no_subprocess(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError(f"a test shelled out: {args!r} {kwargs!r}")

    monkeypatch.setattr(library.subprocess, "run", refuse)
    monkeypatch.setattr(library.urllib.request, "urlopen", refuse)


@pytest.fixture(autouse=True)
def _no_ambient_text_only(monkeypatch, tmp_path_factory):
    """`$RESEARCH_TEXT_ONLY` and a lens above the current directory both decide `add`'s default, so
    a machine or a project that sets one would otherwise quietly invert half the assertions below
    — and pass."""
    monkeypatch.delenv(library.TEXT_ONLY_ENV, raising=False)
    monkeypatch.chdir(tmp_path_factory.mktemp("cwd"))


@pytest.fixture(autouse=True)
def _own_youtube_queue(monkeypatch, tmp_path_factory):
    """The machine's YouTube queue stays untouched: a test waiting in it would wait for real, and a
    fake refusal would stop every session on the machine. Its own tests are in test_library_youtube."""
    folder = tmp_path_factory.mktemp("youtube")
    youtube = library.youtube_module()
    places = {"state_dir": folder / "state", "cache_dir": folder / "cache"}
    quiet = {"sleep": lambda _: None, "say": lambda _: None}
    monkeypatch.setattr(library, "youtube_gate", lambda: youtube.Gate(error=library.YouTubeStopped, **places, **quiet))


class FakeGit:
    """Canned git output, keyed by the start of the command line, longest match first."""

    def __init__(self, responses: dict[str, tuple[int, str, str]] | None = None):
        self.responses: dict[str, tuple[int, str, str]] = responses or {}
        self.calls: list[list[str]] = []

    def __call__(self, argv, cwd=None):
        args = [str(a) for a in argv]
        self.calls.append(args)
        line = " ".join(args)
        for key in sorted(self.responses, key=len, reverse=True):
            if key in line:
                code, out, err = self.responses[key]
                return library.Ran(tuple(args), code, out, err)
        return library.Ran(tuple(args), 0, "", "")


def make_store(tmp_path: Path) -> Path:
    for bucket in library.BUCKETS:
        (tmp_path / bucket).mkdir(parents=True)
    return tmp_path


def make_clone(store: Path, name: str, provenance: str | None = "url: u\nkind: repo-clone\nref: r\nfetched: f\n"):
    entry = store / "repos" / name
    (entry / ".git").mkdir(parents=True)
    if provenance is not None:
        (entry / "SOURCE.md").write_text(provenance, encoding="utf-8")
    return entry


# --------------------------------------------------------------------------------------------
# naming: the derivation the skill used to spell out in prose


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://github.com/encode/httpx", "github.com--encode--httpx"),
        ("https://github.com/encode/httpx.git", "github.com--encode--httpx"),
        ("https://github.com/encode/httpx/", "github.com--encode--httpx"),
        ("git@gitlab.gnome.org:GNOME/gnome-shell.git", "gitlab.gnome.org--GNOME--gnome-shell"),
        ("ssh://git@github.com/encode/httpx", "github.com--encode--httpx"),
        ("git+https://github.com/encode/httpx", "github.com--encode--httpx"),
        ("https://www.github.com/encode/httpx", "github.com--encode--httpx"),
        ("https://GitHub.com/encode/httpx", "github.com--encode--httpx"),
    ],
)
def test_every_spelling_of_a_remote_gives_one_name(url, expected):
    assert library.entry_name(url) == expected


def test_the_host_is_never_special_cased():
    """The convention's one absolute: same shape for every host. A self-hosted instance looks like
    the popular one and is not it, which is why the rule has no GitHub branch to get wrong."""
    assert library.entry_name("https://gitlab.gnome.org/GNOME/gnome-shell") == "gitlab.gnome.org--GNOME--gnome-shell"
    assert library.entry_name("https://codeberg.org/owner/repo") == "codeberg.org--owner--repo"


def test_a_nested_group_keeps_every_segment():
    """Dropping the middle of `group/sub/proj` collides two projects whose names match under
    different subgroups — a silent collision in a store nothing version-controls."""
    assert library.entry_name("https://gitlab.com/group/sub/proj") == "gitlab.com--group--sub--proj"


def test_case_below_the_host_is_preserved():
    """The store already holds `gitlab.gnome.org--GNOME--gnome-shell`, and every project `AGENTS.md`
    pointing at an entry names it exactly. Lowercasing would orphan those pointers."""
    assert library.entry_name("https://gitlab.gnome.org/GNOME/gnome-shell").endswith("--GNOME--gnome-shell")


@pytest.mark.parametrize("bad", ["", "   ", "not a url", "https://github.com", "ftp://host/owner/repo"])
def test_an_unreadable_url_is_an_error_not_a_guess(bad):
    with pytest.raises(library.LibraryError):
        library.entry_name(bad)


def test_the_name_can_be_read_from_a_clones_own_remote(tmp_path):
    git = FakeGit({"remote get-url origin": (0, "https://gitlab.gnome.org/GNOME/gnome-shell.git\n", "")})
    assert library.canonical_name(git, tmp_path) == "gitlab.gnome.org--GNOME--gnome-shell"


# --------------------------------------------------------------------------------------------
# add


def test_add_dry_run_writes_nothing_and_prints_both_halves(tmp_path, capsys):
    store = make_store(tmp_path)
    argv = ["add", "https://github.com/encode/httpx", "--root", str(store), "--dry-run"]
    args = library.build_parser().parse_args(argv)
    git = FakeGit()
    payload = library.cmd_add(args, git)
    out = capsys.readouterr().out
    assert git.calls == [], "a dry run must not run git at all"
    assert not (store / "repos" / "github.com--encode--httpx").exists()
    assert "git clone -c core.longpaths=true --depth 1" in out
    assert "kind: repo-clone" in payload["provenance"]


def test_add_clones_writes_provenance_and_records_the_real_ref(tmp_path):
    store = make_store(tmp_path)
    target = store / "repos" / "github.com--encode--httpx"

    git = FakeGit(
        {
            "remote get-url origin": (0, "https://github.com/encode/httpx\n", ""),
            "rev-parse --abbrev-ref HEAD": (0, "master\n", ""),
            "rev-parse --short HEAD": (0, "abc1234\n", ""),
        }
    )

    def fake_clone(argv, cwd=None):
        if argv[:2] == ["git", "clone"]:
            (target / ".git").mkdir(parents=True)
            return library.Ran(tuple(argv), 0, "", "")
        return git(argv, cwd)

    args = library.build_parser().parse_args(["add", "https://github.com/encode/httpx", "--root", str(store)])
    payload = library.cmd_add(args, fake_clone)
    written = (target / "SOURCE.md").read_text(encoding="utf-8")
    assert "url: https://github.com/encode/httpx" in written
    assert "ref: master@abc1234" in written
    assert payload["name"] == "github.com--encode--httpx"


def test_add_renames_to_the_name_the_remote_actually_resolves_to(tmp_path):
    """A renamed or transferred repo redirects silently, so the URL you were handed and the URL the
    clone ends up with can disagree — and the entry would carry a name nothing else agrees with."""
    store = make_store(tmp_path)
    typed = store / "repos" / "github.com--old--name"

    git = FakeGit({"remote get-url origin": (0, "https://github.com/new/name\n", "")})

    def fake_clone(argv, cwd=None):
        if argv[:2] == ["git", "clone"]:
            (typed / ".git").mkdir(parents=True)
            return library.Ran(tuple(argv), 0, "", "")
        return git(argv, cwd)

    args = library.build_parser().parse_args(["add", "https://github.com/old/name", "--root", str(store)])
    payload = library.cmd_add(args, fake_clone)
    assert payload["renamed_from"] == "github.com--old--name"
    assert (store / "repos" / "github.com--new--name" / "SOURCE.md").is_file()
    assert not typed.exists()


def test_add_refuses_an_entry_that_already_exists(tmp_path):
    store = make_store(tmp_path)
    make_clone(store, "github.com--encode--httpx")
    args = library.build_parser().parse_args(["add", "https://github.com/encode/httpx", "--root", str(store)])
    with pytest.raises(library.LibraryError, match="already exists"):
        library.cmd_add(args, FakeGit())


def test_add_of_a_repo_already_here_is_an_answer_not_an_error(tmp_path, capsys):
    """Agents add lists of repos in a loop; one entry an earlier session added broke three loops."""
    store = make_store(tmp_path)
    make_clone(store, "github.com--encode--httpx")
    git = FakeGit(
        {
            "remote get-url origin": (0, "https://github.com/encode/httpx.git\n", ""),
            "rev-parse --abbrev-ref HEAD": (0, "master\n", ""),
            "rev-parse --short HEAD": (0, "abc1234\n", ""),
        }
    )
    args = library.build_parser().parse_args(["add", "https://github.com/encode/httpx", "--root", str(store)])
    payload = library.cmd_add(args, git)
    assert payload["exists"] is True
    assert not any(call[:2] == ["git", "clone"] for call in git.calls)
    assert "already in the library" in capsys.readouterr().out


def test_add_falls_back_to_a_full_clone_on_a_dumb_http_host(tmp_path):
    """A plain web server serving git cannot clone shallow; the one way in is the whole history, and
    the entry has to say so or `update` asks for a shallow fetch it will refuse again."""
    store = make_store(tmp_path)
    target = store / "repos" / "git.example.org--git--tool"
    clones: list[list[str]] = []

    git = FakeGit(
        {
            "remote get-url origin": (0, "https://git.example.org/git/tool.git\n", ""),
            "rev-parse --abbrev-ref HEAD": (0, "master\n", ""),
            "rev-parse --short HEAD": (0, "abc1234\n", ""),
        }
    )

    def fake_clone(argv, cwd=None):
        if argv[:2] == ["git", "clone"]:
            clones.append(list(argv))
            if len(clones) == 1:
                return library.Ran(
                    tuple(argv), 128, "", "fatal: dumb http transport does not support shallow capabilities"
                )
            (target / ".git").mkdir(parents=True)
            return library.Ran(tuple(argv), 0, "", "")
        return git(argv, cwd)

    args = library.build_parser().parse_args(
        ["add", "https://git.example.org/git/tool.git", "--all-files", "--root", str(store)]
    )
    payload = library.cmd_add(args, fake_clone)
    assert len(clones) == 2
    assert "--depth" not in clones[1]
    assert "--filter=blob:none" not in clones[1]
    assert payload["dumb_http"] is True
    assert "depth: full" in (target / "SOURCE.md").read_text(encoding="utf-8")


def test_add_update_refreshes_a_repo_already_here(tmp_path, capsys):
    """ghq's `get -u`: a list of URLs brought current in one call, whether each is new or not."""
    store = make_store(tmp_path)
    entry = make_clone(store, "github.com--encode--httpx")
    git = FakeGit({"remote get-url origin": (0, "https://github.com/encode/httpx\n", "")})
    args = library.build_parser().parse_args(
        ["add", "https://github.com/encode/httpx", "--update", "--dry-run", "--root", str(store)]
    )
    payload = library.cmd_add(args, git)
    assert payload["exists"] is True
    assert payload["updated"]["entry"] == "repos/github.com--encode--httpx"
    assert not any(call[:2] == ["git", "clone"] for call in git.calls)
    assert entry.is_dir()
    assert "already in the library" not in capsys.readouterr().out  # the update line says it instead


def test_add_still_refuses_a_path_holding_another_repo(tmp_path):
    store = make_store(tmp_path)
    make_clone(store, "github.com--encode--httpx")
    git = FakeGit({"remote get-url origin": (0, "https://github.com/someone--else/fork\n", "")})
    args = library.build_parser().parse_args(["add", "https://github.com/encode/httpx", "--root", str(store)])
    with pytest.raises(library.LibraryError, match="already exists"):
        library.cmd_add(args, git)


def test_add_clones_with_long_paths_on(tmp_path, capsys):
    """Git for Windows refuses paths over 260 characters without `core.longpaths`. Measured
    2026-11-26 on `astral-sh/ruff`: the text-only sparse step exited 254 without it and 0 with it.
    `clone -c` puts it in the clone's own config, so the sparse step and later updates inherit it."""
    store = make_store(tmp_path)
    argv = ["add", "https://github.com/encode/httpx", "--root", str(store), "--dry-run"]
    payload = library.cmd_add(library.build_parser().parse_args(argv), FakeGit())
    capsys.readouterr()
    clone = payload["clone"]
    assert clone[:4] == ["git", "clone", "-c", "core.longpaths=true"]


def test_a_failed_checkout_removes_the_half_clone_it_left(tmp_path):
    """`git clone` keeps its directory when only the checkout fails, holding a `.git`, nothing
    checked out and no provenance file. Seen 2026-11-26 on `g-plane/pretty_yaml`, whose fixture
    names hold `"`, which Windows cannot store."""
    store = make_store(tmp_path)
    target = store / "repos" / "github.com--g-plane--pretty_yaml"
    err = "error: invalid path 'tests/a-\"b\".yaml'\nfatal: unable to checkout working tree\n"

    def failing_clone(argv, cwd=None):
        if argv[:2] != ["git", "clone"]:
            return library.Ran(tuple(argv), 1, "", "")
        (target / ".git" / "objects").mkdir(parents=True)
        pack = target / ".git" / "objects" / "pack.idx"
        pack.write_text("x", encoding="utf-8")
        pack.chmod(0o444)  # git's pack files are read-only, which is what stops a plain rmtree on Windows
        return library.Ran(tuple(argv), 128, "", err)

    args = library.build_parser().parse_args(["add", "https://github.com/g-plane/pretty_yaml", "--root", str(store)])
    with pytest.raises(library.LibraryError) as raised:
        library.cmd_add(args, failing_clone)
    assert not target.exists()
    assert "removed the partial clone" in str(raised.value)
    assert "no sparse pattern avoids it" in str(raised.value)


def test_a_failed_fetch_says_why_and_mentions_no_removal(tmp_path):
    store = make_store(tmp_path)
    git = FakeGit({"git clone": (128, "", "fatal: repository not found\n")})
    args = library.build_parser().parse_args(["add", "https://github.com/no/such", "--root", str(store)])
    with pytest.raises(library.LibraryError, match="repository not found") as raised:
        library.cmd_add(args, git)
    assert "removed" not in str(raised.value)
    assert "invalid path" not in str(raised.value)


def test_a_missing_library_is_an_error_rather_than_a_directory_this_script_creates(tmp_path):
    with pytest.raises(library.LibraryError, match="no research library"):
        library.store_root(str(tmp_path / "nope"))


# --------------------------------------------------------------------------------------------
# text-only clones
#
# The saving is 41% of the library's working-tree bytes and it is free by construction, which is the
# only reason it is safe to make a default: every format excluded is one ripgrep and grep already
# refuse to search. Verified end to end 2026-09-08 on `intellectronica/ruler` (97% binary), the same
# commit cloned both ways with the shipping pattern list: **257 searchable files in both trees, the
# identical set**, `grep -rIl ruler` returning 190 files in both, and one file removed — a 69 MB
# `.gif`. 141 MB became 3.0 MB, `.git` 70 MB became 644 KB.


def clone_into(target: Path, git: "FakeGit"):
    """A runner that materialises the clone the way a real `git clone` would."""

    def run(argv, cwd=None):
        if argv[:2] == ["git", "clone"]:
            (target / ".git").mkdir(parents=True)
            return library.Ran(tuple(argv), 0, "", "")
        return git(argv, cwd)

    return run


def test_no_document_format_is_excluded():
    """The line is document-versus-demo-asset, not greppable-versus-not: an agent reads a PDF
    natively. Measured 2026-09-08: 8 PDFs inside repo clones, 6.5 MB, 0.5% of the excluded weight —
    including a 4.8 MB `flameshot-documentation.pdf`, which is exactly the reference material this
    library exists to hold. Half a percent of the saving buys away the whole risk."""
    assert set(library.DOCUMENT_EXTENSIONS) & set(library.UNGREPPABLE_EXTENSIONS) == set()
    assert "pdf" in library.DOCUMENT_EXTENSIONS
    excluded = {p.removeprefix("!*.") for p in library.sparse_patterns()}
    assert excluded.isdisjoint(library.DOCUMENT_EXTENSIONS), "the patterns are what actually ships"


def test_svg_is_kept_and_svgz_is_not():
    """`.svg` is *text*, so a grep reads it and the NUL rule keeps it whatever anyone thinks of it
    as a demo asset. It is the tell that this list is a judgement about purpose constrained by a
    fact, rather than a fact on its own. `.svgz` is the gzipped one, and binary."""
    assert "svg" not in library.UNGREPPABLE_EXTENSIONS
    assert "svgz" in library.UNGREPPABLE_EXTENSIONS


def test_the_game_asset_formats_an_audit_found_leaking_are_excluded_and_xp_is_kept():
    """Audited 2026-11-25 over text-only clones of engine repos: about 70 MB of binaries the list did
    not name (bevy's `.ktx2`, ursina's `.blend1`, Defold's `.mobileprovision`...). REXPaint `.xp` is
    binary as well and kept by the user's decision, 2026-11-27: small, and the repos' code loads it."""
    excluded = {p.removeprefix("!*.") for p in library.sparse_patterns()}
    leaked = {"ktx2", "ktx", "dds", "blend", "blend1", "ogv", "pz", "pcx", "lbm", "wv", "xwd", "glb"}
    assert leaked | {"mobileprovision", "rgs", "dxt1"} <= excluded
    assert "xp" not in excluded


def test_the_patterns_are_non_cone_because_the_criterion_is_a_file_type():
    """Cone mode matches directories and cannot express this at all — the two are not alternatives.
    Git calls non-cone deprecated and schedules no removal (`Documentation/BreakingChanges.adoc`
    does not mention sparse-checkout); the fallback is writing `.git/info/sparse-checkout` directly,
    which is the same mechanism one layer down."""
    patterns = library.sparse_patterns()
    assert patterns[0] == "/*"
    assert all(p.startswith("!*.") for p in patterns[1:])


def test_add_is_text_only_by_default_and_ships_both_levers_together(tmp_path, capsys):
    """`--filter=blob:none` and `--sparse` are useless apart and transformative together. Probed
    2026-09-07 on the same commit three ways: the sparse set alone took the working tree from 72,960
    KB to 2,348 KB while `.git` stayed at 71,204 KB; adding the filter took `.git` to 644 KB,
    because blobs the sparse set never wants are never fetched. A clone carrying one without the
    other saves a fraction of what it looks like it saves."""
    store = make_store(tmp_path)
    argv = ["add", "https://github.com/encode/httpx", "--root", str(store), "--dry-run"]
    payload = library.cmd_add(library.build_parser().parse_args(argv), FakeGit())
    out = capsys.readouterr().out

    assert payload["text_only"] is True
    assert "--filter=blob:none" in out
    assert "--sparse " in out
    assert "sparse-checkout set --no-cone" in out
    assert "!*.png" in out
    assert "!*.pdf" not in out
    assert "text-only: yes" in payload["provenance"]


def test_all_files_opts_one_clone_out(tmp_path, capsys):
    store = make_store(tmp_path)
    argv = ["add", "https://github.com/encode/httpx", "--root", str(store), "--dry-run", "--all-files"]
    payload = library.cmd_add(library.build_parser().parse_args(argv), FakeGit())
    out = capsys.readouterr().out

    assert payload["text_only"] is False
    assert "--filter=blob:none" not in out
    assert "sparse-checkout" not in out
    assert "text-only" not in payload["provenance"]


def test_the_env_var_opts_a_whole_machine_out_and_a_flag_still_beats_it(tmp_path, monkeypatch, capsys):
    """Default-on because the library's purpose is text search and the excluded bytes are useless
    for it; the env var is how a machine that wants the old behaviour says so once rather than
    remembering a flag on every call."""
    store = make_store(tmp_path)
    base = ["add", "https://github.com/encode/httpx", "--root", str(store), "--dry-run"]

    monkeypatch.setenv(library.TEXT_ONLY_ENV, "0")
    assert library.cmd_add(library.build_parser().parse_args(base), FakeGit())["text_only"] is False
    assert library.cmd_add(library.build_parser().parse_args([*base, "--text-only"]), FakeGit())["text_only"] is True

    monkeypatch.setenv(library.TEXT_ONLY_ENV, "1")
    assert library.cmd_add(library.build_parser().parse_args(base), FakeGit())["text_only"] is True
    assert library.cmd_add(library.build_parser().parse_args([*base, "--all-files"]), FakeGit())["text_only"] is False
    capsys.readouterr()


def make_lens(checkout: str, name: str = "game") -> Path:
    """A project's lens in the current directory, asking for `checkout`."""
    folder = Path.cwd() / library.LENS_DIR
    folder.mkdir(exist_ok=True)
    path = folder / f"lens-{name}.toml"
    path.write_text(f'name = "{name}"\ncheckout = "{checkout}"\n', encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("asked", "text_only", "images_left_out"),
    [("text-only", True, True), ("images", True, False), ("all-files", False, False)],
    ids=["text-only", "images", "all-files"],
)
def test_add_keeps_what_the_projects_lens_asks(tmp_path, capsys, monkeypatch, asked, text_only, images_left_out):
    """A project that studies art says so once, in its lens, and every clone added from anywhere
    inside it keeps the files. The lens beats the machine's env var; a flag beats both."""
    store = make_store(tmp_path / "store")
    lens = make_lens(asked)
    deeper = Path.cwd() / "src"
    deeper.mkdir()
    monkeypatch.chdir(deeper)
    monkeypatch.setenv(library.TEXT_ONLY_ENV, "0" if text_only else "1")
    base = ["add", "https://github.com/encode/httpx", "--root", str(store), "--dry-run"]

    payload = library.cmd_add(library.build_parser().parse_args(base), FakeGit())

    assert (payload["checkout"], payload["text_only"]) == (asked, text_only)
    assert Path(payload["checkout_from"]) == lens.resolve()
    assert ("!*.png" in payload.get("sparse", [])) == (text_only and images_left_out)
    flagged = library.cmd_add(library.build_parser().parse_args([*base, "--text-only"]), FakeGit())
    assert flagged["checkout"] == "text-only"
    assert "checkout_from" not in flagged
    capsys.readouterr()


def test_of_two_lenses_in_a_project_the_one_that_keeps_most_wins():
    make_lens("images", "art")
    make_lens("all-files", "sound")
    make_lens("text-only", "code")
    assert library.project_checkout()[0] == "all-files"


def test_a_checkout_nobody_can_mean_is_refused(tmp_path, capsys):
    store = make_store(tmp_path)
    make_lens("everything")
    argv = ["add", "https://github.com/encode/httpx", "--root", str(store), "--dry-run"]
    with pytest.raises(library.LibraryError, match="say one of"):
        library.cmd_add(library.build_parser().parse_args(argv), FakeGit())
    capsys.readouterr()


@pytest.mark.parametrize(
    ("recorded", "asked", "widened"),
    [
        ("text-only: yes\n", "all-files", True),
        ("text-only: yes\n", "images", True),
        ("text-only: yes\nimages: yes\n", "text-only", False),
        ("", "images", False),
    ],
    ids=["to-all-files", "to-images", "never-narrowed", "has-it-all"],
)
def test_adding_a_clone_already_here_widens_it_to_what_the_project_asks(tmp_path, capsys, recorded, asked, widened):
    store = make_store(tmp_path / "store")
    entry = make_clone(
        store, "github.com--someone--oldgame", f"url: u\nkind: repo-clone\nref: r\nfetched: f\n{recorded}"
    )
    make_lens(asked)
    git = FakeGit({"remote get-url origin": (0, "https://github.com/someone/oldgame\n", "")})
    argv = ["add", "https://github.com/someone/oldgame", "--root", str(store)]

    payload = library.cmd_add(library.build_parser().parse_args(argv), git)

    assert ("widened" in payload) == widened
    assert any("sparse-checkout" in call for call in git.calls) == widened
    if widened:
        assert library.recorded_checkout(entry) == asked
    capsys.readouterr()


def test_mode_without_a_flag_takes_the_projects_lens_and_refuses_with_none(tmp_path, capsys):
    store = make_store(tmp_path / "store")
    entry = make_clone(store, "github.com--someone--oldgame", "url: u\nkind: repo-clone\ntext-only: yes\n")
    args = library.build_parser().parse_args(["mode", entry.name, "--root", str(store)])
    with pytest.raises(library.LibraryError, match="checkout"):
        library.cmd_mode(args, FakeGit())
    make_lens("all-files")
    git = FakeGit()
    library.cmd_mode(args, git)
    assert git.calls[0][3:5] == ["sparse-checkout", "disable"]
    assert library.recorded_checkout(entry) == "all-files"
    capsys.readouterr()


def test_the_two_flags_cannot_both_be_given(capsys):
    with pytest.raises(SystemExit):
        library.build_parser().parse_args(["add", "u", "--text-only", "--all-files"])
    capsys.readouterr()


def test_images_keeps_a_games_art_and_never_its_video_or_audio():
    """The user, 2026-12-09: "it might be useful to keep the sprites or image assets, but not
    videos or audio". Old games' own formats included: PCX and LBM art, Smacker and Bink video,
    Creative Voice and tracker music."""
    excluded = {p.removeprefix("!*.") for p in library.image_patterns()}
    for image in ("png", "bmp", "gif", "pcx", "tga", "jpg", "jpeg", "ico", "lbm", "webp"):
        assert image not in excluded, image
    for media in ("mp4", "avi", "mov", "mkv", "webm", "smk", "bik", "fli", "flc", "mpg"):
        assert media in excluded, media
    for audio in ("wav", "ogg", "mp3", "flac", "voc", "mid", "midi", "mod", "xm", "s3m", "it", "opus"):
        assert audio in excluded, audio
    assert {"zip", "exe", "ttf"} <= excluded, "everything else text-only leaves out stays out"
    assert {p.removeprefix("!*.") for p in library.sparse_patterns()} >= {"png", "smk", "voc"}


def test_add_images_is_a_text_only_clone_with_images_and_records_both(tmp_path, capsys):
    store = make_store(tmp_path)
    target = store / "repos" / "github.com--someone--oldgame"
    git = FakeGit({"remote get-url origin": (0, "https://github.com/someone/oldgame\n", "")})
    argv = ["add", "https://github.com/someone/oldgame", "--images", "--root", str(store)]
    payload = library.cmd_add(library.build_parser().parse_args(argv), clone_into(target, git))
    capsys.readouterr()
    sparse = next(call for call in git.calls if "sparse-checkout" in call)

    assert payload["text_only"] is True
    assert "!*.png" not in sparse
    assert "!*.wav" in sparse
    source = library.parse_provenance((target / "SOURCE.md").read_text(encoding="utf-8"))
    assert source["text-only"] == "yes"
    assert source["images"] == "yes"
    with pytest.raises(SystemExit):
        library.build_parser().parse_args(["add", "u", "--images", "--all-files"])
    capsys.readouterr()


@pytest.mark.parametrize(
    ("flag", "git_verb", "text_only", "images"),
    [("--images", "set", "yes", "yes"), ("--text-only", "set", "yes", None), ("--all-files", "disable", None, None)],
    ids=["to-images", "to-text-only", "to-all-files"],
)
def test_mode_switches_an_existing_clone_in_place_and_rewrites_its_record(
    tmp_path, capsys, flag, git_verb, text_only, images
):
    store = make_store(tmp_path)
    entry = make_clone(
        store, "github.com--someone--oldgame", "url: u\nkind: repo-clone\nref: r\nfetched: f\ntext-only: yes\n"
    )
    git = FakeGit()
    library.cmd_mode(library.build_parser().parse_args(["mode", entry.name, flag, "--root", str(store)]), git)
    capsys.readouterr()
    source = library.parse_provenance((entry / "SOURCE.md").read_text(encoding="utf-8"))

    assert git.calls[0][3:5] == ["sparse-checkout", git_verb]
    assert source.get("text-only") == text_only
    assert source.get("images") == images


def test_check_reports_an_images_record_the_sparse_list_does_not_match(tmp_path):
    store = make_store(tmp_path)
    entry = make_clone(
        store,
        "github.com--someone--oldgame",
        "url: u\nkind: repo-clone\nref: r\nfetched: f\ntext-only: yes\nimages: yes\n",
    )
    (entry / ".git" / "info").mkdir()
    (entry / ".git" / "info" / "sparse-checkout").write_text("\n".join(library.sparse_patterns()), encoding="utf-8")
    git = FakeGit({"config --get core.sparseCheckout": (0, "true\n", "")})
    findings = library._sparse_findings(git, entry)
    assert findings
    assert "records images" in findings[0]
    (entry / ".git" / "info" / "sparse-checkout").write_text("\n".join(library.image_patterns()), encoding="utf-8")
    assert library._sparse_findings(git, entry) == []


def test_add_records_text_only_so_a_later_grep_is_not_assumed_complete(tmp_path, capsys):
    store = make_store(tmp_path)
    target = store / "repos" / "github.com--encode--httpx"
    git = FakeGit(
        {
            "remote get-url origin": (0, "https://github.com/encode/httpx\n", ""),
            "rev-parse --abbrev-ref HEAD": (0, "main\n", ""),
            "rev-parse --short HEAD": (0, "abc1234\n", ""),
        }
    )
    argv = ["add", "https://github.com/encode/httpx", "--root", str(store)]
    library.cmd_add(library.build_parser().parse_args(argv), clone_into(target, git))
    capsys.readouterr()

    assert "text-only: yes" in (target / "SOURCE.md").read_text(encoding="utf-8")
    assert library.recorded_text_only(target)
    ran = [" ".join(call) for call in git.calls]
    assert any("sparse-checkout set --no-cone" in line for line in ran)


def test_a_failed_sparse_step_restores_the_full_checkout_rather_than_leaving_root_files(tmp_path, capsys):
    """The repair matters more than the exclusion. A `--sparse` clone starts with only its root
    files checked out, so a failed `sparse-checkout set` leaves an entry that is present, is a real
    git clone, passes every check this script makes, and holds almost none of the repo — the store's
    characteristic silent failure. The entry must end up complete and the run must end up loud."""
    store = make_store(tmp_path)
    target = store / "repos" / "github.com--encode--httpx"
    git = FakeGit(
        {
            "remote get-url origin": (0, "https://github.com/encode/httpx\n", ""),
            "sparse-checkout set": (128, "", "fatal: unable to write sparse-checkout file"),
            "sparse-checkout disable": (0, "", ""),
        }
    )
    argv = ["add", "https://github.com/encode/httpx", "--root", str(store)]

    with pytest.raises(library.LibraryError, match="restored to every file"):
        library.cmd_add(library.build_parser().parse_args(argv), clone_into(target, git))
    capsys.readouterr()

    written = (target / "SOURCE.md").read_text(encoding="utf-8")
    assert "text-only" not in written, "the entry must not claim a narrowing that did not happen"
    assert "url: https://github.com/encode/httpx" in written, "and it must still be a conformant entry"
    assert any("sparse-checkout disable" in " ".join(call) for call in git.calls)


def test_a_sparse_checkout_nothing_records_is_a_finding(tmp_path):
    """The direction that matters, and it is not this script's own doing that it catches: an entry
    narrowed by a hand-run path-based `sparse-checkout` reads to every later session as a whole
    repo, so a grep that finds nothing is taken as an answer rather than as a question about what
    was checked out."""
    store = make_store(tmp_path)
    entry = make_clone(store, "github.com--a--b")
    git = FakeGit(
        {
            "remote get-url origin": (0, "https://github.com/a/b\n", ""),
            "config --get core.sparseCheckout": (0, "true\n", ""),
            "symbolic-ref -q HEAD": (0, "refs/heads/main\n", ""),
        }
    )
    findings = library.check_entry(git, store, entry)["findings"]
    assert any("does not see the whole" in f for f in findings)


def test_an_entry_claiming_text_only_over_a_full_checkout_is_a_finding(tmp_path):
    store = make_store(tmp_path)
    entry = make_clone(
        store, "github.com--a--b", provenance="url: u\nkind: repo-clone\nref: r\nfetched: f\ntext-only: yes\n"
    )
    git = FakeGit(
        {
            "remote get-url origin": (0, "https://github.com/a/b\n", ""),
            "config --get core.sparseCheckout": (1, "", ""),
            "symbolic-ref -q HEAD": (0, "refs/heads/main\n", ""),
        }
    )
    findings = library.check_entry(git, store, entry)["findings"]
    assert any("core.sparseCheckout is not true" in f for f in findings)


def test_a_text_only_entry_that_matches_its_own_record_is_not_a_finding(tmp_path):
    store = make_store(tmp_path)
    entry = make_clone(
        store, "github.com--a--b", provenance="url: u\nkind: repo-clone\nref: r\nfetched: f\ntext-only: yes\n"
    )
    git = FakeGit(
        {
            "remote get-url origin": (0, "https://github.com/a/b\n", ""),
            "config --get core.sparseCheckout": (0, "true\n", ""),
            "config --get-all remote.origin.fetch": (0, "+refs/heads/main:refs/remotes/origin/main\n", ""),
            "symbolic-ref -q HEAD": (0, "refs/heads/main\n", ""),
        }
    )
    assert library.check_entry(git, store, entry)["findings"] == []


# --------------------------------------------------------------------------------------------
# check


def test_a_normal_shallow_clone_is_not_a_finding(tmp_path):
    """`git clone --depth 1` implies `--single-branch`, so a refspec naming one branch is what a
    correct entry looks like. A rule that flagged every non-wildcard refspec reported 49 of 52
    entries on the real library — every one of them cloned exactly as the skill instructs."""
    store = make_store(tmp_path)
    entry = make_clone(store, "github.com--astral-sh--uv")
    git = FakeGit(
        {
            "remote get-url origin": (0, "https://github.com/astral-sh/uv\n", ""),
            "config --get-all remote.origin.fetch": (0, "+refs/heads/main:refs/remotes/origin/main\n", ""),
            "symbolic-ref -q HEAD": (0, "refs/heads/main\n", ""),
        }
    )
    assert library.check_entry(git, store, entry)["findings"] == []


def test_a_clone_pinned_at_a_tag_is_the_documented_trap(tmp_path):
    """The failure it produces: `git fetch origin` re-fetches the same pinned ref forever, so a
    refresh reports up to date on an entry that is years stale."""
    store = make_store(tmp_path)
    entry = make_clone(store, "gitlab.gnome.org--GNOME--gnome-shell")
    git = FakeGit(
        {
            "remote get-url origin": (0, "https://gitlab.gnome.org/GNOME/gnome-shell\n", ""),
            "config --get-all remote.origin.fetch": (0, "+refs/heads/48.2:refs/remotes/origin/48.2\n", ""),
            "symbolic-ref -q HEAD": (1, "", ""),
        }
    )
    findings = library.check_entry(git, store, entry)["findings"]
    assert any("HEAD is detached" in f for f in findings)


def test_the_remote_default_branch_check_is_opt_in(tmp_path):
    store = make_store(tmp_path)
    entry = make_clone(store, "github.com--owner--repo")
    responses = {
        "remote get-url origin": (0, "https://github.com/owner/repo\n", ""),
        "config --get-all remote.origin.fetch": (0, "+refs/heads/old:refs/remotes/origin/old\n", ""),
        "symbolic-ref -q HEAD": (0, "refs/heads/old\n", ""),
        "ls-remote --symref origin HEAD": (0, "ref: refs/heads/main\tHEAD\n", ""),
    }
    local = FakeGit(responses)
    assert library.check_entry(local, store, entry)["findings"] == []
    assert not any("ls-remote" in " ".join(c) for c in local.calls), "the default check must stay offline"

    remote = FakeGit(responses)
    findings = library.check_entry(remote, store, entry, remote=True)["findings"]
    assert any("default branch is main" in f for f in findings)


def test_a_name_that_stopped_matching_its_own_remote_is_a_finding(tmp_path):
    store = make_store(tmp_path)
    entry = make_clone(store, "github.com--old--name")
    git = FakeGit(
        {
            "remote get-url origin": (0, "https://github.com/new/name\n", ""),
            "symbolic-ref -q HEAD": (0, "refs/heads/main\n", ""),
        }
    )
    findings = library.check_entry(git, store, entry)["findings"]
    assert any("should be github.com--new--name" in f for f in findings)


def test_a_clone_that_failed_partway_is_named_as_such(tmp_path):
    """The store's characteristic failure: an entry that is present, looks conformant from a
    listing, and is not a clone at all."""
    store = make_store(tmp_path)
    entry = store / "repos" / "github.com--owner--repo"
    entry.mkdir(parents=True)
    (entry / "SOURCE.md").write_text("url: u\nkind: repo-clone\nref: r\nfetched: f\n", encoding="utf-8")
    findings = library.check_entry(FakeGit(), store, entry)["findings"]
    assert any("not a git clone" in f for f in findings)


def test_provenance_is_checked_by_the_shape_each_bucket_uses(tmp_path):
    store = make_store(tmp_path)
    missing = make_clone(store, "github.com--a--b", provenance=None)
    assert any("no provenance file" in f for f in library.check_entry(FakeGit(), store, missing)["findings"])

    thin = make_clone(store, "github.com--c--d", provenance="url: u\nkind: repo-clone\n")
    assert any("missing: ref, fetched" in f for f in library.check_entry(FakeGit(), store, thin)["findings"])

    pdf = store / "docs" / "paper.pdf"
    pdf.write_bytes(b"%PDF")
    assert any("no provenance file" in f for f in library.check_entry(FakeGit(), store, pdf)["findings"])
    pdf.with_name("paper.pdf.source.md").write_text("url: u\nkind: site-mirror\nref: r\nfetched: f\n", encoding="utf-8")
    assert library.check_entry(FakeGit(), store, pdf)["findings"] == []


def test_a_kind_outside_the_stores_vocabulary_is_reported(tmp_path):
    """Found on the real library: three `docs/` entries carrying `reference-pdf` and
    `site-mirror (single PDF)`. Reported rather than silently accepted — the vocabulary belongs to
    the store's own README, and widening it is a decision, not a parser change."""
    store = make_store(tmp_path)
    entry = make_clone(store, "github.com--a--b", provenance="url: u\nkind: reference-pdf\nref: r\nfetched: f\n")
    findings = library.check_entry(FakeGit(), store, entry)["findings"]
    assert any("not one of" in f for f in findings)


def test_the_buckets_themselves_are_not_entries(tmp_path):
    store = make_store(tmp_path)
    make_clone(store, "github.com--a--b")
    (store / "README.md").write_text("the store's own readme\n", encoding="utf-8")
    entries = [p.name for p in library.iter_entries(store)]
    assert entries == ["github.com--a--b"]


def test_strict_turns_a_finding_into_a_non_zero_exit(tmp_path, capsys):
    store = make_store(tmp_path)
    make_clone(store, "github.com--a--b", provenance=None)
    assert library.main(["check", "--root", str(store)], FakeGit()) == 0
    assert library.main(["check", "--root", str(store), "--strict"], FakeGit()) == 1
    capsys.readouterr()


# --------------------------------------------------------------------------------------------
# size, and the clone lifecycle
#
# Every sequence here was measured on 2026-09-07 before it was code, and two of the measurements
# contradict what the obvious implementation would have done. Each test names which one it pins.


def fill(entry: Path, name: str, size: int) -> None:
    (entry / name).write_bytes(b"x" * size)


def test_reshallow_deletes_the_tags_and_that_is_the_step_that_reclaims_the_disk():
    """Measured on `encode/httpx`, `.git` in KB: fresh `--depth 1` is 2,492; deepened 400 commits
    and re-shallowed with `fetch --depth 1` + `reset --hard` it reports ONE commit again while the
    disk does not move; adding reflog expire, gc --prune, repack -a -d, prune and gc --aggressive
    reaches 4,852 and stops. Deepening brings the repo's tags, each pinning a deep commit, so every
    object below stays reachable. Delete them and the same clone lands at 2,472 — below where it
    started. The published sequence omits this step and reports success at 95% overhead.
    """
    git = FakeGit({"symbolic-ref": (0, "main\n", ""), " tag": (0, "0.1.0\n0.2.0\n", "")})
    steps = [" ".join(step[3:]) for step in library.reshallow(git, Path("/store/repos/x"))]

    assert steps[0] == "fetch --depth 1 origin main"
    assert "tag -d 0.1.0 0.2.0" in steps, "without this the other four reclaim nothing"
    assert steps.index("tag -d 0.1.0 0.2.0") < steps.index("gc --prune=now -q"), "delete before collecting"


def test_reshallow_on_a_clone_with_no_tags_skips_the_deletion():
    git = FakeGit({"symbolic-ref": (0, "main\n", ""), " tag": (0, "\n", "")})
    steps = [" ".join(step[3:]) for step in library.reshallow(git, Path("/store/repos/x"))]
    assert not any(s.startswith("tag -d") for s in steps)


def test_a_deep_clone_nobody_recorded_is_skipped_rather_than_truncated(tmp_path):
    """Confirmed 2026-09-07 in a real 71-entry library: exactly one entry was deep, it had been
    deepened on purpose to read a dependency's constraint history, and a loop refreshing every entry
    with `fetch --depth 1` would have destroyed that silently. Nothing distinguishes a deliberate
    deepening from an accident, and truncating is the answer that cannot be undone by reading."""
    store = make_store(tmp_path)
    entry = make_clone(store, "github.com--a--b")
    git = FakeGit({"rev-list --count HEAD": (0, "436\n", "")})

    steps, why = library.refresh_plan(git, entry)
    assert steps is None
    assert "skipped rather than truncated" in why


def test_a_recorded_depth_is_refreshed_without_re_shallowing(tmp_path):
    """And any value but `1` counts, including prose: the real library's one deep entry records a
    whole sentence in that field, because the store's convention asks for the divergence *and why*.
    A field that only accepted an integer would have read that as unrecorded and truncated it."""
    store = make_store(tmp_path)
    entry = make_clone(
        store,
        "github.com--a--b",
        provenance="url: u\nkind: repo-clone\nref: r\nfetched: f\ndepth: deepened to ~436 commits, not --depth 1\n",
    )
    git = FakeGit({"rev-list --count HEAD": (0, "436\n", "")})

    steps, why = library.refresh_plan(git, entry)
    assert steps is not None
    assert [" ".join(s[3:]) for s in steps] == ["fetch origin", "reset --hard FETCH_HEAD"]
    assert "not re-shallowed" in why


def test_an_ordinary_shallow_clone_is_re_shallowed(tmp_path):
    store = make_store(tmp_path)
    entry = make_clone(store, "github.com--a--b")
    git = FakeGit({"rev-list --count HEAD": (0, "1\n", ""), "symbolic-ref": (0, "main\n", "")})

    steps, why = library.refresh_plan(git, entry)
    assert steps is not None
    assert "re-shallowed" in why


def test_deepen_records_the_intent_so_the_next_update_cannot_undo_it(tmp_path, capsys):
    store = make_store(tmp_path)
    entry = make_clone(store, "github.com--a--b")
    args = library.build_parser().parse_args(["deepen", "github.com--a--b", "--root", str(store), "--depth", "500"])

    library.cmd_deepen(args, FakeGit({"rev-list --count HEAD": (0, "501\n", "")}))
    capsys.readouterr()
    assert "depth: 500" in (entry / "SOURCE.md").read_text(encoding="utf-8")
    assert library.recorded_depth(entry) == "500"


def test_a_recorded_depth_replaces_the_line_rather_than_appending_a_second(tmp_path):
    """The provenance file is hand-editable by design, so a second `depth:` line would be
    well-formed, ambiguous, and read by `parse_provenance` as whichever came last."""
    store = make_store(tmp_path)
    body = "url: u\nkind: repo-clone\nref: r\nfetched: f\ndepth: 50\n"
    entry = make_clone(store, "github.com--a--b", provenance=body)
    library.set_provenance_field(entry, "depth", "1")
    body = (entry / "SOURCE.md").read_text(encoding="utf-8")

    assert body.count("depth:") == 1
    assert "depth: 1" in body
    assert "note" not in body, "no field is invented on the way past"


def test_reshallow_refuses_a_detached_head_because_its_tags_may_be_the_point(tmp_path):
    """`check` already treats a detached HEAD as the pinned-at-a-tag signature. Deleting every tag
    there destroys the thing the clone exists to read."""
    store = make_store(tmp_path)
    make_clone(store, "github.com--a--b")
    args = library.build_parser().parse_args(["reshallow", "github.com--a--b", "--root", str(store)])
    git = FakeGit({"symbolic-ref": (1, "", "fatal: ref HEAD is not a symbolic ref")})

    with pytest.raises(library.LibraryError, match="detached HEAD"):
        library.cmd_reshallow(args, git)


def test_add_asks_before_cloning_every_file_of_a_repo_the_host_calls_large(tmp_path, capsys):
    """Exit 3, not a prompt: this runs inside an agent's Bash call, where an interactive prompt
    hangs with nothing to type into. `--yes` is the documented way past it."""
    store = make_store(tmp_path)
    big = FakeGit({"gh api": (0, f"{600 * 1024}\n", "")})
    argv = ["add", "https://github.com/nodejs/node", "--root", str(store), "--all-files"]

    assert library.main(argv, big) == library.NEEDS_DECISION
    assert "600 MB" in capsys.readouterr().err
    assert not (store / "repos" / "github.com--nodejs--node").exists()


def test_a_text_only_clone_is_not_gated_and_reports_its_real_size(tmp_path, capsys):
    """GitHub's figure is the packed whole history with every binary; a text-only depth-1 clone
    fetches almost none of it. Measured 2026-11-29: `CleverRaven/Cataclysm-DDA` reported 12,256 MB
    and took 143 MB text-only, and the gate had made a subagent skip it. So text-only clones without
    asking, and says afterwards what it cost."""
    store = make_store(tmp_path)
    target = store / "repos" / "github.com--CleverRaven--Cataclysm-DDA"
    git = FakeGit({"gh api": (0, f"{12_256 * 1024}\n", ""), "rev-parse --abbrev-ref HEAD": (0, "master\n", "")})

    def fake_clone(argv, cwd=None):
        if argv[:2] == ["git", "clone"]:
            (target / ".git").mkdir(parents=True)
            (target / "data.json").write_bytes(b"x" * (3 * library.MB))
            return library.Ran(tuple(argv), 0, "", "")
        return git(argv, cwd)

    argv = ["add", "https://github.com/CleverRaven/Cataclysm-DDA", "--root", str(store)]
    assert library.main(argv, fake_clone) == 0
    assert not any(call[:2] == ["gh", "api"] for call in git.calls), "a text-only add asks the host nothing"
    assert "(3.0 MB on disk, text-only)" in capsys.readouterr().out


def test_the_reported_size_is_a_trigger_and_the_warning_never_predicts_a_number(tmp_path, capsys):
    """Measured against five real entries at depth 1: on-disk cost ran 0.23x the reported size
    (`cpython`) to 1.32x (`Roo-Code`). A 5.7x spread and not an upper bound, so a warning quoting a
    predicted figure would have been wrong by 4x in the reassuring direction."""
    store = make_store(tmp_path)
    huge = FakeGit({"gh api": (0, "999999\n", "")})
    library.main(["add", "https://github.com/nodejs/node", "--root", str(store), "--all-files"], huge)
    err = capsys.readouterr().err
    assert "not a prediction" in err
    assert "0.2x and 1.3x" in err


def test_a_non_github_url_is_cloned_without_a_size_question(tmp_path):
    """The size probe is GitHub's API and nothing else. A host it cannot ask must not become a host
    it refuses to clone from."""
    assert library.reported_size_mb(FakeGit(), "https://gitlab.com/group/sub/proj") is None
    assert library.reported_size_mb(FakeGit({"gh api": (0, "1024\n", "")}), "https://github.com/a/b") == 1


def test_size_splits_the_git_directory_from_the_working_tree(tmp_path):
    """They have different remedies and the ratio says which applies: a big `.git` at one commit is
    large blobs, a big tree at one commit is vendored directories. Measured on the worst real entry —
    940 MB at ONE commit, 675 MB of it a single vendored `deps/`."""
    store = make_store(tmp_path)
    entry = make_clone(store, "github.com--a--b")
    fill(entry, "vendored.bin", 4 * library.MB)
    fill(entry / ".git", "pack", 1 * library.MB)

    row = library.entry_size(FakeGit({"rev-list --count HEAD": (0, "1\n", "")}), store, entry)
    assert library.mb(row.total) == 5
    assert library.mb(row.git) == 1
    assert library.mb(row.worktree) == 4
    assert not row.deepened


def test_size_reports_only_what_is_at_or_above_the_minimum(tmp_path, capsys):
    store = make_store(tmp_path)
    fill(make_clone(store, "github.com--big--one"), "blob", 3 * library.MB)
    fill(make_clone(store, "github.com--small--one"), "blob", 1)
    args = library.build_parser().parse_args(["size", "--root", str(store), "--min", "2"])

    payload = library.cmd_size(args, FakeGit({"rev-list --count HEAD": (0, "1\n", "")}))
    out = capsys.readouterr().out
    assert [row["entry"] for row in payload["over_min"]] == ["repos/github.com--big--one"]
    assert "github.com--small--one" not in out
    assert "2 entries" in out, "the total still counts everything"


def test_ungreppable_is_measured_by_content_and_never_by_extension(tmp_path):
    """Deliberately a different rule from the exclusion patterns, so the report can contradict them.

    Extensions are what an exclusion can express; content is what is there. Measured 2026-09-08 over
    the real library: 620 files and 16 MB carry no extension at all and are binary — 1.25% of the
    ungreppable weight, which no pattern can reach. Small enough to be the answer rather than a
    reason for a second, size-based filter, and visible only because this measure ignores the list.
    """
    store = make_store(tmp_path)
    entry = make_clone(store, "github.com--a--b")
    (entry / "notes.md").write_bytes(b"plain text, greppable\n" * 100)
    (entry / "photo.png").write_bytes(b"this png is somehow pure text\n" * 100)
    (entry / "a.out").write_bytes(b"\x7fELF\x00" + b"x" * 4096)
    (entry / ".git" / "pack").write_bytes(b"\x00" * (2 * library.MB))

    dark = library.ungreppable_bytes(entry)
    assert dark == (entry / "a.out").stat().st_size, "extensionless binary counts, text-in-a-png does not"


def test_size_leaves_the_ungreppable_column_out_unless_it_is_asked_for(tmp_path, capsys):
    """It reads every file in the store — 184,279 files in 2.9s warm on a 3 GB library, measured
    2026-09-08 — which is cheap enough to offer and not cheap enough to always charge for."""
    store = make_store(tmp_path)
    entry = make_clone(store, "github.com--a--b")
    fill(entry, "blob.png", 3 * library.MB)
    git = FakeGit({"rev-list --count HEAD": (0, "1\n", "")})

    plain = library.cmd_size(library.build_parser().parse_args(["size", "--root", str(store), "--min", "0"]), git)
    assert "ungreppable_mb" not in plain
    assert "ungreppable_mb" not in plain["over_min"][0]

    argv = ["size", "--root", str(store), "--min", "0", "--ungreppable"]
    measured = library.cmd_size(library.build_parser().parse_args(argv), git)
    assert measured["over_min"][0]["ungreppable_mb"] == 0, "a file of `x` bytes is greppable whatever it is called"
    capsys.readouterr()


def test_the_ungreppable_share_is_taken_against_the_working_trees(tmp_path, capsys):
    """`.git` is ungreppable in its entirety and is outside the numerator by design, so dividing by
    a store total that includes it would report the saving as smaller than it is."""
    store = make_store(tmp_path)
    entry = make_clone(store, "github.com--a--b")
    (entry / "asset.png").write_bytes(b"\x00" * (3 * library.MB))
    fill(entry / ".git", "pack", 9 * library.MB)
    argv = ["size", "--root", str(store), "--min", "0", "--ungreppable"]

    library.cmd_size(library.build_parser().parse_args(argv), FakeGit({"rev-list --count HEAD": (0, "1\n", "")}))
    out = capsys.readouterr().out
    assert "3 MB of 3 MB of working tree (100%)" in out


def test_tree_size_does_not_follow_a_symlink_out_of_the_store(tmp_path):
    """A library entry linking somewhere else would otherwise bill that directory to the store, and
    a link into a parent would recurse."""
    store = make_store(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "huge").write_bytes(b"x" * (2 * library.MB))
    entry = make_clone(store, "github.com--a--b")
    try:
        (entry / "link").symlink_to(outside)
    except OSError as exc:  # Windows without developer mode refuses to create one at all
        pytest.skip(f"this runner cannot create a symlink: {exc}")

    assert library.mb(library.tree_size(entry)) == 0


# --------------------------------------------------------------------------------------------
# sources with no git: unpack and svn
#
# Both were one-off scripts first, on 2026-11-26: Tales of Maj'Eyal's release tarball, whose Lua sits
# in `.team` zips inside it, and Liberal Crime Squad's Subversion trunk on SourceForge, mirrored over
# HTTP with no svn client. These tests build both shapes in memory; nothing is downloaded.

TEXT = b"print('hello')\n"
BINARY = b"\x89PNG\r\n\x1a\n\x00\x00binary"


def zip_bytes(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def write_tarball(path: Path, files: dict[str, bytes]) -> Path:
    with tarfile.open(path, "w:gz") as archive:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return path


def unpack_args(store: Path, archive: Path, *extra: str):
    argv = ["unpack", str(archive), "--name", "example.org--game-1.0", "--url", "https://example.org/game-1.0.tar.gz"]
    return library.build_parser().parse_args([*argv, "--ref", "1.0", "--root", str(store), *extra])


def test_unpack_keeps_text_opens_nested_archives_and_records_it(tmp_path, capsys):
    """The inner layer is the point: unpacking only the outer one would have kept almost none of
    ToME's Lua, which ships as `.team` zips."""
    store = make_store(tmp_path)
    archive = write_tarball(
        tmp_path / "game-1.0.tar.gz",
        {
            "game-1.0/README": b"read me\n",
            "game-1.0/art/logo.png": BINARY,
            "game-1.0/manual.pdf": b"%PDF-1.4\x00binary but a document",
            "game-1.0/modules/core.team": zip_bytes({"data/ai.lua": TEXT, "data/sprite.png": BINARY}),
        },
    )
    payload = library.cmd_unpack(unpack_args(store, archive), FakeGit())
    capsys.readouterr()
    entry = store / "docs" / "example.org--game-1.0"

    assert (entry / "README").is_file(), "the single wrapper directory is hoisted away"
    assert (entry / "modules" / "core.team.d" / "data" / "ai.lua").read_bytes() == TEXT
    assert (entry / "manual.pdf").is_file(), "documents are kept although a grep calls them binary"
    assert not (entry / "art" / "logo.png").exists()
    assert not (entry / "modules" / "core.team.d" / "data" / "sprite.png").exists()
    assert payload["archives_opened"] == 1
    source = (entry / "SOURCE.md").read_text(encoding="utf-8")
    assert "kind: source-snapshot" in source
    assert "ref: 1.0" in source
    assert "text-only: yes" in source
    assert library.check_entry(FakeGit(), store, entry)["findings"] == []


def test_unpack_skip_leaves_out_paths_containing_the_text(tmp_path, capsys):
    store = make_store(tmp_path)
    archive = write_tarball(tmp_path / "g.tar.gz", {"g/a-gfx.team": zip_bytes({"x.lua": TEXT}), "g/b.lua": TEXT})
    library.cmd_unpack(unpack_args(store, archive, "--skip=-gfx.team"), FakeGit())
    capsys.readouterr()
    entry = store / "docs" / "example.org--game-1.0"
    assert (entry / "b.lua").is_file()
    assert not (entry / "a-gfx.team.d").exists()


def test_unpack_refuses_a_member_that_would_land_outside_the_entry(tmp_path, capsys):
    store = make_store(tmp_path)
    archive = write_tarball(tmp_path / "evil.tar.gz", {"../escape.txt": TEXT, "ok.txt": TEXT})
    payload = library.cmd_unpack(unpack_args(store, archive), FakeGit())
    capsys.readouterr()
    assert not (tmp_path / "docs" / "escape.txt").exists()
    assert not (store / "escape.txt").exists()
    assert any("outside the entry" in line for line in payload["failed"])


def test_unpack_refuses_an_existing_entry_and_a_non_archive(tmp_path):
    store = make_store(tmp_path)
    junk = tmp_path / "not-an-archive.tar.gz"
    junk.write_bytes(b"plain text, not an archive")
    with pytest.raises(library.LibraryError):
        library.cmd_unpack(unpack_args(store, junk), FakeGit())
    assert not (store / "docs" / "example.org--game-1.0").exists(), "a failed unpack leaves nothing"

    (store / "docs" / "example.org--game-1.0").mkdir()
    archive = write_tarball(tmp_path / "g.tar.gz", {"a.txt": TEXT})
    with pytest.raises(library.LibraryError, match="already exists"):
        library.cmd_unpack(unpack_args(store, archive), FakeGit())


def test_unpack_dry_run_writes_nothing(tmp_path, capsys):
    store = make_store(tmp_path)
    archive = write_tarball(tmp_path / "g.tar.gz", {"g/a.txt": TEXT, "g/b.png": BINARY})
    payload = library.cmd_unpack(unpack_args(store, archive, "--dry-run"), FakeGit())
    capsys.readouterr()
    assert payload["outer_layer"]["kept"] == 1
    assert payload["outer_layer"]["skipped"] == 1
    assert not (store / "docs" / "example.org--game-1.0").exists()


def svn_index(revision: int, *names: str) -> bytes:
    """mod_dav_svn's plain index, the shape SourceForge served."""
    items = "".join(f'<li><a href="{name}">{name}</a></li>\n' for name in ("../", *names))
    return f"<html><head><title>repo - Revision {revision}: /trunk</title></head><body><ul>{items}</ul>".encode()


class FakeSvn:
    def __init__(self, pages: dict[str, bytes], flaky: set[str] | None = None):
        self.pages: dict[str, bytes] = pages
        self.flaky: set[str] = flaky or set()
        self.calls: list[str] = []

    def __call__(self, url: str) -> bytes:
        self.calls.append(url)
        if url in self.flaky:
            raise TimeoutError("timed out")
        return self.pages[url]


BASE = "https://svn.example.org/p/game/code/trunk/"


def svn_pages(revision: int = 864) -> dict[str, bytes]:
    return {
        BASE: svn_index(revision, "src/", "README.txt", "icon.png"),
        BASE + "src/": svn_index(revision, "main.cpp", "blob.dat"),
        BASE + "README.txt": b"readme\n",
        BASE + "src/main.cpp": b"int main() {}\n",
        BASE + "src/blob.dat": b"\x00\x01binary",
    }


def svn_args(store: Path, *extra: str):
    return library.build_parser().parse_args(["svn", BASE, "--root", str(store), *extra])


def test_svn_mirrors_text_names_the_entry_by_revision_and_never_fetches_an_image(tmp_path, capsys):
    store = make_store(tmp_path)
    fetch = FakeSvn(svn_pages())
    payload = library.cmd_svn(svn_args(store), FakeGit(), fetch=fetch)
    capsys.readouterr()
    entry = store / "docs" / "svn.example.org--p--game--code--trunk-r864"

    assert payload["name"] == entry.name
    assert (entry / "README.txt").read_bytes() == b"readme\n"
    assert (entry / "src" / "main.cpp").is_file()
    assert not (entry / "src" / "blob.dat").exists(), "binary by content is dropped after the fetch"
    assert BASE + "icon.png" not in fetch.calls, "binary by extension is never fetched"
    source = (entry / "SOURCE.md").read_text(encoding="utf-8")
    assert "kind: source-snapshot" in source
    assert "ref: r864" in source
    assert library.check_entry(FakeGit(), store, entry)["findings"] == []


def test_svn_records_its_failures_and_resume_fetches_only_what_is_missing(tmp_path, capsys):
    """SourceForge dropped connections partway through on 2026-11-26. The entry keeps what arrived,
    says so, and a resumed run asks only for the rest."""
    store = make_store(tmp_path)
    with pytest.raises(library.LibraryError, match="--resume"):
        library.cmd_svn(svn_args(store), FakeGit(), fetch=FakeSvn(svn_pages(), flaky={BASE + "src/main.cpp"}))
    entry = store / "docs" / "svn.example.org--p--game--code--trunk-r864"
    assert (entry / "README.txt").is_file()
    assert (entry / "SOURCE.md").is_file()

    with pytest.raises(library.LibraryError, match="already exists"):
        library.cmd_svn(svn_args(store), FakeGit(), fetch=FakeSvn(svn_pages()))

    again = FakeSvn(svn_pages())
    payload = library.cmd_svn(svn_args(store, "--resume"), FakeGit(), fetch=again)
    capsys.readouterr()
    assert (entry / "src" / "main.cpp").is_file()
    assert BASE + "README.txt" not in again.calls
    assert payload["failed"] == []


def test_svn_notes_a_tree_that_moved_during_the_walk(tmp_path, capsys):
    store = make_store(tmp_path)
    pages = svn_pages(864)
    walk = iter([pages[BASE], pages[BASE], svn_index(865, "src/", "README.txt", "icon.png")])

    def fetch(url: str) -> bytes:
        return next(walk) if url == BASE else pages[url]

    library.cmd_svn(svn_args(store), FakeGit(), fetch=fetch)
    capsys.readouterr()
    source = (store / "docs" / "svn.example.org--p--game--code--trunk-r864" / "SOURCE.md").read_text(encoding="utf-8")
    assert "moved from r864 to r865" in source


ARTICLE_HTML = (
    "<html><head><title>t</title><script>var x = 1;</script></head><body>"
    "<nav>Home | About</nav><h2>Points of interest</h2><p>Ținte &amp; „ghilimele” →</p>"
    "<ul><li>first</li><li>second</li></ul><img src='a.png' alt='the map screen'>"
    "<footer>© site</footer></body></html>"
)


def test_page_text_skips_navigation_by_role_and_survives_unclosed_items():
    """docs.python.org builds its menu as `<div role="navigation">` with `<li>` items followed by
    indentation, and real pages leave `</li>` out. Measured 2026-11-29 on the Unicode HOWTO: the
    first version kept the menu and put every `- ` on a line of its own."""
    html = (
        '<div role="navigation"><ul><li>\n  <a>index</a><li><a>modules</a></ul><div>inner</div></div>'
        "<div><h1>Unicode HOWTO</h1><ul><li>\n   <a>first</a><li><a>second</a></ul><p>after</p></div>"
    )
    text = library.page_text(html)
    assert "index" not in text
    assert "modules" not in text
    assert "inner" not in text
    assert "# Unicode HOWTO" in text
    assert "- first" in text
    assert "- second" in text
    assert "after" in text, "an unclosed <li> must not swallow the rest of the page"


def page_args(store: Path, url: str, *extra: str) -> argparse.Namespace:
    return library.build_parser().parse_args(["page", url, "--root", str(store), *extra])


def test_page_keeps_the_html_and_its_text_and_writes_the_provenance(tmp_path, capsys):
    """One page, three files, one call: the 2026-11-29 subagent wrote a fetcher for eleven pages
    and a separate `provenance` call for each. Script, nav and footer are not text a reader wants;
    headings keep their level, list items their marker, and an image its alt text for a grep."""
    store = make_store(tmp_path)
    url = "https://www.gridsagegames.com/blog/2021/05/points-of-interest/"
    payload = library.cmd_page(page_args(store, url), FakeGit(), fetch=lambda _: ARTICLE_HTML.encode())
    capsys.readouterr()
    entry = store / "pages" / "www.gridsagegames.com--points-of-interest"

    assert payload["name"] == entry.name
    assert (entry / "page.html").read_text(encoding="utf-8") == ARTICLE_HTML
    text = (entry / "page.txt").read_text(encoding="utf-8")
    assert "## Points of interest" in text
    assert "Ținte & „ghilimele” →" in text
    assert "- first" in text
    assert "[image: the map screen]" in text
    assert "var x" not in text
    assert "Home | About" not in text
    assert "© site" not in text
    source = (entry / "SOURCE.md").read_text(encoding="utf-8")
    assert f"url: {url}" in source
    assert "kind: site-mirror" in source
    assert library.check_entry(FakeGit(), store, entry)["findings"] == []


def test_page_keeps_mediawiki_raw_wikitext_as_served(tmp_path, capsys):
    """`action=raw` is the page's own wikitext, cleaner than anything scraped from the render, so it
    is detected from the URL and kept unparsed, and the entry is named for its title."""
    store = make_store(tmp_path)
    url = "https://wiki.cavesofqud.com/index.php?title=Options&action=raw"
    wikitext = "== Display ==\n* '''Fullscreen''' <ref>x</ref>\n"
    library.cmd_page(page_args(store, url), FakeGit(), fetch=lambda _: wikitext.encode())
    capsys.readouterr()
    entry = store / "pages" / "wiki.cavesofqud.com--Options"

    assert (entry / "page.txt").read_text(encoding="utf-8") == wikitext
    assert not (entry / "page.html").exists()


def test_page_sends_the_librarys_own_user_agent_never_a_browsers():
    """The ad-hoc script impersonated Chrome. An automated client says what it is; a site that
    refuses one is a site to fetch another way, as browser_download.py exists to."""
    seen: dict[str, str] = {}

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *exc: object) -> None:
            return None

        def read(self) -> bytes:
            return b"ok"

    def opener(request: urllib.request.Request, timeout: float) -> Response:
        seen["ua"] = str(request.get_header("User-agent"))
        return Response()

    assert library.LiveFetcher(opener=opener)("https://example.org/a") == b"ok"
    assert seen["ua"] == library.USER_AGENT
    assert "Mozilla" not in seen["ua"]
    # The header goes to every site fetched, so it names the tool and nobody's account (2026-12-09).
    assert "github" not in seen["ua"].lower()
    assert "http" not in seen["ua"].lower()


class CannedResponse:
    """What `urlopen` returns, with the headers a test chooses."""

    def __init__(self, body: bytes, headers: dict[str, str] | None = None, url: str = "https://example.org/a"):
        self.body: bytes = body
        self.headers: dict[str, str] = headers or {}
        self.url: str = url
        self.status: int = 200

    def __enter__(self):
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def read(self) -> bytes:
        return self.body

    def geturl(self) -> str:
        return self.url


def test_a_gzipped_body_is_undone_for_a_page_whether_or_not_a_header_says_so():
    """The Wayback Machine's `id_` snapshots arrived gzipped with nothing asked and nothing declared
    (2026-12-09); read as UTF-8 they were noise. A file kept for its bytes is never touched."""
    page = "<p>Ținte</p>".encode()
    packed = gzip.compress(page)
    undeclared = library.LiveFetcher(opener=lambda request, timeout: CannedResponse(packed))
    declared = library.LiveFetcher(opener=lambda request, timeout: CannedResponse(packed, {"Content-Encoding": "gzip"}))

    assert undeclared.get("https://example.org/a").text == "<p>Ținte</p>"
    assert declared.get("https://example.org/a").text == "<p>Ținte</p>"
    assert undeclared("https://example.org/a.gz") == packed, "an asset's bytes stay as sent"


@pytest.mark.parametrize(
    ("body", "content_type", "expected"),
    [
        ("Ținte".encode(), "text/html; charset=utf-8", "Ținte"),
        ("café".encode("latin-1"), "text/html; charset=ISO-8859-1", "café"),
        (b'<meta charset="windows-1252"><p>caf\xe9</p>', "text/html", '<meta charset="windows-1252"><p>café</p>'),
        (b"<p>caf\xe9</p>", "text/html; charset=no-such-codec", "<p>caf�</p>"),
    ],
    ids=["header-utf8", "header-latin1", "meta-charset", "unknown-charset-falls-back"],
)
def test_page_text_is_decoded_by_the_charset_the_response_names(body, content_type, expected):
    assert library.Fetched("u", 200, body, content_type).text == expected


FIXTURES = REPO_ROOT / "tests" / "fixtures" / "research-library"


class FakeWeb:
    """Canned answers keyed by a substring of the URL, first match wins; anything else is a 404.
    A `(status, body)` answer stands for an HTTP error with that body, as a challenge page is."""

    def __init__(self, routes: dict[str, bytes | tuple[int, bytes]]):
        self.routes: dict[str, bytes | tuple[int, bytes]] = routes
        self.calls: list[str] = []

    def __call__(self, url: str):
        self.calls.append(url)
        for key, answer in self.routes.items():
            if key in url:
                if isinstance(answer, tuple):
                    return library.Fetched(url, answer[0], answer[1], "text/html; charset=utf-8")
                return library.Fetched(url, 200, answer, "text/html; charset=utf-8")
        return library.Fetched(url, 404, b"", "text/html")


def test_a_fandom_page_goes_through_its_parse_api_and_keeps_wikitext_and_revision(tmp_path, capsys):
    """2026-12-09: Fandom answered `/wiki/Guts` with a 403 Cloudflare challenge and the parse API
    with a 200. The API is asked first, so the HTML route is never tried for a known wiki host."""
    store = make_store(tmp_path)
    url = "https://drifters.fandom.com/wiki/Captain"
    web = FakeWeb({"/api.php?action=parse": (FIXTURES / "mediawiki-parse.json").read_bytes()})
    payload = library.cmd_page(page_args(store, url), FakeGit(), fetch=web)
    capsys.readouterr()
    entry = store / "pages" / "drifters.fandom.com--Captain"

    assert web.calls[0].startswith("https://drifters.fandom.com/api.php?action=parse&page=Captain&redirects=1")
    assert len(web.calls) == 1, "no siteinfo probe for a known host, and no HTML fetch after a parse"
    assert payload["via"].startswith("MediaWiki parse API")
    assert (entry / "page.wiki").read_text(encoding="utf-8").startswith("{{Infobox character")
    html = (entry / "page.html").read_text(encoding="utf-8")
    assert "<title>Drifter Captain</title>" in html
    assert 'href="https://drifters.fandom.com/wiki/Drifter_Captain"' in html, "the redirect's target"
    assert "auction nobody else attended" in (entry / "page.txt").read_text(encoding="utf-8")
    source = library.parse_provenance((entry / "SOURCE.md").read_text(encoding="utf-8"))
    assert source["url"] == url
    assert source["title"] == "Drifter Captain"
    assert source["revision"] == "987654"
    assert library.check_entry(FakeGit(), store, entry)["findings"] == []


@pytest.mark.parametrize(
    ("url", "apis", "title"),
    [
        ("https://drifters.fandom.com/es/wiki/Capit%C3%A1n", ("https://drifters.fandom.com/es/api.php",), "Capitán"),
        ("https://en.wikipedia.org/wiki/Roguelike", ("https://en.wikipedia.org/w/api.php",), "Roguelike"),
        ("https://terraria.wiki.gg/wiki/Guide", ("https://terraria.wiki.gg/api.php",), "Guide"),
        ("https://en.uesp.net/wiki/Lore:Dwemer", ("https://en.uesp.net/w/api.php",), "Lore:Dwemer"),
        ("https://www.pcgamingwiki.com/wiki/Tyrian_2000", ("https://www.pcgamingwiki.com/w/api.php",), "Tyrian_2000"),
        (
            "https://wiki.example.org/wiki/Page",
            ("https://wiki.example.org/w/api.php", "https://wiki.example.org/api.php"),
            "Page",
        ),
        ("https://wiki.example.org/index.php?title=Page", ("https://wiki.example.org/api.php",), "Page"),
    ],
    ids=["fandom-language", "wikipedia", "wiki-gg", "uesp", "pcgamingwiki", "unknown-host", "index-php"],
)
def test_where_a_wiki_keeps_its_api(url, apis, title):
    guess = library.wiki_guess(url)
    assert guess is not None
    assert guess.apis == apis
    assert guess.title == title


def test_a_page_that_is_no_wiki_is_not_guessed_at():
    assert library.wiki_guess("https://example.org/blog/a-post") is None


def test_an_unknown_wiki_is_confirmed_by_its_siteinfo_before_its_api_is_trusted(tmp_path, capsys):
    store = make_store(tmp_path)
    siteinfo = b'{"query": {"general": {"generator": "MediaWiki 1.43.0"}}}'
    web = FakeWeb(
        {
            "/w/api.php?action=query&meta=siteinfo": siteinfo,
            "/w/api.php?action=parse": (FIXTURES / "mediawiki-parse.json").read_bytes(),
        }
    )
    payload = library.cmd_page(page_args(store, "https://wiki.example.org/wiki/Captain"), FakeGit(), fetch=web)
    capsys.readouterr()
    assert payload["via"] == "MediaWiki parse API (https://wiki.example.org/w/api.php)"

    not_a_wiki = FakeWeb({"github.com/o/r/wiki/Home": b"<p>a GitHub wiki page</p>"})
    payload = library.cmd_page(page_args(store, "https://github.com/o/r/wiki/Home"), FakeGit(), fetch=not_a_wiki)
    capsys.readouterr()
    assert payload["via"] == "direct", "two siteinfo 404s, then the page as served"


def test_a_wiki_whose_parse_api_refuses_falls_back_to_action_raw(tmp_path, capsys):
    store = make_store(tmp_path)
    web = FakeWeb({"api.php?action=parse": (403, b"no"), "index.php?title=Captain&action=raw": b"== Raw ==\n"})
    payload = library.cmd_page(page_args(store, "https://drifters.fandom.com/wiki/Captain"), FakeGit(), fetch=web)
    capsys.readouterr()
    entry = store / "pages" / "drifters.fandom.com--Captain"

    assert payload["via"] == "MediaWiki action=raw (https://drifters.fandom.com/index.php)"
    assert (entry / "page.wiki").read_text(encoding="utf-8") == "== Raw ==\n"
    assert (entry / "page.txt").read_text(encoding="utf-8") == "== Raw ==\n"
    assert payload["attempts"] == ["MediaWiki parse API: HTTP 403"]


CHALLENGE = (FIXTURES / "challenge-page.html").read_bytes()
REVIEW = (FIXTURES / "review-page.html").read_text(encoding="utf-8")


def renders(html: str, browser: str = "chrome, headless"):
    seen: list[str] = []

    def render(url: str):
        seen.append(url)
        return library.RenderedPage(html, url, browser)

    return render, seen


def never_render(url: str):
    raise AssertionError(f"a browser was opened for {url}")


@pytest.mark.parametrize(
    "answer",
    [(403, CHALLENGE), (503, b"busy"), (429, b"slow down"), CHALLENGE],
    ids=["403-challenge", "503", "429", "challenge-with-200"],
)
def test_a_refused_page_is_read_through_a_browser_and_says_so(tmp_path, capsys, answer):
    """MobyGames and Fandom answered with Cloudflare's challenge on 2026-12-09, and the user asked
    for Chrome through Playwright for exactly those. A challenge served as 200 is a refusal too."""
    store = make_store(tmp_path)
    url = "https://games.example.org/game/42/drifters/"
    render, seen = renders(REVIEW)
    payload = library.cmd_page(page_args(store, url), FakeGit(), fetch=FakeWeb({url: answer}), render=render)
    capsys.readouterr()
    entry = store / "pages" / "games.example.org--drifters"

    assert seen == [url]
    assert payload["via"] == "browser render (chrome, headless)"
    assert "salvage loop is the game" in (entry / "page.txt").read_text(encoding="utf-8")
    source = library.parse_provenance((entry / "SOURCE.md").read_text(encoding="utf-8"))
    assert source["rendered-by"] == "chrome, headless"
    assert "real browser" in source["note"]


def test_a_missing_page_is_not_rendered_and_no_render_is_honoured(tmp_path, capsys):
    store = make_store(tmp_path)
    with pytest.raises(library.LibraryError, match="HTTP 404"):
        library.cmd_page(
            page_args(store, "https://example.org/gone"), FakeGit(), fetch=FakeWeb({}), render=never_render
        )
    refused = FakeWeb({"example.org/a": (403, CHALLENGE)})
    with pytest.raises(library.LibraryError, match="bot-check"):
        library.cmd_page(
            page_args(store, "https://example.org/a", "--no-render"), FakeGit(), fetch=refused, render=never_render
        )


def test_render_forced_skips_the_direct_fetch(tmp_path, capsys):
    store = make_store(tmp_path)
    render, seen = renders(REVIEW)
    web = FakeWeb({})
    library.cmd_page(page_args(store, "https://example.org/a", "--render"), FakeGit(), fetch=web, render=render)
    capsys.readouterr()
    assert web.calls == []
    assert seen == ["https://example.org/a"]


def test_a_render_that_cannot_run_is_recorded_not_raised(tmp_path):
    store = make_store(tmp_path)

    def unavailable(url: str):
        raise library.RenderFailed("Playwright is not importable here")

    with pytest.raises(library.LibraryError, match="browser render: Playwright is not importable"):
        library.cmd_page(
            page_args(store, "https://example.org/a"),
            FakeGit(),
            fetch=FakeWeb({"example.org/a": (403, CHALLENGE)}),
            render=unavailable,
        )


def unrendered(url: str):
    raise library.RenderFailed("a bot check was still standing")


def test_a_page_nothing_else_can_read_comes_from_the_wayback_machine_and_says_when(tmp_path, capsys):
    """The `id_` snapshot is the page as served then, gzipped unasked (2026-12-09). The entry's url
    is the snapshot and its ref the capture time, so it is never mistaken for today's page."""
    store = make_store(tmp_path)
    url = "https://games.example.org/game/42/drifters/"
    available = (
        b'{"archived_snapshots": {"closest": {"available": true, "status": "200", "timestamp": "20250102030405",'
        b' "url": "http://web.archive.org/web/20250102030405/https://games.example.org/game/42/drifters/"}}}'
    )
    web = FakeWeb(
        {
            "archive.org/wayback/available": available,
            "web/20250102030405id_/https://games.example.org/game/42/drifters/": gzip.compress(REVIEW.encode()),
            url: (403, CHALLENGE),
        }
    )
    payload = library.cmd_page(page_args(store, url), FakeGit(), fetch=web, render=unrendered)
    first = capsys.readouterr().out.splitlines()[0]
    entry = store / "pages" / "games.example.org--drifters"
    source = library.parse_provenance((entry / "SOURCE.md").read_text(encoding="utf-8"))

    assert "ARCHIVED copy, not the live page" in first
    assert payload["via"] == "Wayback Machine snapshot 20250102030405"
    assert source["url"] == "https://web.archive.org/web/20250102030405/https://games.example.org/game/42/drifters/"
    assert source["ref"] == "20250102030405"
    assert source["original-url"] == url
    assert source["captured"] == "2025-01-02T03:04:05Z"
    assert "not the live page" in source["note"]
    assert "salvage loop is the game" in (entry / "page.txt").read_text(encoding="utf-8")
    assert library.check_entry(FakeGit(), store, entry)["findings"] == []


def test_cdx_finds_a_snapshot_the_availability_api_does_not(tmp_path, capsys):
    store = make_store(tmp_path)
    url = "https://example.org/a"
    cdx = b'[["urlkey","timestamp","original"],["org,example)/a","20200101000000","http://example.org/a"]]'
    web = FakeWeb(
        {
            "archive.org/wayback/available": b'{"archived_snapshots": {}}',
            "cdx/search/cdx": cdx,
            "web/20200101000000id_/http://example.org/a": b"<p>old copy</p>",
        }
    )
    payload = library.cmd_page(page_args(store, url, "--archive"), FakeGit(), fetch=web, render=never_render)
    capsys.readouterr()
    assert payload["via"] == "Wayback Machine snapshot 20200101000000"
    assert not any(call == url for call in web.calls), "--archive goes straight to the archive"


def test_a_pdf_from_the_wayback_machine_is_kept_as_a_pdf(tmp_path, capsys):
    """Its bytes once went into page.html and page.txt decoded as text, reported as saved."""
    store = make_store(tmp_path)
    url = "https://papers.example.org/salvage.pdf"
    pdf = b"%PDF-1.7\n\xe2\xe3\xcf\xd3 binary"
    cdx = b'[["urlkey","timestamp","original"],["x","20200101000000","https://papers.example.org/salvage.pdf"]]'
    web = FakeWeb(
        {
            "archive.org/wayback/available": b'{"archived_snapshots": {}}',
            "cdx/search/cdx": cdx,
            "web/20200101000000id_/": pdf,
        }
    )

    def runner(argv, cwd=None):
        return library.Ran(tuple(str(a) for a in argv), 0, "\n[page 1]\nSalvage rights in the belt\n", "")

    payload = library.cmd_page(page_args(store, url, "--archive"), runner, fetch=web, render=never_render)
    capsys.readouterr()
    entry = store / "pages" / "papers.example.org--salvage.pdf"

    assert payload["via"] == "Wayback Machine snapshot 20200101000000 (PDF)"
    assert (entry / "page.pdf").read_bytes() == pdf
    assert "Salvage rights" in (entry / "page.txt").read_text(encoding="utf-8")
    assert not (entry / "page.html").exists()


def test_a_total_miss_exits_non_zero_and_says_not_to_substitute_a_summary(tmp_path, capsys, monkeypatch):
    store = make_store(tmp_path)
    url = "https://example.org/a"
    web = FakeWeb({"archive.org/wayback/available": b'{"archived_snapshots": {}}', url: (403, CHALLENGE)})
    monkeypatch.setattr(library.LiveFetcher, "get", lambda self, u: web(u))
    monkeypatch.setattr(library, "live_renderer", lambda channel, headed: unrendered)
    code = library.main(["page", url, "--root", str(store)])
    err = capsys.readouterr().err
    assert code == 1
    assert "no snapshot" in err
    assert "do not substitute a search-result summary" in err
    assert not (store / "pages" / "example.org--a").exists()


def test_page_txt_is_the_article_under_a_header_and_the_whole_page_stays_beside_it(tmp_path, capsys):
    """A review page's text was mostly furniture (survey 2026-12-09). page.txt keeps the article
    and what the page says about itself; page-full.txt keeps everything, so no grep loses a hit."""
    store = make_store(tmp_path)
    url = "https://games.example.org/starfall-drifters-review"
    library.cmd_page(page_args(store, url), FakeGit(), fetch=FakeWeb({url: REVIEW.encode()}), render=never_render)
    capsys.readouterr()
    entry = store / "pages" / "games.example.org--starfall-drifters-review"
    text = (entry / "page.txt").read_text(encoding="utf-8")
    full = (entry / "page-full.txt").read_text(encoding="utf-8")
    header, _, body = text.partition("---\n")

    assert library.parse_provenance(header) == {
        "title": "Starfall Drifters review | Example Games Press",
        "canonical": "https://games.example.org/starfall-drifters-review",
        "site": "Example Games Press",
        "description": "A salvage roguelike that rewards patience more than reflexes.",
        "type": "Review",
        "published": "2026-03-14T09:30:00+00:00",
        "modified": "2026-03-15T11:00:00+00:00",
        "author": "Ana Pop",
    }
    for kept in ("# Starfall Drifters review", "salvage loop is the game", "[image: A cut-open hull", "better for it"):
        assert kept in body
    for dropped in ("Accept all", "Most read", "First!", "Ten more salvage games", "Share on a social site"):
        assert dropped not in body
        assert dropped in full, "the whole page is still searchable"


def test_main_text_keeps_a_wikis_infobox_and_falls_back_to_the_whole_page():
    parsed = json.loads((FIXTURES / "mediawiki-parse.json").read_text(encoding="utf-8"))["parse"]["text"]
    text = library.main_text(parsed)
    assert "The Long Haul" in text, "a portable infobox is an <aside>, and it is the page's data"
    teaser = "<main><p>short</p></main><div>" + "the real article text " * 40 + "</div>"
    assert "the real article text" in library.main_text(teaser), "a small landmark is not the main content"


ROLLING_VTT = """WEBVTT
Kind: captions
Language: en

00:00:01.000 --> 00:00:03.000 align:start position:0%
so<00:00:01.500><c> we're</c><c> gonna</c>

00:00:03.000 --> 00:00:03.010
so we're gonna

00:00:03.010 --> 00:00:05.000
so we're gonna
talk about juice &amp; feel

00:01:05.000 --> 00:01:07.000
much later
"""


def test_vtt_text_folds_rolling_auto_captions_back_into_lines_with_minute_marks():
    text = library.vtt_text(ROLLING_VTT)
    assert text.count("so we're gonna") == 1
    assert "talk about juice & feel" in text
    assert "[00:01]" in text
    assert "[01:05]" in text
    assert "-->" not in text
    assert "Kind:" not in text


def ytdlp_runner(tracks: dict[str, str], manual: tuple[str, ...] = (), fails: bool = False):
    calls: list[list[str]] = []

    def run(argv, cwd=None):
        args = [str(a) for a in argv]
        calls.append(args)
        if args[:2] == ["uvx", "yt-dlp"]:
            if fails:
                return library.Ran(tuple(args), 1, "", "ERROR: [youtube] abc: Unable to extract player response")
            out = Path(args[args.index("-o") + 1]).parent
            info: dict[str, object] = {"id": "abc", "title": "A talk", "channel": "Someone", "upload_date": "20120524"}
            info["subtitles"] = {lang: [] for lang in manual}
            (out / "abc.info.json").write_text(json.dumps(info), encoding="utf-8")
            for language, body in tracks.items():
                (out / f"abc.{language}.vtt").write_text(body, encoding="utf-8")
            return library.Ran(tuple(args), 0, "", "")
        if args[:2] == ["uv", "run"]:
            return library.Ran(tuple(args), 0, json.dumps([{"start": 1.0, "text": "from the api"}]), "")
        raise AssertionError(args)

    return run, calls


def transcript_args(store: Path, url: str = "https://www.youtube.com/watch?v=abc"):
    return library.build_parser().parse_args(["transcript", url, "--root", str(store)])


@pytest.mark.parametrize(
    ("tracks", "manual", "expected", "kind"),
    [
        (
            {"en": "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nwritten\n", "en-orig": ROLLING_VTT},
            ("en",),
            "written",
            "manual",
        ),
        (
            {"en-en": "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\ntranslated\n", "en-orig": ROLLING_VTT},
            (),
            "juice",
            "automatic",
        ),
    ],
    ids=["manual-beats-auto", "orig-beats-translated"],
)
def test_transcript_keeps_the_best_track_with_a_header_and_says_which_kind(
    tmp_path, capsys, tracks, manual, expected, kind
):
    store = make_store(tmp_path)
    run, calls = ytdlp_runner(tracks, manual)
    payload = library.cmd_transcript(transcript_args(store), run)
    capsys.readouterr()
    entry = store / "pages" / "youtube.com--abc"
    text = (entry / "page.txt").read_text(encoding="utf-8")

    assert "--skip-download" in calls[0]
    assert not any("impersonate" in a for a in calls[0]), "yt-dlp asks as itself"
    assert payload["captions"] == kind
    assert expected in text
    assert text.startswith("title: A talk\nchannel: Someone\npublished: 20120524\n")
    assert (entry / "transcript.vtt").is_file()
    assert library.check_entry(FakeGit(), store, entry)["findings"] == []


def test_transcript_falls_back_to_youtube_transcript_api_and_fails_loudly_without_one(tmp_path, capsys):
    store = make_store(tmp_path)
    run, _ = ytdlp_runner({}, fails=True)
    payload = library.cmd_transcript(transcript_args(store), run)
    capsys.readouterr()
    assert payload["via"] == "youtube-transcript-api"
    assert "from the api" in (store / "pages" / "youtube.com--abc" / "page.txt").read_text(encoding="utf-8")

    with pytest.raises(library.LibraryError, match="no transcript"):
        library.cmd_transcript(transcript_args(store, "https://vimeo.com/123"), run)


def test_a_pdf_is_kept_whole_and_read_by_pypdf_or_else_pdfplumber(tmp_path, capsys):
    """Never PyMuPDF (AGPL). The PDF itself stays: an agent reads it natively, and the text is for grep."""
    store = make_store(tmp_path)
    url = "https://papers.example.org/salvage.pdf"
    pdf = b"%PDF-1.7\n...binary..."
    ran: list[list[str]] = []

    def runner(argv, cwd=None):
        args = [str(a) for a in argv]
        ran.append(args)
        if "pypdf" in args:
            return library.Ran(tuple(args), 1, "", "pypdf.errors.PdfReadError: EOF marker not found")
        return library.Ran(tuple(args), 0, "\n[page 1]\nSalvage rights in the belt\n", "")

    payload = library.cmd_page(page_args(store, url), runner, fetch=FakeWeb({url: pdf}), render=never_render)
    capsys.readouterr()
    entry = store / "pages" / "papers.example.org--salvage.pdf"

    assert payload["via"] == "direct (PDF)"
    assert (entry / "page.pdf").read_bytes() == pdf
    assert "[page 1]\nSalvage rights" in (entry / "page.txt").read_text(encoding="utf-8")
    assert [a[4] for a in ran] == ["pypdf", "pdfplumber"]
    assert not any("pymupdf" in " ".join(a).lower() or "fitz" in " ".join(a) for a in ran)


@pytest.mark.parametrize(
    ("extractor", "program"),
    [("defuddle", ["npx", "-y", "defuddle@"]), ("trafilatura", ["uv", "run", "--no-project", "--with", "trafilatura"])],
    ids=["defuddle", "trafilatura"],
)
def test_extract_writes_page_md_from_the_saved_html_never_the_url(tmp_path, capsys, extractor, program):
    store = make_store(tmp_path)
    url = "https://games.example.org/starfall-drifters-review"
    ran: list[list[str]] = []

    def runner(argv, cwd=None):
        args = [str(a) for a in argv]
        ran.append(args)
        out = Path(args[args.index("--output") + 1]) if "--output" in args else Path(args[-2])
        out.write_text("# Starfall Drifters review\n", encoding="utf-8")
        return library.Ran(tuple(args), 0, "", "")

    args = page_args(store, url, "--extract", extractor)
    payload = library.cmd_page(args, runner, fetch=FakeWeb({url: REVIEW.encode()}), render=never_render)
    capsys.readouterr()
    entry = store / "pages" / "games.example.org--starfall-drifters-review"

    assert Path(ran[0][0]).stem == program[0], "npx found by path, as npx.cmd on Windows"
    assert ran[0][1 : len(program) - 1] == program[1:-1]
    assert ran[0][len(program) - 1].startswith(program[-1])
    assert str(entry / "page.html") in ran[0], "the extractor reads the saved copy"
    assert url not in ran[0][:-1] or extractor == "trafilatura", "defuddle is never handed the URL"
    assert "page.md" in payload["files"]
    assert library.parse_provenance((entry / "SOURCE.md").read_text(encoding="utf-8"))["extracted-by"] == extractor


@pytest.mark.parametrize(
    ("source", "query", "expected"),
    [
        ("hn", "roguelike salvage", "https://hn.algolia.com/api/v1/search?query=roguelike+salvage&tags=story"),
        ("hn-item", "123", "https://hn.algolia.com/api/v1/items/123"),
        (
            "arxiv",
            "all:procedural generation",
            "https://export.arxiv.org/api/query?search_query=all%3Aprocedural+generation",
        ),
        ("ia-search", "tyrian", "https://archive.org/advancedsearch.php?q=tyrian&fl[]=identifier"),
        ("ia-item", "tyrian-2000", "https://archive.org/metadata/tyrian-2000"),
        ("steam", "1145360", "https://store.steampowered.com/api/appdetails?appids=1145360"),
        ("steam-search", "Hyper Light Drifter", "https://store.steampowered.com/api/storesearch/?term=Hyper+Light"),
    ],
    ids=["hn", "hn-item", "arxiv", "ia-search", "ia-item", "steam", "steam-search"],
)
def test_each_api_source_is_one_public_url(source, query, expected):
    assert library.api_url(source, query).startswith(expected)


def test_api_keeps_the_answer_and_the_query_that_produced_it(tmp_path, capsys):
    store = make_store(tmp_path)
    web = FakeWeb({"hn.algolia.com": b'{"hits": [{"title": "Show HN: a salvage roguelike"}]}'})
    args = library.build_parser().parse_args(["api", "hn", "salvage roguelike", "--root", str(store)])
    payload = library.cmd_api(args, FakeGit(), fetch=web)
    capsys.readouterr()
    entry = Path(payload["path"])
    source = library.parse_provenance((entry / "SOURCE.md").read_text(encoding="utf-8"))

    assert entry.name == "hn.algolia.com--hn-salvage-roguelike"
    assert (entry / "response.json").is_file()
    assert "Show HN: a salvage roguelike" in (entry / "page.txt").read_text(encoding="utf-8")
    assert source["url"] == web.calls[0]
    assert source["query"] == "salvage roguelike"
    assert library.check_entry(FakeGit(), store, entry)["findings"] == []


SHOT = "https://cdn.example.org/steam/apps/257850/ss_one.1920x1080.jpg"
STORE_SEARCH = (
    b'{"items": [{"id": 999, "name": "Hyper Light Drifter Soundtrack"}, {"id": 257850, "name": "Hyper Light Drifter"}]}'
)
APP_DETAILS = (
    b'{"257850": {"success": true, "data": {"name": "Hyper Light Drifter", "type": "game",'
    b' "screenshots": [{"path_full": "' + SHOT.encode() + b'?t=1"},'
    b' {"path_full": "https://cdn.example.org/steam/apps/257850/ss_two.jpg"}]}}}'
)


def test_screenshots_finds_the_game_by_exact_name_and_keeps_its_shots_as_study_only(tmp_path, capsys):
    """2026-12-09: a pixel-art study wanted successful games' screens beside ours."""
    store = make_store(tmp_path)
    pages = FakeWeb({"storesearch": STORE_SEARCH, "appdetails": APP_DETAILS})
    files = FakeSvn({SHOT: BINARY, "https://store.steampowered.com/app/257850/": PAGE_HTML})
    argv = ["screenshots", "Hyper Light Drifter", "--count", "1", "--root", str(store)]
    payload = library.cmd_screenshots(library.build_parser().parse_args(argv), FakeGit(), pages, files)
    capsys.readouterr()
    entry = store / "assets" / "store.steampowered.com--hyper-light-drifter"

    assert payload["appid"] == "257850", "the exact name, not the first hit (its soundtrack)"
    assert (entry / "ss_one.1920x1080.jpg").read_bytes() == BINARY, "the URL's ?t= cache key dropped"
    assert not (entry / "ss_two.jpg").exists(), "--count 1"
    source = (entry / "SOURCE.md").read_text(encoding="utf-8")
    assert "study only" in source
    assert "url: https://store.steampowered.com/app/257850/" in source
    assert (store / "pages" / "store.steampowered.com--steam-257850" / "response.json").is_file()


def test_screenshots_says_so_when_the_store_knows_no_such_game(tmp_path, capsys):
    store = make_store(tmp_path)
    pages = FakeWeb({"storesearch": b'{"items": []}'})
    args = library.build_parser().parse_args(["screenshots", "No Such Game", "--root", str(store)])
    with pytest.raises(library.LibraryError, match="found nothing"):
        library.cmd_screenshots(args, FakeGit(), pages, FakeSvn({}))


def test_page_asks_for_markdown_first_and_keeps_it_when_served(tmp_path, capsys):
    seen: dict[str, str] = {}

    def opener(request, timeout):
        seen["accept"] = str(request.get_header("Accept"))
        return CannedResponse(b"# Docs\n", {"Content-Type": "text/markdown; charset=utf-8"})

    got = library.LiveFetcher(opener=opener).get("https://docs.example.org/guide")
    assert seen["accept"].startswith("text/markdown")
    assert "text/html" in seen["accept"], "a server without Markdown answers as before"

    store = make_store(tmp_path)
    payload = library.cmd_page(
        page_args(store, "https://docs.example.org/guide"), FakeGit(), fetch=lambda u: got, render=never_render
    )
    capsys.readouterr()
    entry = store / "pages" / "docs.example.org--guide"
    assert payload["via"] == "direct (Markdown as served)"
    assert (entry / "page.md").read_text(encoding="utf-8") == "# Docs\n"
    assert (entry / "page.txt").read_text(encoding="utf-8") == "# Docs\n"


def test_a_pages_own_markdown_alternate_is_fetched_beside_it(tmp_path, capsys):
    store = make_store(tmp_path)
    url = "https://docs.example.org/guide/"
    html = '<html><head><link rel="alternate" type="text/markdown" href="index.md"></head><body><p>x</p></body></html>'
    web = FakeWeb({"guide/index.md": b"# Guide\n", url: html.encode()})
    payload = library.cmd_page(page_args(store, url), FakeGit(), fetch=web, render=never_render)
    capsys.readouterr()

    assert web.calls[-1] == "https://docs.example.org/guide/index.md"
    assert payload["via"] == "direct, with its Markdown alternate"
    assert (store / "pages" / "docs.example.org--guide" / "page.md").read_text(encoding="utf-8") == "# Guide\n"


def test_a_page_saved_by_hand_is_stored_as_that_and_nothing_is_fetched(tmp_path, capsys):
    store = make_store(tmp_path)
    saved = tmp_path / "Starfall Drifters review.html"
    saved.write_text(REVIEW, encoding="utf-8")
    url = "https://games.example.org/starfall-drifters-review"

    def never(url: str):
        raise AssertionError(f"fetched {url}")

    args = page_args(store, url, "--from-file", str(saved))
    payload = library.cmd_page(args, FakeGit(), fetch=never, render=never_render)
    capsys.readouterr()
    entry = store / "pages" / "games.example.org--starfall-drifters-review"
    source = library.parse_provenance((entry / "SOURCE.md").read_text(encoding="utf-8"))

    assert payload["via"] == "a file saved by hand"
    assert "salvage loop is the game" in (entry / "page.txt").read_text(encoding="utf-8")
    assert source["url"] == url
    assert "saved by hand" in source["note"]
    assert source["saved"].endswith("Z")
    with pytest.raises(library.LibraryError, match="no such file"):
        library.cmd_page(page_args(store, url + "x", "--from-file", str(tmp_path / "nope.html")), FakeGit())


def test_index_lists_every_entry_in_one_line_and_check_notices_when_it_goes_stale(tmp_path, capsys):
    store = make_store(tmp_path)
    make_clone(
        store, "github.com--a--b", "url: https://github.com/a/b\nkind: repo-clone\nref: r\nfetched: 2026-12-01\n"
    )
    (store / "repos" / "github.com--a--b" / "README.md").write_text("# A tool for b\n", encoding="utf-8")
    page = store / "pages" / "example.org--qud-options"
    page.mkdir()
    source = "url: https://example.org/qud\nkind: site-mirror\nref: d\nfetched: 2026-12-02\n"
    (page / "SOURCE.md").write_text(source + "summary: Caves of Qud's options\n", encoding="utf-8")
    library.main(["index", "--root", str(store)])
    capsys.readouterr()
    index = (store / "INDEX.md").read_text(encoding="utf-8")
    rows = [json.loads(line) for line in (store / "catalog.jsonl").read_text(encoding="utf-8").splitlines()]

    assert "- `repos/github.com--a--b` — A tool for b (repo-clone, 2026-12-01) <https://github.com/a/b>" in index
    assert "- `pages/example.org--qud-options` — Caves of Qud's options" in index
    assert {r["name"] for r in rows} == {"github.com--a--b", "example.org--qud-options"}

    library.main(["index", "--kind", "page", "--grep", "QUD", "--root", str(store)])
    filtered = capsys.readouterr().out
    assert "qud-options" in filtered
    assert "github.com--a--b" not in filtered
    assert (store / "INDEX.md").read_text(encoding="utf-8") == index, "a filter prints and writes nothing"

    assert library.index_staleness(store) == ""
    make_clone(store, "github.com--a--c")
    assert "1 entry not listed" in library.index_staleness(store)
    assert library.main(["check", "--strict", "--root", str(store)], runner=FakeGit()) == 1
    capsys.readouterr()


# --------------------------------------------------------------------------------------------
# refreshing pages: a conditional GET, and the old text kept when the page changed


class ConditionalWeb:
    """A server that answers by the request's own headers: `etag` given, a matching If-None-Match
    gets a 304. Every request is kept with its headers."""

    def __init__(self, body: bytes, etag: str = "", modified: str = "", status: int = 200):
        self.body: bytes = body
        self.etag: str = etag
        self.modified: str = modified
        self.status: int = status
        self.calls: list[tuple[str, dict[str, str]]] = []

    def __call__(self, url: str, headers: dict[str, str] | None = None):
        self.calls.append((url, dict(headers or {})))
        if self.etag and (headers or {}).get("If-None-Match") == self.etag:
            return library.Fetched(url, 304, b"")
        sent = tuple((k, v) for k, v in (("ETag", self.etag), ("Last-Modified", self.modified)) if v)
        return library.Fetched(url, self.status, self.body, "text/html; charset=utf-8", sent)


ARTICLE_URL = "https://blog.example.org/posts/salvage-loop"
ARTICLE_ENTRY = "blog.example.org--salvage-loop"


def days_ago(days: int) -> str:
    return (date.fromisoformat(library.today()) - timedelta(days=days)).isoformat()


class Web(Protocol):
    """A fake site a page is saved from and refreshed against."""

    def __call__(self, url: str, headers: dict[str, str] | None = None) -> object: ...


def saved_page(store: Path, web: Web, *extra: str, age: int = 10) -> Path:
    library.cmd_page(page_args(store, ARTICLE_URL, "--no-render", "--no-archive", *extra), FakeGit(), fetch=web)
    entry = store / "pages" / ARTICLE_ENTRY
    source = (entry / "SOURCE.md").read_text(encoding="utf-8")
    aged = source.replace(f"fetched: {library.today()}", f"fetched: {days_ago(age)}")
    (entry / "SOURCE.md").write_text(aged, encoding="utf-8")
    return entry


def test_page_records_the_validators_and_the_texts_hash_for_a_later_refresh(tmp_path, capsys):
    store = make_store(tmp_path)
    web = ConditionalWeb(b"<p>The salvage loop is the game.</p>", etag='"v1"', modified="Mon, 07 Dec 2026 10:00:00 GMT")
    library.cmd_page(page_args(store, ARTICLE_URL, "--refresh", "30"), FakeGit(), fetch=web)
    capsys.readouterr()
    entry = store / "pages" / ARTICLE_ENTRY
    source = library.parse_provenance((entry / "SOURCE.md").read_text(encoding="utf-8"))

    assert source["etag"] == '"v1"'
    assert source["last-modified"] == "Mon, 07 Dec 2026 10:00:00 GMT"
    assert source["sha256"] == library._sha256(entry / "page.txt")
    assert source["refresh"] == "30"


def update_pages(store: Path, web, *extra: str):
    args = library.build_parser().parse_args(["update", "--pages", "--root", str(store), *extra])
    return library.cmd_update_pages(args, FakeGit(), fetch=web)


def test_a_304_only_moves_checked_and_the_request_carried_both_validators(tmp_path, capsys):
    store = make_store(tmp_path)
    web = ConditionalWeb(b"<p>The salvage loop.</p>", etag='"v1"', modified="Mon, 07 Dec 2026 10:00:00 GMT")
    entry = saved_page(store, web)
    before = (entry / "page.txt").read_text(encoding="utf-8")
    payload = update_pages(store, web)
    capsys.readouterr()
    source = library.parse_provenance((entry / "SOURCE.md").read_text(encoding="utf-8"))

    assert payload["updated"][0]["action"] == "unchanged: 304 Not Modified"
    assert web.calls[-1][1] == {"If-None-Match": '"v1"', "If-Modified-Since": "Mon, 07 Dec 2026 10:00:00 GMT"}
    assert source["checked"] == library.today()
    assert source["fetched"] == days_ago(10), "an unchanged page was not fetched again"
    assert (entry / "page.txt").read_text(encoding="utf-8") == before
    assert sorted(p.name for p in entry.iterdir()) == ["SOURCE.md", "page-full.txt", "page.html", "page.txt"]


def test_a_server_with_no_validators_is_compared_by_the_texts_hash(tmp_path, capsys):
    store = make_store(tmp_path)
    web = ConditionalWeb(b"<p>The salvage loop.</p>")
    entry = saved_page(store, web)
    payload = update_pages(store, web)
    capsys.readouterr()

    assert web.calls[-1][1] == {}, "nothing to ask conditionally with"
    assert payload["updated"][0]["action"] == "unchanged: the same text"
    assert not list(entry.glob("page-2*.txt"))


def test_a_changed_page_keeps_its_old_text_under_the_date_it_was_fetched(tmp_path, capsys):
    store = make_store(tmp_path)
    web = ConditionalWeb(b"<p>The salvage loop.</p>", etag='"v1"')
    entry = saved_page(store, web, age=12)
    web.body, web.etag = b"<p>The salvage loop, rebalanced.</p>", '"v2"'
    payload = update_pages(store, web)
    capsys.readouterr()
    source = library.parse_provenance((entry / "SOURCE.md").read_text(encoding="utf-8"))

    old = entry / f"page-{days_ago(12)}.txt"
    assert payload["updated"][0]["action"] == f"changed: the old text kept as {old.name}"
    assert "The salvage loop." in old.read_text(encoding="utf-8")
    assert "rebalanced" in (entry / "page.txt").read_text(encoding="utf-8")
    assert "rebalanced" in (entry / "page.html").read_text(encoding="utf-8")
    assert source["etag"] == '"v2"'
    assert source["fetched"] == library.today()
    assert source["sha256"] == library._sha256(entry / "page.txt")
    assert not list(store.joinpath("pages").glob(".*")), "the work directory is gone"
    assert library.check_entry(FakeGit(), store, entry)["findings"] == []


@pytest.mark.parametrize(
    ("fields", "reason"),
    [
        ("original-url: https://x.example.org/a\ncaptured: 2022-09-02T22:08:59Z\n", "Wayback Machine snapshot"),
        ("saved: 2026-12-01T10:00:00Z\n", "saved by hand"),
        ("source: hn (Hacker News)\nquery: tyrian\n", "`api` answer"),
        ("captions: manual\nvia: yt-dlp\n", "transcript"),
        ("rendered-by: chrome, headless\n", "browser"),
    ],
    ids=["wayback", "from-file", "api", "transcript", "rendered"],
)
def test_pages_the_live_site_cannot_refresh_are_skipped_and_say_why(tmp_path, capsys, fields, reason):
    store = make_store(tmp_path)
    entry = store / "pages" / "x.example.org--a"
    entry.mkdir()
    (entry / "page.txt").write_text("old\n", encoding="utf-8")
    source = f"url: https://x.example.org/a\nkind: site-mirror\nref: r\nfetched: 2020-01-01\n{fields}"
    (entry / "SOURCE.md").write_text(source, encoding="utf-8")

    def never(url: str, headers=None):
        raise AssertionError(f"fetched {url}")

    payload = update_pages(store, never)
    capsys.readouterr()
    assert payload["updated"][0]["skipped"]
    assert reason in payload["updated"][0]["action"]
    assert library.due_pages(store, 1) == [], "never due either"


def test_a_page_gone_from_the_live_site_is_kept_as_it_was(tmp_path, capsys):
    store = make_store(tmp_path)
    web = ConditionalWeb(b"<p>The salvage loop.</p>")
    entry = saved_page(store, web)
    web.status, web.body = 404, b"gone"
    payload = update_pages(store, web)
    capsys.readouterr()

    assert "HTTP 404" in payload["updated"][0]["error"]
    assert "salvage loop" in (entry / "page.txt").read_text(encoding="utf-8")


def test_check_stale_lists_pages_past_their_cadence_and_update_stale_asks_only_those(tmp_path, capsys):
    store = make_store(tmp_path)
    for name, fetched, cadence in (("old", 40, ""), ("fresh", 3, ""), ("weekly", 8, "refresh: 7\n")):
        entry = store / "pages" / f"x.example.org--{name}"
        entry.mkdir()
        (entry / "page.txt").write_text("text\n", encoding="utf-8")
        source = f"url: https://x.example.org/{name}\nkind: site-mirror\nref: r\nfetched: {days_ago(fetched)}\n"
        (entry / "SOURCE.md").write_text(source + cadence, encoding="utf-8")

    due = library.due_pages(store, 30)
    assert [row["entry"] for row in due] == ["pages/x.example.org--old", "pages/x.example.org--weekly"]
    library.main(["check", "--stale", "30", "--root", str(store)], runner=FakeGit())
    assert "2 page(s) due a refresh" in capsys.readouterr().out

    web = ConditionalWeb(b"text")
    update_pages(store, web, "--stale", "30")
    capsys.readouterr()
    assert sorted(url for url, _ in web.calls) == ["https://x.example.org/old", "https://x.example.org/weekly"]


def test_a_wiki_page_is_refreshed_by_its_revision(tmp_path, capsys):
    store = make_store(tmp_path)
    url = "https://drifters.fandom.com/wiki/Captain"
    parse = (FIXTURES / "mediawiki-parse.json").read_bytes()
    web = FakeWeb({"/api.php?action=parse": parse})
    library.cmd_page(page_args(store, url), FakeGit(), fetch=web)
    payload = update_pages(store, lambda u, headers=None: web(u))
    capsys.readouterr()
    assert payload["updated"][0]["action"] == "unchanged: revision 987654"

    edited = parse.replace(b"987654", b"987700").replace(b"auction nobody else attended", b"auction everyone attended")
    newer = FakeWeb({"/api.php?action=parse": edited})
    payload = update_pages(store, lambda u, headers=None: newer(u))
    capsys.readouterr()
    entry = store / "pages" / "drifters.fandom.com--Captain"
    assert payload["updated"][0]["action"].startswith("changed")
    assert library.parse_provenance((entry / "SOURCE.md").read_text(encoding="utf-8"))["revision"] == "987700"


# --------------------------------------------------------------------------------------------
# canonical URLs: one identity per page


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("https://Blog.Drifters-Dev.net:443/posts/loop#comments", "https://blog.drifters-dev.net/posts/loop"),
        ("https://drifters-dev.net/p?id=4&utm_source=feed&utm_medium=rss", "https://drifters-dev.net/p?id=4"),
        ("https://drifters-dev.net/p?fbclid=abc&id=4&gclid=x", "https://drifters-dev.net/p?id=4"),
        ("https://drifters-dev.net/", "https://drifters-dev.net"),
        ("https://en.m.wikipedia.org/wiki/Roguelike", "https://en.wikipedia.org/wiki/Roguelike"),
        (
            "https://en.wikipedia.org/w/index.php?title=Rogue_(video_game)&action=raw",
            "https://en.wikipedia.org/wiki/Rogue_(video_game)",
        ),
        ("https://drifters.fandom.com/es/index.php?title=Capit%C3%A1n", "https://drifters.fandom.com/es/wiki/Capitán"),
        (
            "https://wiki.example.org/index.php?title=Salvage loop&action=render",
            "https://wiki.example.org/wiki/Salvage_loop",
        ),
    ],
    ids=[
        "host-port-fragment",
        "utm",
        "click-ids",
        "root-slash",
        "mobile-wikipedia",
        "action-raw",
        "fandom-language",
        "spaces",
    ],
)
def test_two_spellings_of_one_page_have_one_identity(a, b):
    assert library.canonical_url(a) == library.canonical_url(b)


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("https://en.wikipedia.org/w/index.php?title=Roguelike&oldid=123", "https://en.wikipedia.org/wiki/Roguelike"),
        ("https://drifters-dev.net/p?id=4", "https://drifters-dev.net/p?id=5"),
        ("http://drifters-dev.net/p", "https://drifters-dev.net/p"),
    ],
    ids=["an-old-revision", "a-real-parameter", "another-scheme"],
)
def test_different_pages_stay_different(a, b):
    assert library.canonical_url(a) != library.canonical_url(b)


def test_clean_url_keeps_what_the_server_reads_exactly_as_given():
    url = "https://web.archive.org/cdx/search/cdx?url=https://x.org/a&flag&utm_campaign=z#top"
    assert library.clean_url(url) == "https://web.archive.org/cdx/search/cdx?url=https://x.org/a&flag"


def test_page_fetches_names_and_records_the_clean_url(tmp_path, capsys):
    store = make_store(tmp_path)
    web = FakeWeb({"drifters-dev.net/posts/loop": b"<p>The salvage loop.</p>"})
    payload = library.cmd_page(
        page_args(store, "https://Drifters-Dev.net/posts/loop?utm_source=feed#c"), FakeGit(), fetch=web
    )
    capsys.readouterr()
    entry = store / "pages" / "drifters-dev.net--loop"
    assert web.calls == ["https://drifters-dev.net/posts/loop"]
    assert payload["given_url"] == "https://Drifters-Dev.net/posts/loop?utm_source=feed#c"
    assert library.parse_provenance((entry / "SOURCE.md").read_text(encoding="utf-8"))["url"] == web.calls[0]


def test_check_reports_two_entries_of_one_page_by_url_and_by_text(tmp_path, capsys):
    store = make_store(tmp_path)

    def entry(name: str, url: str, text: str, extra: str = "") -> None:
        path = store / "pages" / name
        path.mkdir()
        (path / "page.txt").write_text(text, encoding="utf-8")
        (path / "SOURCE.md").write_text(f"url: {url}\nkind: site-mirror\nref: r\nfetched: f\n{extra}", encoding="utf-8")

    entry("a", "https://en.m.wikipedia.org/wiki/Roguelike", "one")
    entry("b", "https://en.wikipedia.org/w/index.php?title=Roguelike&action=raw", "two")
    entry("c", "https://drifters-dev.net/x", "same text\n")
    entry("d", "https://drifters-dev.net/y", "same text\n")
    snapshot = "original-url: https://en.wikipedia.org/wiki/Roguelike\ncaptured: 2019\n"
    entry("e", "https://web.archive.org/web/2019/https://en.wikipedia.org/wiki/Roguelike", "three", snapshot)
    payload = library.cmd_check(library.build_parser().parse_args(["check", "--root", str(store)]), FakeGit())
    capsys.readouterr()
    findings = {r["entry"]: r["findings"] for r in payload["records"]}

    assert findings["pages/a"] == ["the same page as pages/b (https://en.wikipedia.org/wiki/Roguelike)"]
    assert findings["pages/b"] == ["the same page as pages/a (https://en.wikipedia.org/wiki/Roguelike)"]
    assert findings["pages/c"][0].startswith("the same page.txt as pages/d")
    assert findings["pages/e"] == [], "a dated snapshot beside the live page is kept on purpose"


def test_two_empty_extractions_are_each_reported_empty_not_as_each_other(tmp_path, capsys):
    """Seen on the real library 2026-12-10: two unrelated pages whose page.txt was a lone newline
    were reported as each other's duplicate, hiding that neither held any text."""
    store = make_store(tmp_path)
    for name, url in (("x", "https://one.example.org/a"), ("y", "https://two.example.org/b")):
        path = store / "pages" / name
        path.mkdir()
        (path / "page.txt").write_text("\n", encoding="utf-8")
        (path / "SOURCE.md").write_text(f"url: {url}\nkind: site-mirror\nref: r\nfetched: f\n", encoding="utf-8")
    payload = library.cmd_check(library.build_parser().parse_args(["check", "--root", str(store)]), FakeGit())
    capsys.readouterr()
    findings = {r["entry"]: r["findings"] for r in payload["records"]}
    for name in ("pages/x", "pages/y"):
        assert len(findings[name]) == 1
        assert findings[name][0].startswith("page.txt is empty")
        assert "update --pages" in findings[name][0]


# --------------------------------------------------------------------------------------------
# cite-check: whether a note's links lead anywhere


def test_cited_urls_come_out_of_markdown_and_prose_whole_and_once():
    text = (
        "See [the post](https://drifters-dev.net/posts/loop) and https://en.wikipedia.org/wiki/Rogue_(video_game).\n"
        "Also <https://drifters-dev.net/posts/loop>, (https://drifters-dev.net/a?b=1&c=2), **https://x.org/y**.\n"
    )
    assert library.cited_urls(text) == [
        "https://drifters-dev.net/posts/loop",
        "https://en.wikipedia.org/wiki/Rogue_(video_game)",
        "https://drifters-dev.net/a?b=1&c=2",
        "https://x.org/y",
    ]


AVAILABLE_OLD = json.dumps(
    {
        "archived_snapshots": {
            "closest": {
                "available": True,
                "status": "200",
                "timestamp": "20190101000000",
                "url": "http://web.archive.org/web/20190101000000/https://drifters-dev.net/old",
            }
        }
    }
).encode()


def citing_web() -> FakeWeb:
    return FakeWeb(
        {
            "available?url=https%3A%2F%2Fdrifters-dev.net%2Fold": AVAILABLE_OLD,
            "archive.org/wayback/available": b'{"archived_snapshots": {}}',
            "web.archive.org/cdx": b"[]",
            "drifters-dev.net/live": b"<html><title>Live</title><p>The salvage loop.</p></html>",
            "drifters-dev.net/refused": (403, CHALLENGE),
        }
    )


def test_cite_check_classifies_every_url_and_exits_non_zero_on_an_invented_one(tmp_path, capsys):
    store = make_store(tmp_path)
    make_clone(store, "github.com--a--b", "url: https://github.com/a/b\nkind: repo-clone\nref: r\nfetched: f\n")
    held = store / "pages" / "drifters-dev.net--held"
    held.mkdir()
    (held / "SOURCE.md").write_text(
        "url: https://web.archive.org/web/2020/https://drifters-dev.net/held\nkind: site-mirror\nref: 2020\n"
        "fetched: f\noriginal-url: https://drifters-dev.net/held\n",
        encoding="utf-8",
    )
    note = tmp_path / "note.md"
    note.write_text(
        "- https://github.com/a/b/blob/main/src/x.py\n- https://DRIFTERS-dev.net/held#top\n"
        "- https://drifters-dev.net/live\n- https://drifters-dev.net/refused\n- https://drifters-dev.net/old\n"
        "- https://drifters-dev.net/never\n- https://api.example.com/v1\n",
        encoding="utf-8",
    )
    args = library.build_parser().parse_args(["cite-check", str(note), "--root", str(store)])
    payload = library.cmd_cite_check(args, FakeGit(), fetch=citing_web())
    out = capsys.readouterr().out
    classes = {row["url"]: row["class"] for row in payload["urls"]}

    assert classes == {
        "https://github.com/a/b/blob/main/src/x.py": "library",
        "https://DRIFTERS-dev.net/held#top": "library",
        "https://drifters-dev.net/live": "live",
        "https://drifters-dev.net/refused": "refused",
        "https://drifters-dev.net/old": "archived",
        "https://drifters-dev.net/never": "invented",
        "https://api.example.com/v1": "example",
    }
    assert payload["urls"][1]["detail"] == "pages/drifters-dev.net--held"
    assert "20190101000000" in payload["urls"][4]["detail"]
    assert payload["exit"] == 1
    assert "1 invented" in out


def test_cite_check_save_keeps_each_live_url_without_asking_twice(tmp_path, capsys):
    store = make_store(tmp_path)
    note = tmp_path / "note.md"
    note.write_text("Read https://drifters-dev.net/live today.\n", encoding="utf-8")
    web = citing_web()
    args = library.build_parser().parse_args(["cite-check", str(note), "--save", "--root", str(store)])
    payload = library.cmd_cite_check(args, FakeGit(), fetch=web)
    capsys.readouterr()

    assert payload["urls"][0]["saved"] == "drifters-dev.net--live"
    assert "salvage loop" in (store / "pages" / "drifters-dev.net--live" / "page.txt").read_text(encoding="utf-8")
    assert web.calls == ["https://drifters-dev.net/live"]
    assert payload["exit"] == 0


def test_a_dead_url_the_archive_could_not_be_asked_about_is_dead_not_invented():
    web = FakeWeb({"archive.org": (503, b"busy")})
    kind, detail = library.classify_citation(web, "https://drifters-dev.net/never")
    assert kind == "dead"
    assert "could not be asked" in detail


def test_main_exits_with_what_a_finished_run_reports(monkeypatch, capsys):
    monkeypatch.setitem(library.COMMANDS, "cite-check", lambda args, runner: {"exit": 1})
    assert library.main(["cite-check", "note.md"]) == 1


def test_page_refuses_an_http_error_rather_than_saving_its_body(tmp_path):
    store = make_store(tmp_path)

    def gone(url: str) -> bytes:
        raise library.urllib.error.HTTPError(url, 404, "Not Found", None, None)

    with pytest.raises(library.LibraryError, match="HTTP 404"):
        library.cmd_page(page_args(store, "https://example.org/gone"), FakeGit(), fetch=gone)
    assert not (store / "pages" / "example.org--gone").exists()


def test_page_refuses_an_existing_entry_and_a_dry_run_fetches_nothing(tmp_path, capsys):
    store = make_store(tmp_path)
    url = "https://example.org/notes/a-post.html"

    def never(_: str) -> bytes:
        raise AssertionError("a dry run must not fetch")

    payload = library.cmd_page(page_args(store, url, "--dry-run"), FakeGit(), fetch=never)
    assert payload["name"] == "example.org--a-post"
    assert not (store / "pages" / "example.org--a-post").exists()
    library.cmd_page(page_args(store, url), FakeGit(), fetch=lambda _: b"<p>x</p>")
    with pytest.raises(library.LibraryError, match="already exists"):
        library.cmd_page(page_args(store, url), FakeGit(), fetch=lambda _: b"<p>x</p>")
    capsys.readouterr()


def test_svn_refuses_a_page_that_is_not_a_subversion_view(tmp_path):
    store = make_store(tmp_path)
    with pytest.raises(library.LibraryError, match="Subversion"):
        library.cmd_svn(svn_args(store), FakeGit(), fetch=FakeSvn({BASE: b"<html>a blog</html>"}))


def test_svn_reads_the_xml_index_too():
    listing = '<svn><index rev="12"><dir name="src" href="src/"/><file name="a.c" href="a.c"/></index></svn>'
    assert library.svn_links(listing) == ["src/", "a.c"]


def test_the_live_fetcher_retries_a_dropped_connection_and_not_an_http_answer():
    pauses: list[float] = []

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            return b"ok"

    attempts = iter([TimeoutError("timed out"), ConnectionResetError("reset"), Response()])

    def opener(request, timeout):
        result = next(attempts)
        if isinstance(result, Exception):
            raise result
        return result

    fetch = library.LiveFetcher(sleep=pauses.append, opener=opener)
    assert fetch("https://svn.example.org/x") == b"ok"
    assert pauses == [5.0, 10.0]

    def not_found(request, timeout):
        raise library.urllib.error.HTTPError("u", 404, "Not Found", None, None)

    with pytest.raises(library.urllib.error.HTTPError) as raised:
        library.LiveFetcher(sleep=pauses.append, opener=not_found)("https://svn.example.org/x")
    # An HTTPError built with fp=None wraps a temporary file of its own; left to the garbage
    # collector it raises ResourceWarning, which the gate's filterwarnings=error turns into a
    # failure wherever collection runs late enough to land inside a test (Windows CI, 2026-11-26).
    raised.value.close()
    assert pauses == [5.0, 10.0], "a 404 is an answer, asked once"


# --------------------------------------------------------------------------------------------
# politeness: robots.txt, a pause per host, Retry-After

ROBOTS = "User-agent: *\nDisallow: /private/\nCrawl-delay: 3\n"


class Robots:
    """robots.txt answers per origin; every origin asked is recorded."""

    def __init__(self, answers: dict[str, tuple[int, str]]):
        self.answers: dict[str, tuple[int, str]] = answers
        self.asked: list[str] = []

    def __call__(self, url: str) -> tuple[int, str]:
        self.asked.append(url)
        return next((a for origin, a in self.answers.items() if url.startswith(origin)), (404, ""))


class Clock:
    def __init__(self):
        self.now: float = 100.0
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def test_a_batch_obeys_robots_txt_and_reads_it_once_per_host():
    robots = Robots({"https://a.example.org": (200, ROBOTS)})
    policy = library.Politeness(enforce=True, robots=robots)
    policy.admit("https://a.example.org/public/one")
    policy.admit("https://a.example.org/public/two")
    with pytest.raises(library.RobotsDisallowed, match="disallows"):
        policy.admit("https://a.example.org/private/x")
    assert robots.asked == ["https://a.example.org/robots.txt"]


@pytest.mark.parametrize(
    ("answer", "allowed"),
    [((404, ""), True), ((403, ""), True), ((503, ""), False), ((0, ""), False)],
    ids=["4xx-means-none", "403-is-a-4xx-too", "5xx-disallows", "no-answer-disallows"],
)
def test_robots_txt_status_follows_rfc_9309(answer, allowed):
    policy = library.Politeness(enforce=True, robots=Robots({"https://a.example.org": answer}))
    assert (policy.refusal("https://a.example.org/x") == "") is allowed


def test_a_named_url_that_is_closed_is_refused_until_the_caller_says_what_was_tried():
    robots = Robots({"https://a.example.org": (200, ROBOTS)})
    with pytest.raises(library.RobotsClosed, match="closed to robots"):
        library.Politeness(enforce=False, robots=robots).admit("https://a.example.org/private/x")

    notes: list[str] = []
    policy = library.Politeness(enforce=False, robots=robots, warn=notes.append, tried="two searches")
    policy.admit("https://a.example.org/public")
    assert not policy.overridden
    policy.admit("https://a.example.org/private/x")
    policy.admit("https://a.example.org/private/y")
    assert policy.overridden
    assert len(notes) == 1


@pytest.mark.parametrize("answer", [(503, ""), (0, "")], ids=["5xx", "no-answer"])
def test_a_named_url_is_still_asked_for_when_robots_txt_cannot_be_read(answer):
    robots = Robots({"https://a.example.org": answer})
    library.Politeness(enforce=False, robots=robots).admit("https://a.example.org/x")


class Site:
    """An opener for one site: robots.txt closes `/private/`, and every request is recorded."""

    def __init__(self):
        self.asked: list[str] = []

    def __call__(self, request: urllib.request.Request, timeout: float):
        self.asked.append(request.full_url)
        body = ROBOTS if request.full_url.endswith("/robots.txt") else "<main><p>Closed words.</p></main>"
        return CannedResponse(body.encode())

    def fetch(self, tried: str = ""):
        policy = library.Politeness(enforce=False, delay=0, sleep=lambda _: None, tried=tried)
        return library.LiveFetcher(opener=self, policy=policy)


CLOSED = "https://a.example.org/private/x"


def closed_args(store: Path, *extra: str):
    return library.build_parser().parse_args(["page", CLOSED, "--root", str(store), *extra])


@pytest.mark.parametrize("flags", [(), ("--render",)], ids=["direct", "render"])
def test_page_on_a_closed_url_asks_for_robots_txt_and_nothing_else(tmp_path, flags):
    store, site = make_store(tmp_path), Site()
    with pytest.raises(library.RobotsClosed):
        library.cmd_page(closed_args(store, *flags), FakeGit(), fetch=site.fetch().get, render=pytest.fail)
    assert site.asked == ["https://a.example.org/robots.txt"]
    assert not (store / "pages" / "a.example.org--x").exists()


def test_page_reads_a_closed_url_when_told_what_was_tried_and_records_it(tmp_path, capsys):
    store, site = make_store(tmp_path), Site()
    tried = "two searches, the publisher's own copy and the archive"
    args = closed_args(store, "--no-images", "--despite-robots", tried)
    library.cmd_page(args, FakeGit(), fetch=site.fetch(tried).get)
    capsys.readouterr()
    record = (store / "pages" / "a.example.org--x" / "SOURCE.md").read_text(encoding="utf-8")
    assert f"despite-robots: {tried}" in record
    assert CLOSED in site.asked


SHUT = Robots({"https://": (200, "User-agent: *\nDisallow: /\n")})


@pytest.mark.parametrize("api", sorted(library.DOCUMENTED_APIS))
def test_a_documented_api_is_open_and_nothing_beside_it_is(api):
    documentation, pause = library.DOCUMENTED_APIS[api]
    assert documentation.startswith("https://")
    clock = Clock()
    policy = library.Politeness(enforce=True, robots=SHUT, clock=clock, sleep=clock.sleep)
    url = f"https://{api}?q=1"
    policy.admit(url)
    policy.wait(url)
    policy.wait(url)
    assert clock.slept == [pause], "the pause its own terms ask for"
    for other in (f"https://{api}/more", f"https://other.{api}", f"https://{api.split('/')[0]}/wiki/X"):
        with pytest.raises(library.RobotsDisallowed):
            policy.admit(other)


def test_mirroring_a_whole_site_does_not_use_the_documented_apis():
    policy = library.polite_fetcher(batch=True, documented=False).policy
    assert policy is not None
    policy.robots_txt = SHUT
    with pytest.raises(library.RobotsDisallowed):
        policy.admit("https://en.wikipedia.org/w/api.php?action=query")


def test_figures_robots_txt_keeps_out_are_named_in_the_entry(tmp_path, capsys):
    html = '<main><p>Words.</p><img src="/private/a.png" alt="a"></main>'
    asked: list[str] = []

    def opener(request: urllib.request.Request, timeout: float):
        asked.append(request.full_url)
        return CannedResponse((ROBOTS if request.full_url.endswith("/robots.txt") else html).encode())

    policy = library.Politeness(enforce=False, delay=0, sleep=lambda _: None)
    fetch = library.LiveFetcher(opener=opener, policy=policy).get
    store = make_store(tmp_path)
    args = library.build_parser().parse_args(["page", "https://a.example.org/post", "--root", str(store)])
    library.cmd_page(args, FakeGit(), fetch=fetch)
    capsys.readouterr()
    record = (store / "pages" / "a.example.org--post" / "SOURCE.md").read_text(encoding="utf-8")
    assert "images-closed: https://a.example.org/private/a.png" in record
    assert "https://a.example.org/private/a.png" not in asked


def test_one_entry_refreshed_despite_robots_records_why(tmp_path, capsys):
    store, site = make_store(tmp_path), Site()
    library.cmd_page(closed_args(store, "--no-images", "--despite-robots", "first"), FakeGit(), site.fetch("first").get)
    argv = ["update", "--pages", "a.example.org--x", "--root", str(store), "--despite-robots", "searched again"]
    library.cmd_update_pages(library.build_parser().parse_args(argv), FakeGit(), site.fetch("searched again").get)
    capsys.readouterr()
    record = (store / "pages" / "a.example.org--x" / "SOURCE.md").read_text(encoding="utf-8")
    assert "despite-robots: searched again" in record


@pytest.mark.parametrize(
    "argv",
    [
        ["page", CLOSED, "--despite-robots", "  "],
        ["page", "--from-list", "urls.txt", "--despite-robots", "searched"],
    ],
    ids=["empty-reason", "a-list"],
)
def test_the_override_wants_words_and_one_page(tmp_path, capsys, argv):
    assert library.main([*argv, "--root", str(make_store(tmp_path))], FakeGit()) == 1
    assert "--despite-robots" in capsys.readouterr().err


@pytest.mark.parametrize(
    "argv",
    [["page", CLOSED], ["api", "hn", "x"], ["asset", CLOSED, "--license", "CC0"], ["discover", CLOSED]],
    ids=["page", "api", "asset", "discover"],
)
def test_a_closed_url_has_its_own_exit_code_and_text(tmp_path, capsys, monkeypatch, argv):
    asked: list[str] = []

    def closed_to_everyone(self, url: str) -> tuple[int, str]:
        asked.append(url)
        return 200, "User-agent: *\nDisallow: /\n"

    monkeypatch.setattr(library.LiveFetcher, "robots_txt", closed_to_everyone)
    store = make_store(tmp_path)
    assert library.main([*argv, "--root", str(store)], FakeGit()) == library.ROBOTS_CLOSED
    err = capsys.readouterr().err
    assert err.startswith("closed to robots: https://")
    assert "--despite-robots" in err
    assert len(asked) == 1
    assert not [*store.glob("pages/*"), *store.glob("assets/*")]


def test_requests_to_one_host_are_spaced_by_its_crawl_delay_and_other_hosts_wait_for_nothing():
    clock = Clock()
    robots = Robots({"https://a.example.org": (200, ROBOTS)})
    policy = library.Politeness(enforce=True, robots=robots, clock=clock, sleep=clock.sleep)
    policy.wait("https://a.example.org/1")
    policy.wait("https://b.example.org/1")
    policy.wait("https://a.example.org/2")
    policy.wait("https://b.example.org/2")
    assert clock.slept == [3.0], "a waits out its Crawl-delay; b's own second had passed meanwhile"


@pytest.mark.parametrize(
    ("status", "header", "attempt", "expected"),
    [
        (429, "7", 1, 7.0),
        (503, "4", 1, 4.0),
        (429, "", 1, 10.0),
        (503, "", 1, None),
        (429, "3600", 1, None),
        (429, "7", 3, None),
        (404, "7", 1, None),
    ],
    ids=[
        "429-seconds",
        "503-seconds",
        "429-no-header-backs-off",
        "503-no-header-gives-up",
        "too-long",
        "no-retries-left",
        "not-a-pause",
    ],
)
def test_retry_after_is_a_pause_only_when_the_server_names_a_short_one(status, header, attempt, expected):
    assert library.Politeness(enforce=True).retry_after(status, header, attempt) == expected


def test_a_polite_fetcher_waits_out_a_429_and_says_whether_a_person_named_the_url():
    seen: list[str] = []
    answers = iter(
        [
            library.urllib.error.HTTPError("u", 429, "Too Many Requests", {"Retry-After": "2"}, None),
            CannedResponse(b"<p>ok</p>"),
        ]
    )

    def opener(request: urllib.request.Request, timeout: float):
        if request.full_url.endswith("/robots.txt"):
            raise library.urllib.error.HTTPError(request.full_url, 404, "Not Found", None, None)
        seen.append(str(request.get_header("User-agent")))
        answer = next(answers)
        if isinstance(answer, Exception):
            raise answer
        return answer

    clock = Clock()
    policy = library.Politeness(enforce=True, delay=0, clock=clock, sleep=clock.sleep)
    fetch = library.LiveFetcher(opener=opener, policy=policy, sleep=clock.sleep, user_agent=library.AUTONOMOUS_AGENT)
    assert fetch.get("https://a.example.org/page").text == "<p>ok</p>"
    assert clock.slept == [2.0]
    assert seen == [library.AUTONOMOUS_AGENT] * 2
    assert "(Autonomous;" in library.AUTONOMOUS_AGENT
    assert "(User-Specified;" in library.USER_AGENT
    assert library.polite_fetcher(batch=False).user_agent == library.USER_AGENT
    assert library.polite_fetcher(batch=True, autonomous=True).policy.enforce


def test_a_redirect_is_asked_about_before_it_is_followed():
    policy = library.Politeness(enforce=True, robots=Robots({"https://b.example.org": (200, ROBOTS)}))
    handler = library.PoliteRedirect(policy)
    request = urllib.request.Request("https://a.example.org/go")
    with pytest.raises(library.RobotsDisallowed):
        handler.redirect_request(request, None, 302, "Found", {}, "https://b.example.org/private/x")
    assert handler.redirect_request(request, None, 302, "Found", {}, "https://b.example.org/public") is not None


def test_cite_check_does_not_call_a_url_robots_txt_forbids_invented(tmp_path, capsys):
    store = make_store(tmp_path)
    note = tmp_path / "note.md"
    note.write_text("https://drifters-dev.net/private/x\n", encoding="utf-8")

    def forbidden(url: str):
        raise library.RobotsDisallowed(f"robots.txt disallows it for automated clients; skipped ({url})")

    args = library.build_parser().parse_args(["cite-check", str(note), "--root", str(store)])
    payload = library.cmd_cite_check(args, FakeGit(), fetch=forbidden)
    capsys.readouterr()
    assert payload["urls"][0]["class"] == "disallowed"
    assert payload["exit"] == 0


PAGE = "https://art.example.org/content/one-bit-tileset-16x24"
SHEET = "https://art.example.org/files/creatures.png"
PACK = "https://art.example.org/files/pack.zip"


def asset_args(store: Path, *extra: str):
    argv = ["asset", SHEET, PACK, "--page", PAGE, "--license", "CC-BY 4.0", "--root", str(store)]
    return library.build_parser().parse_args([*argv, *extra])


PAGE_HTML = b"<html>One-bit tileset. License: CC-BY 4.0</html>"


def asset_pages() -> dict[str, bytes]:
    return {
        PAGE: PAGE_HTML,
        SHEET: BINARY,
        PACK: zip_bytes({"pack/tiles/wall.png": BINARY, "pack/readme.txt": TEXT, "pack/extra.zip": zip_bytes({})}),
    }


def test_asset_keeps_every_byte_unpacks_archives_and_records_the_licence(tmp_path, capsys):
    """The opposite of every other entry: an image is exactly what this kind is kept for."""
    store = make_store(tmp_path)
    payload = library.cmd_asset(asset_args(store), FakeGit(), fetch=FakeSvn(asset_pages()))
    capsys.readouterr()
    entry = store / "assets" / "art.example.org--one-bit-tileset-16x24"

    assert payload["name"] == entry.name, "named <host>--<last segment of the page>"
    assert (entry / "creatures.png").read_bytes() == BINARY
    assert (entry / "pack" / "tiles" / "wall.png").read_bytes() == BINARY, "the wrapper folder is hoisted"
    assert (entry / "pack" / "extra.zip").is_file(), "an archive inside a pack is kept as it is"
    assert not (entry / "pack.zip").exists()
    source = (entry / "SOURCE.md").read_text(encoding="utf-8")
    assert f"url: {PAGE}" in source
    assert "kind: asset-pack" in source
    assert "license: CC-BY 4.0" in source
    assert f"downloads: {SHEET} {PACK}" in source
    assert "text-only" not in source
    assert library.check_entry(FakeGit(), store, entry)["findings"] == []


def manifest_rows(entry: Path) -> dict[str, list[str]]:
    lines = (entry / "MANIFEST.tsv").read_text(encoding="utf-8").splitlines()
    assert lines[0] == "path\tbytes\tsha256\torigin"
    return {line.split("\t")[0]: line.split("\t")[1:] for line in lines[1:]}


def test_asset_records_every_file_s_origin_and_hash_and_keeps_the_page(tmp_path, capsys):
    """Asked for 2026-11-28: a clear record of origin for everything, to trace what was used."""
    store = make_store(tmp_path)
    library.cmd_asset(asset_args(store), FakeGit(), fetch=FakeSvn(asset_pages()))
    capsys.readouterr()
    entry = store / "assets" / "art.example.org--one-bit-tileset-16x24"
    rows = manifest_rows(entry)

    assert set(rows) == {"creatures.png", "pack/tiles/wall.png", "pack/readme.txt", "pack/extra.zip"}
    size, digest, origin = rows["creatures.png"]
    assert size == str(len(BINARY))
    assert digest == library.hashlib.sha256(BINARY).hexdigest()
    assert origin == SHEET
    assert rows["pack/tiles/wall.png"][2] == f"{PACK}, unpacked from pack.zip"
    assert (entry / "_origin" / "page.html").read_bytes() == PAGE_HTML, "the licence wording as it was"


def test_asset_keep_archives_stores_the_archive_unopened(tmp_path, capsys):
    store = make_store(tmp_path)
    library.cmd_asset(asset_args(store, "--keep-archives"), FakeGit(), fetch=FakeSvn(asset_pages()))
    capsys.readouterr()
    entry = store / "assets" / "art.example.org--one-bit-tileset-16x24"
    assert (entry / "pack.zip").is_file()
    assert not (entry / "pack").exists()


def test_asset_records_failures_and_resume_fetches_only_what_is_missing(tmp_path, capsys):
    store = make_store(tmp_path)
    with pytest.raises(library.LibraryError, match="--resume"):
        library.cmd_asset(asset_args(store), FakeGit(), fetch=FakeSvn(asset_pages(), flaky={PACK}))
    entry = store / "assets" / "art.example.org--one-bit-tileset-16x24"
    assert (entry / "creatures.png").is_file()
    assert (entry / "SOURCE.md").is_file()

    with pytest.raises(library.LibraryError, match="already exists"):
        library.cmd_asset(asset_args(store), FakeGit(), fetch=FakeSvn(asset_pages()))

    again = FakeSvn(asset_pages())
    payload = library.cmd_asset(asset_args(store, "--resume"), FakeGit(), fetch=again)
    capsys.readouterr()
    assert again.calls == [PACK]
    assert (entry / "pack" / "readme.txt").is_file()
    assert payload["failed"] == []


def test_asset_refuses_a_pack_member_that_would_land_outside_the_entry(tmp_path, capsys):
    store = make_store(tmp_path)
    pages = {PAGE: PAGE_HTML, SHEET: BINARY, PACK: zip_bytes({"../escape.png": BINARY})}
    with pytest.raises(library.LibraryError):
        library.cmd_asset(asset_args(store), FakeGit(), fetch=FakeSvn(pages))
    capsys.readouterr()
    assert not (store / "assets" / "escape.png").exists()


def test_asset_dry_run_fetches_nothing(tmp_path, capsys):
    store = make_store(tmp_path)
    fetch = FakeSvn(asset_pages())
    payload = library.cmd_asset(asset_args(store, "--dry-run"), FakeGit(), fetch=fetch)
    capsys.readouterr()
    assert fetch.calls == []
    assert "license: CC-BY 4.0" in payload["provenance"]
    assert not (store / "assets" / "art.example.org--one-bit-tileset-16x24").exists()


def test_asset_stores_files_already_downloaded_and_records_no_local_path(tmp_path, capsys):
    """What `browser_download.py` hands over: files on disk, from a page with no direct link."""
    store = make_store(tmp_path)
    staged = tmp_path / "staged"
    staged.mkdir()
    (staged / "pack.zip").write_bytes(zip_bytes({"pack/sheet.png": BINARY}))
    signed = "https://cdn.example.org/pack.zip?sig=abc"
    (staged / "pack.zip.origin.json").write_text(f'{{"download_url": "{signed}"}}', encoding="utf-8")
    (staged / "single.png").write_bytes(BINARY)
    (staged / "page.html").write_bytes(PAGE_HTML)
    argv = ["asset", str(staged / "pack.zip"), str(staged / "single.png"), "--page", PAGE, "--license", "CC0"]
    args = library.build_parser().parse_args([*argv, "--root", str(store)])
    fetch = FakeSvn({})
    payload = library.cmd_asset(args, FakeGit(), fetch=fetch)
    capsys.readouterr()
    entry = store / "assets" / "art.example.org--one-bit-tileset-16x24"

    assert (entry / "pack" / "sheet.png").read_bytes() == BINARY
    assert (entry / "single.png").read_bytes() == BINARY
    assert payload["files"] == ["pack.zip", "single.png"]
    source = (entry / "SOURCE.md").read_text(encoding="utf-8")
    assert str(staged) not in source, "a local path names this machine, not the source"
    assert "downloads:" not in source
    assert "2 file(s) downloaded from the page through a browser" in source

    rows = manifest_rows(entry)
    assert rows["pack/sheet.png"][2] == f"browser download {signed}, unpacked from pack.zip"
    assert "no origin record" in rows["single.png"][2]
    assert str(staged) not in (entry / "MANIFEST.tsv").read_text(encoding="utf-8")
    assert (entry / "_origin" / "pack.zip.origin.json").is_file()
    assert (entry / "_origin" / "page.html").read_bytes() == PAGE_HTML
    assert fetch.calls == [], "the browser's own snapshot is kept, not a later fetch"


def test_check_reports_an_asset_entry_whose_files_drifted_from_its_manifest(tmp_path, capsys):
    store = make_store(tmp_path)
    library.cmd_asset(asset_args(store), FakeGit(), fetch=FakeSvn(asset_pages()))
    capsys.readouterr()
    entry = store / "assets" / "art.example.org--one-bit-tileset-16x24"
    (entry / "added-by-hand.png").write_bytes(BINARY)
    (entry / "creatures.png").write_bytes(BINARY + b"edited")

    findings = library.check_entry(FakeGit(), store, entry)["findings"]
    assert any("not in MANIFEST.tsv" in f for f in findings)
    assert any("changed size" in f for f in findings)

    args = library.build_parser().parse_args(["manifest", entry.name, "--verify", "--root", str(store)])
    assert library.cmd_manifest(args, FakeGit())["records"][0]["changed"] == ["creatures.png"]


def test_manifest_backfills_an_old_entry_inferring_origins_from_its_downloads(tmp_path, capsys):
    """Entries stored before manifests existed: their `downloads` field still says where each came from."""
    store = make_store(tmp_path)
    entry = store / "assets" / "art.example.org--old"
    (entry / "pack" / "tiles").mkdir(parents=True)
    (entry / "creatures.png").write_bytes(BINARY)
    (entry / "pack" / "tiles" / "wall.png").write_bytes(BINARY)
    (entry / "mystery.png").write_bytes(BINARY)
    (entry / "SOURCE.md").write_text(
        f"url: {PAGE}\nkind: asset-pack\nref: r\nfetched: f\nlicense: CC0\ndownloads: {SHEET} {PACK}\n",
        encoding="utf-8",
    )
    assert any("no MANIFEST.tsv" in f for f in library.check_entry(FakeGit(), store, entry)["findings"])

    args = library.build_parser().parse_args(["manifest", entry.name, "--capture-page", "--root", str(store)])
    library.cmd_manifest(args, FakeGit(), fetch=FakeSvn({PAGE: PAGE_HTML}))
    capsys.readouterr()
    rows = manifest_rows(entry)

    assert rows["creatures.png"][2] == SHEET
    assert rows["pack/tiles/wall.png"][2] == f"{PACK}, unpacked from pack.zip"
    assert rows["mystery.png"][2] == library.UNRECORDED
    assert len(list((entry / "_origin").glob("page-captured-*.html"))) == 1, "dated, not passed off as the original"
    findings = library.check_entry(FakeGit(), store, entry)["findings"]
    assert findings == ["1 file(s) have no recorded origin (stored before origins were tracked)"]


def test_asset_from_a_file_needs_the_page_and_an_existing_file(tmp_path):
    store = make_store(tmp_path)
    real = tmp_path / "a.png"
    real.write_bytes(BINARY)
    parse = library.build_parser().parse_args
    with pytest.raises(library.LibraryError, match="--page"):
        library.cmd_asset(parse(["asset", str(real), "--license", "CC0", "--root", str(store)]), FakeGit())
    with pytest.raises(library.LibraryError, match="neither a web URL nor a file"):
        library.cmd_asset(
            parse(["asset", str(tmp_path / "nope.png"), "--page", PAGE, "--license", "CC0", "--root", str(store)]),
            FakeGit(),
        )


def test_an_asset_pack_without_a_licence_is_a_finding_and_provenance_refuses_one(tmp_path):
    store = make_store(tmp_path)
    entry = store / "assets" / "example.org--pack"
    entry.mkdir()
    (entry / "SOURCE.md").write_text("url: u\nkind: asset-pack\nref: r\nfetched: f\n", encoding="utf-8")
    assert any("license" in f for f in library.check_entry(FakeGit(), store, entry)["findings"])

    args = library.build_parser().parse_args(
        ["provenance", str(entry), "--url", "u", "--kind", "asset-pack", "--root", str(store)]
    )
    with pytest.raises(library.LibraryError, match="--license"):
        library.cmd_provenance(args, FakeGit())


# --------------------------------------------------------------------------------------------
# page --from-list: one entry per URL, hosts in parallel, failures kept for a rerun


def test_a_list_plan_skips_repeats_and_refuses_a_second_url_for_one_entry_name():
    plan = library._plan_list(
        [
            "https://example.org/a",
            "https://example.org/a#section",  # the same page
            "https://example.org/other/a",  # another page, same last segment, same entry name
            "not a url",
        ]
    )
    states = [why.partition(":")[0] for _, why in plan]
    assert states == ["", "skipped", "failed", "failed"]


def test_a_url_list_skips_blank_lines_and_comments(tmp_path):
    listed = tmp_path / "urls.txt"
    listed.write_text("# games\nhttps://example.org/a\n\n  https://example.org/b  \n", encoding="utf-8")
    assert library.read_url_list(listed) == ["https://example.org/a", "https://example.org/b"]


def test_a_list_saves_each_page_writes_its_failures_and_resumes(tmp_path, capsys):
    store = make_store(tmp_path)
    listed = tmp_path / "reading.txt"
    listed.write_text("https://one.example/post\nhttps://two.example/gone\n", encoding="utf-8")
    web = FakeWeb({"one.example/post": ARTICLE_HTML.encode()})
    parse = library.build_parser().parse_args
    args = parse(["page", "--from-list", str(listed), "--no-render", "--no-archive", "--root", str(store)])
    payload = library.cmd_page_list(args, FakeGit(), fetch=web)
    capsys.readouterr()

    assert [p["state"] for p in payload["pages"]] == ["saved", "failed"]
    assert (store / "pages" / "one.example--post" / "SOURCE.md").is_file()
    failures = Path(payload["failures_file"])
    assert "https://two.example/gone" in failures.read_text(encoding="utf-8")
    assert payload["exit"] == 1

    again = parse(["page", "--from-list", str(listed), "--resume", "--no-render", "--no-archive", "--root", str(store)])
    second = library.cmd_page_list(again, FakeGit(), fetch=web)
    capsys.readouterr()
    assert [p["state"] for p in second["pages"]] == ["skipped", "failed"]


def test_map_counts_files_and_tokens_per_directory_and_finds_the_landmarks(tmp_path, capsys):
    store = make_store(tmp_path)
    entry = make_clone(store, "github.com--a--game")
    (entry / "README.md").write_text("x" * 400, encoding="utf-8")
    (entry / "LICENSE").write_text("MIT", encoding="utf-8")
    (entry / "src" / "engine").mkdir(parents=True)
    (entry / "src" / "engine" / "main.c").write_text("y" * 800, encoding="utf-8")
    (entry / "tests").mkdir()
    (entry / "tests" / "test_main.c").write_text("z" * 40, encoding="utf-8")
    (entry / "art").mkdir()
    (entry / "art" / "ship.png").write_bytes(BINARY)
    (entry / ".git" / "HEAD").write_text("ref: refs/heads/main", encoding="utf-8")

    args = library.build_parser().parse_args(["map", "github.com--a--game", "--root", str(store)])
    payload = library.cmd_map(args, FakeGit())
    capsys.readouterr()

    tree = {row["path"]: row for row in payload["tree"]}
    assert tree["."]["files"] == 6, "five files and SOURCE.md; .git is never counted"
    assert tree["src"]["tokens"] == 200
    assert tree["src/engine"]["tokens"] == 200
    assert tree["art"]["tokens"] == 0
    assert tree["art"]["binary"] == len(BINARY)
    assert payload["landmarks"] == {
        "readme": ["README.md"],
        "licence": ["LICENSE"],
        "docs": [],
        "tests": ["tests"],
    }


def test_map_needs_one_entry_by_that_name(tmp_path):
    store = make_store(tmp_path)
    args = library.build_parser().parse_args(["map", "nothing-here", "--root", str(store)])
    with pytest.raises(library.LibraryError, match="no such entry"):
        library.cmd_map(args, FakeGit())


def test_page_takes_a_url_or_a_list_never_both(tmp_path):
    parse = library.build_parser().parse_args
    both = parse(["page", "https://example.org/a", "--from-list", "x.txt", "--root", str(tmp_path)])
    with pytest.raises(library.LibraryError, match="takes no URL"):
        library._page_command(both, FakeGit())
    with pytest.raises(library.LibraryError, match="pass a URL"):
        library._page_command(parse(["page", "--root", str(tmp_path)]), FakeGit())


# --------------------------------------------------------------------------------------------
# Found by the 2026-12-10 audit of research-library, a retired plan read back by `plans.py archive`:
# `--show 2026-12-10-research-library-improvements-from-a-three-way-review.md`.


def test_entry_name_drops_a_browser_url_s_query_and_fragment_and_reads_any_scheme_case():
    assert library.entry_name("https://github.com/encode/httpx?tab=readme-ov-file") == "github.com--encode--httpx"
    assert library.entry_name("https://github.com/encode/httpx#readme") == "github.com--encode--httpx"
    assert library.entry_name("HTTPS://github.com/encode/httpx") == "github.com--encode--httpx"


@pytest.mark.parametrize(
    ("url", "name"),
    [
        ("https://github.com/astral-sh/ruff/tree/main/crates", "github.com--astral-sh--ruff"),
        ("https://github.com/astral-sh/ruff/blob/main/README.md", "github.com--astral-sh--ruff"),
        ("https://codeberg.org/forgejo/forgejo/src/branch/forgejo", "codeberg.org--forgejo--forgejo"),
        ("https://gitlab.com/group/sub/proj/-/tree/main/src", "gitlab.com--group--sub--proj"),
        (
            "https://gitlab.gnome.org/GNOME/gnome-shell/-/blob/main/js/ui/main.js",
            "gitlab.gnome.org--GNOME--gnome-shell",
        ),
        ("https://gitlab.com/group/sub/proj", "gitlab.com--group--sub--proj"),  # a subgroup keeps every segment
    ],
)
def test_entry_name_reads_the_repository_out_of_a_view_of_it(url: str, name: str):
    """A browser's copy of a file or folder names a view of the repo; the entry is the repo."""
    assert library.entry_name(url) == name


@pytest.mark.parametrize(
    ("url", "clone"),
    [
        ("https://github.com/astral-sh/ruff/tree/main/crates", "https://github.com/astral-sh/ruff"),
        ("https://gitlab.com/group/sub/proj/-/blob/main/x.py", "https://gitlab.com/group/sub/proj"),
        ("https://github.com/encode/httpx.git", "https://github.com/encode/httpx.git"),  # already a repo
        ("https://github.com/encode/httpx?tab=readme", "https://github.com/encode/httpx"),
        ("git@github.com:encode/httpx.git", "git@github.com:encode/httpx.git"),
    ],
)
def test_add_clones_the_repository_a_browser_url_views(url: str, clone: str):
    assert library.repository_url(url) == clone


def test_size_gate_asks_about_a_github_repo_whose_own_name_has_a_double_dash():
    calls = []

    def runner(argv, cwd=None):
        calls.append(argv)
        return library.Ran(tuple(argv), 0, "999999", "")

    assert library.reported_size_mb(runner, "https://github.com/owner/foo--bar") == 977
    assert calls[0][2] == "repos/owner/foo--bar"
    # A view of a repo is asked about as the repo it views (since 2026-12-10; it was skipped before).
    assert library.reported_size_mb(runner, "https://github.com/owner/repo/tree/main") == 977
    assert calls[-1][2] == "repos/owner/repo"


def test_provenance_refuses_a_file_outside_the_library(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside.bin"
    outside.write_bytes(b"x")
    argv = ["provenance", str(outside), "--url", "https://e.org/x", "--kind", "site-mirror", "--root", str(root)]
    assert library.main(argv) == 1
    assert not (tmp_path / "outside.bin.source.md").exists()


def test_provenance_is_written_with_lf_on_every_os(tmp_path):
    root = tmp_path / "root"
    (root / "docs").mkdir(parents=True)
    (root / "docs" / "x.pdf").write_bytes(b"%PDF")
    argv = ["provenance", "docs/x.pdf", "--url", "https://e.org/x.pdf", "--kind", "site-mirror", "--root", str(root)]
    assert library.main(argv) == 0
    assert b"\r\n" not in (root / "docs" / "x.pdf.source.md").read_bytes()


@pytest.mark.parametrize("name", ["../../../escaped", "a/b", "..", "C:evil"])
def test_unpack_refuses_a_name_that_is_not_one_directory(tmp_path, name):
    root = tmp_path / "a" / "b" / "root"
    root.mkdir(parents=True)
    archive = tmp_path / "src.tar"
    with tarfile.open(archive, "w") as tar:
        data = b"print('hi')\n"
        info = tarfile.TarInfo("pkg/main.py")
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
    argv = ["unpack", str(archive), "--name", name, "--url", "u", "--ref", "1", "--root", str(root)]
    assert library.main(argv) == 1
    assert not (tmp_path / "a" / "escaped").exists()


def test_unpack_of_a_truncated_targz_leaves_nothing_behind(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for i in range(30):
            data = (str(i) * 40000).encode()
            info = tarfile.TarInfo(f"pkg/f{i}.txt")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    archive = tmp_path / "cut.tar.gz"
    archive.write_bytes(buf.getvalue()[: len(buf.getvalue()) // 2])
    assert library.main(["unpack", str(archive), "--name", "cut", "--url", "u", "--ref", "1", "--root", str(root)]) == 1
    assert not (root / "docs" / "cut").exists()


def test_page_from_list_dry_run_reports_and_removes_nothing(tmp_path, capsys):
    root = tmp_path / "root"
    interrupted = root / "pages" / "h.example--a"
    interrupted.mkdir(parents=True)
    (interrupted / "page.html").write_text("<p>half</p>", encoding="utf-8")
    listing = tmp_path / "urls.txt"
    listing.write_text("https://h.example/a\nhttps://h.example/b\n", encoding="utf-8")
    library.main(["page", "--from-list", str(listing), "--dry-run", "--root", str(root)])
    assert "Traceback" not in capsys.readouterr().err
    assert (interrupted / "page.html").is_file()


def test_manifest_with_no_assets_directory_and_verify_with_no_manifest(tmp_path, capsys):
    root = tmp_path / "root"
    root.mkdir()
    assert library.main(["manifest", "--root", str(root)]) == 0
    entry = root / "assets" / "h--p"
    entry.mkdir(parents=True)
    (entry / "SOURCE.md").write_text(
        "url: https://h/p\nkind: asset-pack\nref: x\nfetched: 2026-01-01\nlicense: CC0\n", encoding="utf-8"
    )
    assert library.main(["manifest", "h--p", "--verify", "--root", str(root)]) == 0
    assert "no MANIFEST.tsv to verify" in capsys.readouterr().out


def test_decode_text_reads_a_utf16_byte_order_mark():
    assert library.decode_text(b"\xff\xfe" + "<p>café</p>".encode("utf-16-le")) == "<p>café</p>"
    assert library.decode_text(b"\xfe\xff" + "<p>café</p>".encode("utf-16-be")) == "<p>café</p>"


def test_clean_url_keeps_an_ipv6_literal_s_brackets():
    assert library.clean_url("http://[::1]:8000/page") == "http://[::1]:8000/page"


def test_svn_resume_after_the_tree_moved_names_the_stranded_entry(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    state = {"rev": "10", "fail": True}

    def fetch(url):
        if url.endswith("/trunk/"):
            listing = '<li><a href="a.c">a.c</a></li><li><a href="b.c">b.c</a></li>'
            return f"<h2>Revision {state['rev']}: /trunk</h2><ul>{listing}</ul>".encode()
        if url.endswith("b.c") and state["fail"]:
            raise OSError("connection dropped")
        return b"int x;\n"

    argv = ["svn", "https://svn.example.org/repo/trunk/", "--root", str(root), "--json"]
    with pytest.raises(library.LibraryError):
        library.cmd_svn(library.build_parser().parse_args(argv), library.LiveRunner(), fetch=fetch)
    state.update(rev="11", fail=False)
    with pytest.raises(library.LibraryError, match=r"left svn\.example\.org--repo--trunk-r10 unfinished"):
        library.cmd_svn(library.build_parser().parse_args([*argv, "--resume"]), library.LiveRunner(), fetch=fetch)
    assert [p.name for p in (root / "docs").iterdir()] == ["svn.example.org--repo--trunk-r10"]


def _crlf_library(tmp_path: Path) -> Path:
    """A store as an older version left it on Windows: its own text CRLF, what it kept as it came
    carrying CRLF too, which must survive untouched."""
    store = make_store(tmp_path)
    clone = make_clone(store, "github.com--a--b", provenance=None)
    (clone / "notes.txt").write_bytes(b"clone content\r\n")
    (clone / "SOURCE.md").write_bytes(b"url: u\r\nkind: repo-clone\r\nref: r\r\nfetched: f\r\n")
    page = store / "pages" / "example.org--post"
    page.mkdir()
    (page / "SOURCE.md").write_bytes(b"url: https://example.org/post\r\nkind: site-mirror\r\n")
    (page / "page.txt").write_bytes(b"title\r\n\r\nbody\r\n")
    (page / "page.html").write_bytes(b"<p>as read\r\n</p>")
    asset = store / "assets" / "example.org--tiles"
    asset.mkdir()
    (asset / "MANIFEST.tsv").write_bytes(b"path\tbytes\tsha256\torigin\r\ntiles.txt\t3\tx\tu\r\n")
    (asset / "tiles.txt").write_bytes(b"a\r\n")
    (store / "INDEX.md").write_bytes(b"# index\r\n")
    return store


def test_fix_dry_run_lists_the_library_s_own_crlf_text_and_changes_nothing(tmp_path, capsys):
    store = _crlf_library(tmp_path)
    before = {p: p.read_bytes() for p in store.rglob("*") if p.is_file()}
    payload = library.cmd_fix(library.build_parser().parse_args(["fix", "--root", str(store)]), FakeGit())
    assert sorted(payload["crlf"]) == [
        "INDEX.md",
        "assets/example.org--tiles/MANIFEST.tsv",
        "pages/example.org--post/SOURCE.md",
        "pages/example.org--post/page.txt",
        "repos/github.com--a--b/SOURCE.md",
    ]
    assert {p: p.read_bytes() for p in store.rglob("*") if p.is_file()} == before
    assert "fix --apply" in capsys.readouterr().out


def test_fix_apply_converts_only_what_the_library_wrote(tmp_path):
    """page.html, a clone's files and an asset's files are kept as they came, CRLF and all."""
    store = _crlf_library(tmp_path)
    library.cmd_fix(library.build_parser().parse_args(["fix", "--root", str(store), "--apply"]), FakeGit())
    assert (store / "pages" / "example.org--post" / "page.txt").read_bytes() == b"title\n\nbody\n"
    assert library.crlf_files(store) == []
    assert (store / "pages" / "example.org--post" / "page.html").read_bytes() == b"<p>as read\r\n</p>"
    assert (store / "repos" / "github.com--a--b" / "notes.txt").read_bytes() == b"clone content\r\n"
    assert (store / "assets" / "example.org--tiles" / "tiles.txt").read_bytes() == b"a\r\n"


def test_check_reports_crlf_once_for_the_store(tmp_path, capsys):
    store = _crlf_library(tmp_path)
    payload = library.cmd_check(library.build_parser().parse_args(["check", "--root", str(store)]), FakeGit())
    assert payload["crlf"] == 5
    assert "library.py fix" in capsys.readouterr().out


# --------------------------------------------------------------------------------------------
# a package name as the source


@final
class _Registry:
    """Registry metadata in the shapes package_health reads, keyed by ecosystem and name."""

    def __init__(self, docs: dict[tuple[str, str], dict[str, object]]):
        self.docs = docs

    def pypi(self, name: str) -> dict[str, object]:
        return self.docs[("pypi", name)]

    def npm(self, name: str) -> dict[str, object]:
        return self.docs[("npm", name)]

    def crates(self, name: str) -> dict[str, object]:
        return self.docs[("crates", name)]


REGISTRY = _Registry(
    {
        ("pypi", "httpx"): {"info": {"project_urls": {"Source": "https://github.com/encode/httpx"}}},
        ("npm", "zod"): {"repository": {"type": "git", "url": "git+https://github.com/colinhacks/zod.git"}},
        ("pypi", "nosource"): {"info": {"project_urls": {}, "home_page": "https://example.org"}},
    }
)


@pytest.mark.parametrize(
    ("spec", "parts"),
    [
        ("pypi:httpx", ("pypi", "httpx", None)),
        ("npm:zod@3.22.0", ("npm", "zod", "3.22.0")),
        ("npm:@biomejs/biome@1.9.0", ("npm", "@biomejs/biome", "1.9.0")),
        ("npm:@biomejs/biome", ("npm", "@biomejs/biome", None)),
        ("crates:serde@1.0.200", ("crates", "serde", "1.0.200")),
    ],
)
def test_a_package_spec_reads_its_ecosystem_name_and_version(spec, parts):
    match = library.PACKAGE_SPEC.match(spec)
    assert match is not None
    assert (match["eco"], match["name"], match["version"]) == parts


def _cloning(git: "FakeGit", clones: list[list[str]]):
    def runner(argv, cwd=None):
        if argv[:2] == ["git", "clone"]:
            clones.append(list(argv))
            (Path(argv[-1]) / ".git").mkdir(parents=True)
            return library.Ran(tuple(argv), 0, "", "")
        return git(argv, cwd)

    return runner


def test_add_a_package_clones_the_repository_its_registry_names(tmp_path):
    store = make_store(tmp_path)
    clones: list[list[str]] = []
    git = FakeGit({"remote get-url origin": (0, "https://github.com/encode/httpx\n", "")})
    args = library.build_parser().parse_args(["add", "pypi:httpx", "--yes", "--root", str(store)])
    payload = library.cmd_add(args, _cloning(git, clones), transport=REGISTRY)
    assert clones[0][-2] == "https://github.com/encode/httpx"
    assert payload["name"] == "github.com--encode--httpx"
    written = (store / "repos" / "github.com--encode--httpx" / "SOURCE.md").read_text(encoding="utf-8")
    assert "package: pypi:httpx" in written
    assert "version:" not in written


def test_add_a_package_version_clones_its_tag_as_a_pinned_entry_of_its_own(tmp_path):
    store = make_store(tmp_path)
    clones: list[list[str]] = []
    git = FakeGit(
        {
            "ls-remote --tags": (0, "abc\trefs/tags/v3.21.4\ndef\trefs/tags/v3.22.0\n", ""),
            "remote get-url origin": (0, "https://github.com/colinhacks/zod\n", ""),
        }
    )
    args = library.build_parser().parse_args(["add", "npm:zod@3.22.0", "--yes", "--root", str(store)])
    payload = library.cmd_add(args, _cloning(git, clones), transport=REGISTRY)
    assert clones[0][clones[0].index("--branch") + 1] == "v3.22.0"
    assert payload["name"] == "github.com--colinhacks--zod@3.22.0"
    entry = store / "repos" / "github.com--colinhacks--zod@3.22.0"
    assert "version: 3.22.0" in (entry / "SOURCE.md").read_text(encoding="utf-8")
    assert library.recorded_version(entry) == "3.22.0"


def test_a_version_no_tag_names_is_refused_with_the_nearest_tags(tmp_path):
    store = make_store(tmp_path)
    git = FakeGit({"ls-remote --tags": (0, "abc\trefs/tags/zod-3.22.0-beta\n", "")})
    args = library.build_parser().parse_args(["add", "npm:zod@3.22.0", "--yes", "--root", str(store)])
    with pytest.raises(library.LibraryError, match=r"zod-3\.22\.0-beta"):
        library.cmd_add(args, git, transport=REGISTRY)


def test_a_package_whose_registry_names_no_repository_asks_for_the_url(tmp_path):
    store = make_store(tmp_path)
    args = library.build_parser().parse_args(["add", "pypi:nosource", "--root", str(store)])
    with pytest.raises(library.LibraryError, match="pass the repository's URL"):
        library.cmd_add(args, FakeGit(), transport=REGISTRY)


def test_a_pinned_entry_is_left_alone_by_update_and_not_reported_by_check(tmp_path, capsys):
    store = make_store(tmp_path)
    entry = make_clone(
        store,
        "github.com--colinhacks--zod@3.22.0",
        provenance="url: u\nkind: repo-clone\nref: v3.22.0\nfetched: f\npackage: npm:zod\nversion: 3.22.0\n",
    )
    git = FakeGit({"remote get-url origin": (0, "https://github.com/colinhacks/zod\n", "")})
    steps, why = library.refresh_plan(git, entry)
    assert steps is None
    assert "pinned to version 3.22.0" in why
    payload = library.cmd_check(library.build_parser().parse_args(["check", "--root", str(store)]), git)
    capsys.readouterr()
    assert payload["records"][0]["findings"] == []


# --------------------------------------------------------------------------------------------
# init: a machine with no library yet


def test_init_creates_the_library_its_buckets_and_an_empty_index(tmp_path, capsys):
    root = tmp_path / "research"
    payload = library.cmd_init(library.build_parser().parse_args(["init", "--root", str(root)]), FakeGit())
    out = capsys.readouterr().out
    assert all((root / bucket).is_dir() for bucket in library.BUCKETS)
    assert (root / "INDEX.md").is_file()
    assert payload["existed"] is False
    assert "created the research library" in out
    assert "RESEARCH_HOME" in out, "a non-default location says how to make it stick"


def test_init_on_an_existing_library_adds_only_what_is_missing(tmp_path, capsys):
    store = make_store(tmp_path)
    make_clone(store, "github.com--o--r")
    (store / "assets").rmdir()
    payload = library.cmd_init(library.build_parser().parse_args(["init", "--root", str(store)]), FakeGit())
    capsys.readouterr()
    assert payload["existed"] is True
    assert payload["created"] == ["assets"]
    assert (store / "repos" / "github.com--o--r").is_dir()


def test_init_dry_run_creates_nothing(tmp_path, capsys):
    root = tmp_path / "research"
    library.cmd_init(library.build_parser().parse_args(["init", "--root", str(root), "--dry-run"]), FakeGit())
    assert "would create" in capsys.readouterr().out
    assert not root.exists()


def test_a_missing_library_names_init(tmp_path):
    with pytest.raises(library.LibraryError, match=r"library\.py init"):
        library.store_root(str(tmp_path / "nowhere"))


# --------------------------------------------------------------------------------------------
# page images: the article's own figures, never the furniture


IMAGE_PAGE = (
    """<html><body>
<nav><img src="/logo.png" alt="site logo"></nav>
<div class="ad-banner"><img src="/banner.jpg" alt="buy now"></div>
<article>
<h1>How the hull is drawn</h1>
<p>The hull is drawn in three passes, which the figures below show one at a time. """
    + "Text. " * 80
    + """</p>
<figure><img src="figs/pass-1.png" alt="first pass"></figure>
<img srcset="figs/pass-2-small.png 400w, figs/pass-2-large.png 1200w" src="figs/pass-2-small.png" alt="second pass">
<img data-src="figs/pass-3.png" src="data:image/gif;base64,R0lGOD" alt="third pass">
<img src="https://pixel.wp.com/t.gif" width="1" height="1">
<img src="https://stats.doubleclick.net/ad.png" alt="ad">
<video src="figs/clip.mp4"></video>
<img src="figs/pass-1.png" alt="first pass again">
</article>
<aside class="related"><img src="/related-thumb.jpg" alt="another post"></aside>
</body></html>"""
)


def test_content_images_are_the_articles_figures_only():
    found = library.content_images(IMAGE_PAGE, "https://blog.example.org/posts/hull/")
    assert found == [
        ("https://blog.example.org/posts/hull/figs/pass-1.png", "first pass"),
        ("https://blog.example.org/posts/hull/figs/pass-2-large.png", "second pass"),
        ("https://blog.example.org/posts/hull/figs/pass-3.png", "third pass"),
    ]


@final
class ImageWeb:
    """The page, its images by URL, and anything else a 404."""

    def __init__(self, page: str, images: dict[str, tuple[bytes, str]]):
        self.page = page
        self.images = images
        self.calls: list[str] = []

    def __call__(self, url: str):
        self.calls.append(url)
        if url in self.images:
            body, kind = self.images[url]
            return library.Fetched(url, 200, body, kind)
        if url.endswith("/hull/"):
            return library.Fetched(url, 200, self.page.encode(), "text/html; charset=utf-8")
        return library.Fetched(url, 404, b"", "text/html")


def test_page_keeps_the_article_images_with_a_manifest_and_records_how_many(tmp_path, capsys):
    store = make_store(tmp_path)
    base = "https://blog.example.org/posts/hull/"
    web = ImageWeb(
        IMAGE_PAGE,
        {
            base + "figs/pass-1.png": (b"\x89PNG one", "image/png"),
            base + "figs/pass-2-large.png": (b"\x89PNG two", "image/png"),
            base + "figs/pass-3.png": (b"<html>not an image</html>", "text/html"),
        },
    )
    payload = library.cmd_page(page_args(store, base), FakeGit(), fetch=web)
    out = capsys.readouterr().out
    entry = store / "pages" / payload["name"]
    assert sorted(p.name for p in (entry / "images").iterdir()) == ["MANIFEST.tsv", "pass-1.png", "pass-2-large.png"]
    manifest = (entry / "images" / "MANIFEST.tsv").read_text(encoding="utf-8")
    assert f"pass-1.png\t{base}figs/pass-1.png\tfirst pass" in manifest
    assert "figures: 2" in (entry / "SOURCE.md").read_text(encoding="utf-8")
    assert "not an image (text/html)" in out
    assert not any(u.endswith((".mp4", "logo.png", "banner.jpg", "related-thumb.jpg")) for u in web.calls)
    assert library.check_entry(FakeGit(), store, entry)["findings"] == []


def test_no_images_fetches_only_the_page(tmp_path, capsys):
    store = make_store(tmp_path)
    base = "https://blog.example.org/posts/hull/"
    web = ImageWeb(IMAGE_PAGE, {})
    args = page_args(store, base)
    args.no_images = True
    payload = library.cmd_page(args, FakeGit(), fetch=web)
    capsys.readouterr()
    assert web.calls == [base]
    assert not (store / "pages" / payload["name"] / "images").exists()


def test_image_file_names_are_readable_unique_and_typed():
    taken: set[str] = set()
    assert library._image_file_name("https://x.org/a/fig.png?w=2", "image/png", taken) == "fig.png"
    assert library._image_file_name("https://y.org/b/fig.png", "image/png", taken) == "fig-2.png"
    assert library._image_file_name("https://x.org/img/12345", "image/jpeg", taken) == "12345.jpg"


# --------------------------------------------------------------------------------------------
# discover: a blog's posts from its feed and sitemap

BLOG_HOME = """<html><head>
<link rel="alternate" type="application/rss+xml" href="/blog/feed.xml">
</head><body>a blog</body></html>"""
BLOG_FEED = """<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>
<item><title>a</title><link>https://ex.org/blog/2024/a/</link></item>
<item><title>b</title><link>https://ex.org/blog/2023/b/</link></item>
</channel></rss>"""
SITEMAP_INDEX = """<?xml version="1.0"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<sitemap><loc>https://ex.org/posts.xml</loc></sitemap></sitemapindex>"""
SITEMAP_POSTS = """<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>https://ex.org/blog/2024/a/</loc></url>
<url><loc>https://ex.org/blog/2019/old/</loc></url>
<url><loc>https://ex.org/tags/python/</loc></url>
<url><loc>https://other.org/blog/x/</loc></url>
</urlset>"""


def blog_web() -> FakeWeb:
    return FakeWeb(
        {
            "robots.txt": b"User-agent: *\nSitemap: https://ex.org/sitemap_index.xml\n",
            "sitemap_index.xml": SITEMAP_INDEX.encode(),
            "posts.xml": SITEMAP_POSTS.encode(),
            "feed.xml": BLOG_FEED.encode(),
            "ex.org/blog/": BLOG_HOME.encode(),
        }
    )


def discover_args(url: str, **extra: object) -> argparse.Namespace:
    return argparse.Namespace(**{"url": url, "prefix": None, "out": None, "limit": None, "json": True, **extra})


def test_discover_takes_the_feed_and_the_sitemap_under_the_posts_shared_prefix():
    """The feed names the recent posts and the shape of a post's URL; the sitemap names the old ones.
    Tag pages and other hosts in the sitemap are not posts."""
    found = library.cmd_discover(discover_args("https://ex.org/blog/"), FakeGit(), fetch=blog_web())
    assert found["feed"] == "https://ex.org/blog/feed.xml"
    assert found["prefix"] == "/blog/"
    assert found["posts"] == [
        "https://ex.org/blog/2024/a/",
        "https://ex.org/blog/2023/b/",
        "https://ex.org/blog/2019/old/",
    ]


def test_discover_writes_the_list_page_from_list_reads(tmp_path):
    out = tmp_path / "posts.txt"
    library.cmd_discover(discover_args("https://ex.org/blog/", out=str(out), limit=2), FakeGit(), fetch=blog_web())
    assert out.read_text(encoding="utf-8") == "https://ex.org/blog/2024/a/\nhttps://ex.org/blog/2023/b/\n"


def test_discover_says_so_when_a_site_has_neither_feed_nor_sitemap():
    found = library.cmd_discover(
        discover_args("https://ex.org/blog/"), FakeGit(), fetch=FakeWeb({"ex.org/blog/": b"<p>hi</p>"})
    )
    assert found["posts"] == []
    assert any("no feed and no sitemap" in note for note in found["notes"])


def test_shared_prefix_is_a_folder_never_part_of_a_name():
    assert library._shared_prefix(["https://x/blog/a/", "https://x/blog/b/"]) == "/blog/"
    assert library._shared_prefix(["https://x/2024/a", "https://x/2023/b"]) == "/"
    assert library._shared_prefix(["https://x/posts/alpha", "https://x/posts/alps"]) == "/posts/"


def test_discover_pages_a_wordpress_feed_when_no_sitemap_lists_the_posts():
    """A feed is capped at its newest posts; WordPress serves the rest as `?paged=2`, `?paged=3`."""

    def feed(*slugs: str) -> bytes:
        items = "".join(f"<item><title>{s}</title><link>https://wp.org/blog/{s}/</link></item>" for s in slugs)
        return f'<rss version="2.0"><channel><generator>https://wordpress.org/?v=6.7</generator>{items}</channel></rss>'.encode()

    web = FakeWeb(
        {
            "robots.txt": b"Sitemap: {{ site.url }}/sitemap.xml\n",
            "feed/?paged=2": feed("c", "d"),
            "feed/?paged=3": feed("c", "d"),
            "blog/feed/": feed("a", "b"),
            "wp.org/blog/": b'<link rel="alternate" type="application/rss+xml" href="/blog/feed/">',
        }
    )
    found = library.cmd_discover(discover_args("https://wp.org/blog/"), FakeGit(), fetch=web)
    assert found["posts"] == [f"https://wp.org/blog/{s}/" for s in "abcd"]
    assert found["feed_pages_added"] == 2
    assert not any("{{" in call for call in web.calls)


def test_discover_reads_only_the_posts_sitemaps_of_an_index_that_splits_them_out():
    web = FakeWeb(
        {
            "robots.txt": b"",
            "wp-sitemap.xml": b'<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            b"<sitemap><loc>https://ex.org/wp-sitemap-posts-post-1.xml</loc></sitemap>"
            b"<sitemap><loc>https://ex.org/wp-sitemap-taxonomies-category-1.xml</loc></sitemap></sitemapindex>",
            "posts-post-1.xml": b'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            b"<url><loc>https://ex.org/a-post/</loc></url></urlset>",
        }
    )
    found = library.cmd_discover(discover_args("https://ex.org/"), FakeGit(), fetch=web)
    assert found["posts"] == ["https://ex.org/a-post/"]
    assert not any("taxonomies" in call for call in web.calls)


def test_a_page_with_one_figure_is_not_read_as_a_clone_that_keeps_images(tmp_path, capsys):
    """`images: yes` marks a text-only clone that keeps its images. A page's count is `figures:`,
    so a page with one image never reads as that flag (`images: 1` would have)."""
    store = make_store(tmp_path)
    base = "https://blog.example.org/posts/hull/"
    web = ImageWeb(IMAGE_PAGE, {base + "figs/pass-1.png": (b"\x89PNG one", "image/png")})
    payload = library.cmd_page(page_args(store, base), FakeGit(), fetch=web)
    capsys.readouterr()
    entry = store / "pages" / payload["name"]
    assert "figures: 1" in (entry / "SOURCE.md").read_text(encoding="utf-8")
    assert library.recorded_images(entry) is False


# --------------------------------------------------------------------------------------------
# wiki: a whole MediaWiki site through its API


@final
class FakeWiki:
    """A MediaWiki API with `pages` articles, `batch` to a request, and a continue token between."""

    def __init__(self, titles: list[str], batch: int = 2, articles: int | None = None, lag_once: bool = False):
        self.titles = titles
        self.batch = batch
        self.articles = len(titles) if articles is None else articles
        self.lag_once = lag_once
        self.calls: list[str] = []

    def __call__(self, url: str):
        self.calls.append(url)
        query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        if "meta" in query:
            stats = {
                "general": {"generator": "MediaWiki 1.41", "sitename": "Fake Wiki"},
                "statistics": {"articles": self.articles},
            }
            return library.Fetched(url, 200, json.dumps({"query": stats}).encode(), "application/json")
        if self.lag_once:
            self.lag_once = False
            body = {"error": {"code": "maxlag", "info": "waiting"}}
            return library.Fetched(url, 200, json.dumps(body).encode(), "application/json", (("Retry-After", "0"),))
        start = int(query.get("gapcontinue", "0"))
        chunk = self.titles[start : start + self.batch]
        pages = [
            {
                "pageid": start + i,
                "title": t,
                "revisions": [
                    {
                        "revid": 100 + start + i,
                        "timestamp": "2026-12-01T00:00:00Z",
                        "slots": {"main": {"content": f"text of {t}"}},
                    }
                ],
            }
            for i, t in enumerate(chunk)
        ]
        body: dict[str, object] = {"query": {"pages": pages}}
        if start + self.batch < len(self.titles):
            body["continue"] = {"gapcontinue": str(start + self.batch), "continue": "gapcontinue||"}
        return library.Fetched(url, 200, json.dumps(body).encode(), "application/json")


def wiki_args(store: Path, url: str, **extra: object) -> argparse.Namespace:
    base = {"root": str(store), "url": url, "name": None, "note": None, "limit": None, "max": 20_000}
    return argparse.Namespace(**{**base, "namespace": 0, "resume": False, "dry_run": False, "json": True, **extra})


def test_wiki_mirrors_every_article_into_one_entry_with_a_title_index(tmp_path):
    store = make_store(tmp_path)
    wiki = FakeWiki(["Main Page", "Items/Sword", "Monsters", "MONSTERS"], lag_once=True)
    payload = library.cmd_wiki(wiki_args(store, "https://wiki.example.org/wiki/Main_Page"), FakeGit(), fetch=wiki)
    entry = store / "docs" / "wiki.example.org--wiki"
    assert payload["finished"] is True
    assert payload["total"] == 4
    assert sorted(p.name for p in (entry / "pages").iterdir()) == [
        "Items_Sword.wiki",
        "MONSTERS~2.wiki",
        "Main_Page.wiki",
        "Monsters.wiki",
    ]
    assert (entry / "pages" / "Items_Sword.wiki").read_text(encoding="utf-8") == "text of Items/Sword"
    assert "Items_Sword.wiki\tItems/Sword\t" in (entry / "TITLES.tsv").read_text(encoding="utf-8")
    source = (entry / "SOURCE.md").read_text(encoding="utf-8")
    assert "kind: site-mirror" in source
    assert "articles: 4" in source
    assert not (entry / ".wiki-continue.json").exists()
    assert all("maxlag=5" in call for call in wiki.calls if "generator" in call)


def test_wiki_stopped_by_limit_resumes_where_it_stopped(tmp_path):
    store = make_store(tmp_path)
    titles = [f"Page {n}" for n in range(5)]
    first = library.cmd_wiki(wiki_args(store, "https://wiki.example.org/", limit=2), FakeGit(), fetch=FakeWiki(titles))
    assert first["finished"] is False
    entry = store / "docs" / "wiki.example.org--wiki"
    assert "stopped before the end" in (entry / "SOURCE.md").read_text(encoding="utf-8")
    second = library.cmd_wiki(
        wiki_args(store, "https://wiki.example.org/", resume=True), FakeGit(), fetch=FakeWiki(titles)
    )
    assert second["finished"] is True
    assert second["total"] == 5
    assert len(list((entry / "pages").iterdir())) == 5


def test_wiki_refuses_a_wiki_past_the_cap_and_names_its_dumps(tmp_path):
    store = make_store(tmp_path)
    with pytest.raises(library.LibraryError, match="dumps"):
        library.cmd_wiki(
            wiki_args(store, "https://wiki.example.org/"), FakeGit(), fetch=FakeWiki(["A"], articles=50_000)
        )
    assert not (store / "docs" / "wiki.example.org--wiki").exists()


def test_wiki_refuses_a_site_that_is_no_mediawiki(tmp_path):
    store = make_store(tmp_path)
    with pytest.raises(library.LibraryError, match="MediaWiki sites only"):
        library.cmd_wiki(wiki_args(store, "https://blog.example.org/"), FakeGit(), fetch=FakeWeb({}))


def test_wiki_turns_a_robots_refusal_into_the_dumps_advice(tmp_path):
    store = make_store(tmp_path)

    def refuse(url: str):
        raise library.RobotsDisallowed("robots.txt disallows it")

    with pytest.raises(library.LibraryError, match=r"dumps\.wikimedia\.org"):
        library.cmd_wiki(wiki_args(store, "https://en.wikipedia.org/wiki/Main_Page"), FakeGit(), fetch=refuse)


def test_a_paper_landing_page_keeps_its_pdf_and_one_text_holds_both(tmp_path, capsys):
    """An arXiv abstract URL saved the abstract and never the paper. A landing page that names its
    PDF in `citation_pdf_url` (arXiv, OpenReview, ACM, most journals) now keeps both."""
    store = make_store(tmp_path)
    url = "https://arxiv.org/abs/2401.00001"
    landing = (
        '<html><head><meta name="citation_title" content="Belts">'
        '<meta content="https://arxiv.org/pdf/2401.00001" name="citation_pdf_url"></head>'
        "<body><article><h1>Belts</h1><p>Abstract: salvage in the belt.</p></article></body></html>"
    )
    web = FakeWeb({"arxiv.org/pdf/2401.00001": b"%PDF-1.7 paper", "arxiv.org/abs/2401.00001": landing.encode()})

    def runner(argv, cwd=None):
        return library.Ran(tuple(str(a) for a in argv), 0, "[page 1]\nThe full method\n", "")

    payload = library.cmd_page(page_args(store, url), runner, fetch=web, render=never_render)
    capsys.readouterr()
    entry = store / "pages" / payload["name"]
    assert payload["via"] == "direct, with its paper's PDF"
    assert (entry / "page.pdf").read_bytes() == b"%PDF-1.7 paper"
    text = (entry / "page.txt").read_text(encoding="utf-8")
    assert text.index("Abstract: salvage") < text.index("## The paper, from page.pdf") < text.index("The full method")
    assert "pdf-url: https://arxiv.org/pdf/2401.00001" in (entry / "SOURCE.md").read_text(encoding="utf-8")


def test_citation_pdf_reads_the_tag_in_either_attribute_order():
    first = '<meta name="citation_pdf_url" content="/pdf/1.pdf">'
    second = "<meta content='https://x.org/2.pdf' name='citation_pdf_url'>"
    assert library.citation_pdf(first, "https://x.org/abs/1") == "https://x.org/pdf/1.pdf"
    assert library.citation_pdf(second, "https://x.org/") == "https://x.org/2.pdf"
    assert library.citation_pdf('<meta name="citation_title" content="t">', "https://x.org/") == ""


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://openreview.net/forum?id=YicbFdNTTy", "openreview.net--forum-YicbFdNTTy"),
        ("https://news.ycombinator.com/item?id=123", "news.ycombinator.com--item-123"),
        ("https://forum.example.org/viewtopic.php?t=55", "forum.example.org--viewtopic-55"),
        ("https://wiki.example.org/index.php?title=Main_Page&oldid=4", "wiki.example.org--Main_Page"),
        ("https://example.org/blog/a-post", "example.org--a-post"),
    ],
)
def test_a_page_named_by_its_query_keeps_the_id_so_two_pages_never_share_an_entry(url, expected):
    assert library.page_entry_name(url) == expected


def test_a_wrapper_carrying_a_furniture_word_does_not_take_the_article_with_it():
    """Steam wraps every page in `responsive_page_frame with_header`, arXiv in `flex-wrap-footer`:
    the class rules dropped the whole page. Measured 2026-12-10, 10 of the library's 166 saved HTML
    pages came out nearly empty; a short result now gets a second pass without the class rules."""
    article = "<h2>Character creation</h2>" + "<p>Pick a background that fits the stats you need.</p>" * 40
    html = (
        '<html><body><div class="responsive_page_frame with_header">'
        f'<nav><a href="/">Store</a></nav><div class="guide">{article}</div>'
        "<footer>Valve</footer></div></body></html>"
    )
    text = library.main_text(html)
    assert "## Character creation" in text
    assert text.count("Pick a background") == 40
    assert "Store" not in text
    assert "Valve" not in text


@pytest.mark.parametrize(
    ("robots", "url", "allowed"),
    [
        # Two `User-agent: *` groups merge (RFC 9309 2.2.1); the stdlib parser kept only the first.
        ("User-agent: *\nCrawl-delay: 10\n\nUser-agent: *\nDisallow: /administrator/\n", "/administrator/x", False),
        # `*` matches any run of characters; the stdlib parser read it literally.
        ("User-agent: *\nDisallow: /*?action=\n", "/wiki/Water_Chip?action=raw", False),
        # `?` is a literal; the stdlib parser dropped it and refused all of /TR/.
        ("User-agent: *\nDisallow: /TR/?\n", "/TR/skos-primer/", True),
        # The most specific rule wins, not the first listed.
        ("User-agent: *\nDisallow: /docs/\nAllow: /docs/public/\n", "/docs/public/a", True),
    ],
    ids=["merged-groups", "wildcard", "literal-question-mark", "longest-match"],
)
def test_robots_txt_is_read_the_way_rfc_9309_says(robots, url, allowed):
    """Each case is one the stdlib parser got wrong on a host the library holds pages from (2026-12-10)."""
    policy = library.Politeness(enforce=True, robots=lambda _url: (200, robots))
    assert (policy.refusal("https://site.example.org" + url) == "") is allowed


def test_a_changed_page_with_figures_refreshes_them_and_a_text_only_one_stays_text_only(tmp_path, capsys):
    """`images/` is a directory: deleted as a file, a changed page with figures crashed its own
    refresh. A page that kept no figures gains none from a refresh sweep."""
    store = make_store(tmp_path)

    @final
    class Changing:
        def __init__(self) -> None:
            self.page = b'<article><h1>Loop</h1><p>The salvage loop.</p><img src="/a.png" alt="old"></article>'

        def __call__(self, url: str, headers: dict[str, str] | None = None) -> object:
            if url.endswith(".png"):
                return library.Fetched(url, 200, b"\x89PNG", "image/png")
            return library.Fetched(url, 200, self.page, "text/html; charset=utf-8")

    web = Changing()
    entry = saved_page(store, web, age=12)
    assert (entry / "images" / "a.png").is_file()
    web.page = b'<article><h1>Loop</h1><p>The salvage loop, rebalanced.</p><img src="/b.png" alt="new"></article>'
    payload = update_pages(store, web)
    capsys.readouterr()
    assert payload["updated"][0]["action"].startswith("changed")
    assert sorted(p.name for p in (entry / "images").iterdir()) == ["MANIFEST.tsv", "b.png"]
    assert "figures: 1" in (entry / "SOURCE.md").read_text(encoding="utf-8")
    assert library.check_entry(FakeGit(), store, entry)["findings"] == []

    plain = make_store(tmp_path / "plain")
    web = Changing()
    entry = saved_page(plain, web, "--no-images", age=12)
    web.page = web.page.replace(b"salvage loop", b"salvage loop, rebalanced")
    update_pages(plain, web)
    capsys.readouterr()
    assert not (entry / "images").exists()


def test_a_refused_paper_page_from_the_archive_still_keeps_its_pdf(tmp_path, capsys):
    """openreview.net served this client a bot check for the landing page (2026-12-10); its
    snapshot names the PDF, which the site itself or the archive still hands out."""
    store = make_store(tmp_path)
    url = "https://openreview.net/forum?id=AbC"
    available = (
        b'{"archived_snapshots": {"closest": {"available": true, "status": "200", "timestamp": "20250102030405",'
        b' "url": "http://web.archive.org/web/20250102030405/https://openreview.net/forum?id=AbC"}}}'
    )
    landing = b'<html><head><meta name="citation_pdf_url" content="https://openreview.net/pdf?id=AbC"></head><body><p>Abstract.</p></body></html>'
    web = FakeWeb(
        {
            "archive.org/wayback/available": available,
            "web/20250102030405id_/https://openreview.net/forum?id=AbC": landing,
            "openreview.net/pdf?id=AbC": b"%PDF-1.7 the paper",
            url: (403, CHALLENGE),
        }
    )

    def runner(argv, cwd=None):
        return library.Ran(tuple(str(a) for a in argv), 0, "[page 1]\nThe method\n", "")

    payload = library.cmd_page(page_args(store, url), runner, fetch=web, render=unrendered)
    capsys.readouterr()
    entry = store / "pages" / payload["name"]
    assert payload["via"] == "Wayback Machine snapshot 20250102030405"
    assert (entry / "page.pdf").read_bytes() == b"%PDF-1.7 the paper"
    assert "## The paper, from page.pdf" in (entry / "page.txt").read_text(encoding="utf-8")
    assert "pdf-url: https://openreview.net/pdf?id=AbC" in (entry / "SOURCE.md").read_text(encoding="utf-8")


# --------------------------------------------------------------------------------------------
# health: deps.dev and OSV's answer recorded into each repo entry, from payloads captured 2026-12-10

HEALTH_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "package_health"


def health_fixture(name: str):
    return json.loads((HEALTH_FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


@final
class DepsDev:
    """deps.dev, OSV and pypistats as `package_health`'s `Transport.api` asks them; the most
    specific URL prefix first, and anything uncaptured is that API's 404."""

    def __init__(self, osv: dict[str, object] | None = None) -> None:
        deps = "https://api.deps.dev/v3/systems/pypi/packages/httpx"
        project = "https://api.deps.dev/v3/projects/github.com%2Fencode%2Fhttpx"
        self.payloads: dict[str, object] = {
            "https://api.deps.dev/v3alpha/systems/pypi/packages/httpx/versions/0.28.1:dependents": health_fixture(
                "depsdev-httpx-0.28.1-dependents"
            ),
            f"{deps}/versions/0.28.1:dependencies": health_fixture("depsdev-httpx-0.28.1-dependencies"),
            f"{deps}/versions/0.28.1": health_fixture("depsdev-httpx-0.28.1"),
            deps: health_fixture("depsdev-httpx-versions"),
            f"{project}:packageversions": health_fixture("depsdev-encode-httpx-packageversions"),
            project: health_fixture("depsdev-encode-httpx-project"),
            "https://pypistats.org/api/packages/httpx/recent": health_fixture("pypistats-httpx"),
            "https://api.deps.dev/v3/systems/npm/packages/express/versions/4.17.1": health_fixture(
                "depsdev-express-4.17.1"
            ),
        }
        self.osv: dict[str, object] = (
            {"httpx": {}, "express": health_fixture("osv-express-4.17.1")} if osv is None else osv
        )
        self.asked: list[str] = []

    def api(self, url: str, body: dict[str, dict[str, str]] | None = None) -> object:
        health = library.health_module()
        self.asked.append(url)
        if body is not None:
            name = body["package"]["name"]
            if name in self.osv:
                return self.osv[name]
            raise health.NotFound(f"{url} returned 404")
        for prefix, payload in self.payloads.items():
            if url.startswith(prefix):
                return payload
        raise health.NotFound(f"{url} returned 404")


def health_args(store: Path, *extra: str) -> argparse.Namespace:
    return library.build_parser().parse_args(["health", "--root", str(store), *extra])


def test_health_finds_a_repos_package_through_deps_dev_and_records_it(tmp_path, capsys):
    store = make_store(tmp_path)
    entry = make_clone(store, "github.com--encode--httpx", "url: https://github.com/encode/httpx\nkind: repo-clone\n")
    payload = library.cmd_health(health_args(store), FakeGit(), transport=DepsDev())
    capsys.readouterr()
    source = library.parse_provenance((entry / "SOURCE.md").read_text(encoding="utf-8"))

    assert payload["entries"][0]["package"] == "pypi:httpx"
    assert source["package"] == "pypi:httpx"
    assert source["package-from"] == "deps.dev"
    assert source["health-checked"] == library.today()
    assert source["health-version"] == "0.28.1", "the newest stable, not deps.dev's dev default"
    assert source["vulnerabilities"] == "none known at 0.28.1"
    assert source["dependents"] == "46035 direct, 88842 in all at 0.28.1"
    assert source["scorecard"] == "4.9 on 2026-08-24"
    assert source["spdx"] == "BSD-3-Clause"
    row = next(r for r in library.catalog(store) if r["name"] == entry.name)
    assert "pypi:httpx, no known vulnerability at 0.28.1" in library.index_line(row)


def test_a_pinned_entry_is_judged_at_its_own_version_and_the_index_says_vulnerable(tmp_path, capsys):
    store = make_store(tmp_path)
    provenance = "url: https://github.com/expressjs/express\nkind: repo-clone\npackage: npm:express\nversion: 4.17.1\n"
    entry = make_clone(store, "github.com--expressjs--express@4.17.1", provenance)
    library.cmd_health(health_args(store), FakeGit(), transport=DepsDev())
    capsys.readouterr()
    source = library.parse_provenance((entry / "SOURCE.md").read_text(encoding="utf-8"))

    assert source["vulnerabilities"] == "2 at 4.17.1: GHSA-qw6h-vgh9-j6wx (LOW), GHSA-rv95-896h-c2vc (MODERATE)"
    assert "package-from" not in source, "the package was recorded by `add`, not inferred"
    assert library.cmd_index(index_args(store, "--grep", "vulnerable"), FakeGit())["entries"] == 1


def index_args(store: Path, *extra: str) -> argparse.Namespace:
    return library.build_parser().parse_args(["index", "--root", str(store), *extra])


def test_a_recent_check_is_left_alone_unless_forced_or_named(tmp_path, capsys):
    store = make_store(tmp_path)
    make_clone(store, "github.com--encode--httpx", "url: https://github.com/encode/httpx\nkind: repo-clone\n")
    library.cmd_health(health_args(store), FakeGit(), transport=DepsDev())
    again = DepsDev()
    payload = library.cmd_health(health_args(store), FakeGit(), transport=again)
    assert payload["entries"][0]["skipped"].startswith("checked ")
    assert again.asked == []
    library.cmd_health(health_args(store, "github.com--encode--httpx"), FakeGit(), transport=again)
    capsys.readouterr()
    assert again.asked, "a named entry is checked however recent"


def test_an_unanswered_osv_drops_the_old_verdict_rather_than_keep_or_invent_one(tmp_path, capsys):
    store = make_store(tmp_path)
    entry = make_clone(store, "github.com--encode--httpx", "url: https://github.com/encode/httpx\nkind: repo-clone\n")
    library.cmd_health(health_args(store), FakeGit(), transport=DepsDev())
    library.cmd_health(health_args(store, "--force"), FakeGit(), transport=DepsDev(osv={}))
    out = capsys.readouterr().out
    source = library.parse_provenance((entry / "SOURCE.md").read_text(encoding="utf-8"))
    assert "vulnerabilities" not in source
    assert "not answered: OSV: not known there" in out
    assert source["dependents"].startswith("46035 direct")


def test_a_repo_deps_dev_links_no_package_to_is_skipped_and_says_why(tmp_path, capsys):
    store = make_store(tmp_path)
    make_clone(store, "github.com--someone--dotfiles", "url: https://github.com/someone/dotfiles\nkind: repo-clone\n")
    payload = library.cmd_health(health_args(store), FakeGit(), transport=DepsDev())
    capsys.readouterr()
    assert "no PyPI, npm or crates.io package named like it" in payload["entries"][0]["skipped"]


def test_a_package_that_merely_claims_the_repo_is_not_taken_and_an_old_guess_is_forgotten(tmp_path, capsys):
    """A fork's package named modelcontextprotocol/servers as its source (real library, 2026-12-10)."""
    store = make_store(tmp_path)
    old = "url: https://github.com/acme/servers\nkind: repo-clone\npackage: npm:@someone/fork-thing\n"
    old += "package-from: deps.dev\nhealth-checked: 2026-01-01\nvulnerabilities: none known at 1.0.0\n"
    entry = make_clone(store, "github.com--acme--servers", old)
    web = DepsDev()
    claim = {"relationType": "SOURCE_REPO", "versionKey": {"system": "NPM", "name": "@someone/fork-thing"}}
    web.payloads = {
        "https://api.deps.dev/v3/projects/github.com%2Facme%2Fservers:packageversions": {"versions": [claim]}
    }
    payload = library.cmd_health(health_args(store), FakeGit(), transport=web)
    capsys.readouterr()
    source = library.parse_provenance((entry / "SOURCE.md").read_text(encoding="utf-8"))

    assert "npm:@someone/fork-thing" in payload["entries"][0]["skipped"]
    assert "package" not in source
    assert "vulnerabilities" not in source
    assert "health-checked" not in source


def test_a_package_missing_from_deps_devs_repo_list_is_found_by_name_and_verified_by_its_source_link(tmp_path, capsys):
    """astral-sh/ruff's list offered only an npm wasm bundle; pypi:ruff names the repo itself."""
    store = make_store(tmp_path)
    entry = make_clone(
        store, "github.com--astral-sh--ruff", "url: https://github.com/astral-sh/ruff\nkind: repo-clone\n"
    )
    web = DepsDev(osv={"ruff": {}})
    bundle = {"relationType": "SOURCE_REPO", "versionKey": {"system": "NPM", "name": "@astral-sh/ruff-wasm-bundler"}}
    linked = {"projectKey": {"id": "github.com/astral-sh/ruff"}, "relationType": "SOURCE_REPO"}
    web.payloads = {
        "https://api.deps.dev/v3/projects/github.com%2Fastral-sh%2Fruff:packageversions": {"versions": [bundle]},
        "https://api.deps.dev/v3/systems/pypi/packages/ruff/versions/0.9.0": {"relatedProjects": [linked]},
        "https://api.deps.dev/v3/systems/pypi/packages/ruff": {
            "versions": [{"versionKey": {"version": "0.9.0"}, "publishedAt": "2025-01-01T00:00:00Z"}]
        },
    }
    library.cmd_health(health_args(store), FakeGit(), transport=web)
    capsys.readouterr()
    source = library.parse_provenance((entry / "SOURCE.md").read_text(encoding="utf-8"))
    assert source["package"] == "pypi:ruff"
    assert source["vulnerabilities"] == "none known at 0.9.0"


def test_a_server_that_sends_a_byte_now_and_then_is_given_up_on(monkeypatch):
    """One URL held `page --from-list` for good, 2026-12-26: a socket timeout bounds one read only."""
    monkeypatch.setattr(library, "FETCH_LIMIT", 0.2)
    calls: list[str] = []
    over = threading.Event()

    class Trickle(CannedResponse):
        def read1(self, size: int) -> bytes:
            return b"" if over.wait(0.05) else b"x"

    def opener(request: urllib.request.Request, timeout: float) -> CannedResponse:
        calls.append(request.full_url)
        return Trickle(b"")

    try:
        with pytest.raises(library.TooSlow, match="given up"):
            library.LiveFetcher(opener=opener, sleep=lambda _: None).get("https://example.org/slow")
    finally:
        over.set()
    assert len(calls) == 2  # tried once more, and no further


def test_a_download_that_keeps_arriving_is_not_cut_off(monkeypatch):
    monkeypatch.setattr(library, "FETCH_LIMIT", 0.2)
    pieces = iter([b"x" * 20_000] * 8)

    class Large(CannedResponse):
        def read1(self, size: int) -> bytes:
            time.sleep(0.05)
            return next(pieces, b"")

    fetch = library.LiveFetcher(opener=lambda request, timeout: Large(b""))
    assert len(fetch("https://example.org/pack.zip")) == 160_000


def test_an_address_with_a_space_is_sent_percent_encoded():
    """`When We Were Brilliant.jpg` ended a whole run with `InvalidURL`, 2026-12-26."""
    asked: list[str] = []

    def opener(request: urllib.request.Request, timeout: float) -> CannedResponse:
        asked.append(request.full_url)
        return CannedResponse(b"ok")

    library.LiveFetcher(opener=opener)("https://example.org/previews/When We Were%20Brilliant.jpg?w=1 2")
    assert asked == ["https://example.org/previews/When%20We%20Were%20Brilliant.jpg?w=1%202"]


@pytest.mark.parametrize("error", [http.client.InvalidURL("control characters"), ValueError("bad port")])
def test_an_image_that_cannot_be_asked_for_is_left_out_and_the_page_is_kept(tmp_path, capsys, error):
    store = make_store(tmp_path)
    base = "https://blog.example.org/posts/hull/"
    web = ImageWeb(IMAGE_PAGE, {base + "figs/pass-1.png": (b"\x89PNG one", "image/png")})

    def fetch(url: str):
        if url.endswith("pass-2-large.png"):
            raise error
        return web(url)

    payload = library.cmd_page(page_args(store, base), FakeGit(), fetch=fetch)
    capsys.readouterr()
    assert payload["images"] == 1
    assert any(str(error) in line for line in payload["images_left_out"])


def test_an_asset_named_after_a_wiki_file_page_gets_a_name_windows_takes(tmp_path, capsys):
    """A Commons `File:` page failed with `NotADirectoryError` on Windows, 2026-12-26."""
    store = make_store(tmp_path)
    page = "https://commons.wikimedia.org/wiki/File:Red_fox.jpg"
    args = asset_args(store)
    args.urls, args.page = [page], None
    payload = library.cmd_asset(args, FakeGit(), fetch=FakeSvn({page: b"<html>fox</html>"}))
    capsys.readouterr()
    assert payload["name"] == "commons.wikimedia.org--File-Red_fox.jpg"
    assert (store / "assets" / payload["name"] / "File-Red_fox.jpg").is_file()
