"""`library.py export` and `import`: moving holdings between libraries, projects and machines.

Real files in `tmp_path`, a fake git runner for the "is the destination a tracked folder" question;
nothing touches the real `$RESEARCH_HOME` or the network.
"""

# pyright: reportAny=false

import argparse
import hashlib
import importlib.util
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "skills" / "research-library" / "scripts" / "library.py"


def _load():
    spec = importlib.util.spec_from_file_location("library_script_transfer", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


library = _load()


class Git:
    """A runner answering the two git questions export asks: inside a work tree, and is it ignored."""

    def __init__(self, tracked_tree: str = "", ignored: bool = False):
        self.tracked_tree: str = tracked_tree
        self.ignored: bool = ignored

    def __call__(self, argv, cwd=None):
        args = [str(a) for a in argv]
        if "rev-parse" in args:
            code = 0 if self.tracked_tree else 128
            return library.Ran(tuple(args), code, self.tracked_tree + "\n", "")
        if "check-ignore" in args:
            return library.Ran(tuple(args), 0 if self.ignored else 1, "", "")
        return library.Ran(tuple(args), 0, "", "")


def make_library(path: Path) -> Path:
    for bucket in library.BUCKETS:
        (path / bucket).mkdir(parents=True)
    return path


def add_asset(root: Path, name: str, files: dict[str, bytes], licence: str = "CC0") -> Path:
    entry = root / "assets" / name
    for relative, data in files.items():
        target = entry / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    (entry / "SOURCE.md").write_text(
        f"url: https://example.org/{name}\nkind: asset-pack\nref: 2026-12-01\nfetched: 2026-12-01\n"
        f"license: {licence}\n",
        encoding="utf-8",
    )
    return entry


def export_args(root: Path, to: Path, **extra) -> argparse.Namespace:
    base = {
        "root": str(root),
        "to": str(to),
        "all": False,
        "bucket": None,
        "kind": None,
        "glob": None,
        "grep": None,
        "entry": None,
        "link": False,
        "dedupe": False,
        "no_git": False,
        "allow_tracked": False,
        "dry_run": False,
        "json": True,
    }
    return argparse.Namespace(**{**base, **extra})


def import_args(root: Path, source: Path, **extra) -> argparse.Namespace:
    base = {
        "root": str(root),
        "source": str(source),
        "overwrite": False,
        "no_index": False,
        "dry_run": False,
        "json": True,
    }
    return argparse.Namespace(**{**base, **extra})


@pytest.fixture
def libs(tmp_path):
    source = make_library(tmp_path / "a")
    add_asset(source, "example.org--tiles", {"sheet.png": b"PNG1" * 50, "sub/more.png": b"PNG2" * 30})
    add_asset(source, "example.org--tiles-copy", {"sheet.png": b"PNG1" * 50}, licence="CC-BY 4.0")
    entry = source / "pages" / "example.org--post"
    entry.mkdir()
    (entry / "page.txt").write_text("a post", encoding="utf-8")
    (entry / "SOURCE.md").write_text(
        "url: https://example.org/post\nkind: site-mirror\nref: r\nfetched: f\n", encoding="utf-8"
    )
    return source, tmp_path / "out", make_library(tmp_path / "b")


def test_export_without_a_selection_is_refused(libs):
    source, out, _ = libs
    with pytest.raises(library.LibraryError, match="choose what to export"):
        library.cmd_export(export_args(source, out), Git())


def test_export_copies_the_chosen_entries_with_their_provenance_and_a_manifest(libs):
    source, out, _ = libs
    payload = library.cmd_export(export_args(source, out, bucket="asset"), Git())
    assert payload["entries"] == 2
    assert (out / "assets" / "example.org--tiles" / "sub" / "more.png").read_bytes() == b"PNG2" * 30
    assert "license: CC0" in (out / "assets" / "example.org--tiles" / "SOURCE.md").read_text(encoding="utf-8")
    assert not (out / "pages").exists()
    manifest = json.loads((out / "EXPORT.json").read_text(encoding="utf-8"))
    assert {e["name"]: e["license"] for e in manifest["entries"]} == {
        "example.org--tiles": "CC0",
        "example.org--tiles-copy": "CC-BY 4.0",
    }
    assert "never to ship" in manifest["note"]
    tsv = (out / "EXPORT.tsv").read_text(encoding="utf-8").splitlines()
    assert tsv[0] == library.EXPORT_TSV_HEADER
    digest = hashlib.sha256(b"PNG1" * 50).hexdigest()
    assert f"assets\texample.org--tiles\tsheet.png\t200\t{digest}\tCC0" in tsv
    assert str(source) not in (out / "EXPORT.json").read_text(encoding="utf-8"), "no machine path in the manifest"


def test_a_second_export_copies_nothing_and_an_edit_is_replaced(libs):
    source, out, _ = libs
    library.cmd_export(export_args(source, out, all=True), Git())
    again = library.cmd_export(export_args(source, out, all=True), Git())
    assert (again["copied"], again["kept"], again["updated"]) == (0, 7, 0)
    (source / "assets" / "example.org--tiles" / "sheet.png").write_bytes(b"NEW")
    third = library.cmd_export(export_args(source, out, all=True), Git())
    assert (third["copied"], third["updated"]) == (1, 1)
    assert (out / "assets" / "example.org--tiles" / "sheet.png").read_bytes() == b"NEW"


@pytest.mark.parametrize(
    ("selection", "names"),
    [
        ({"glob": ["*--tiles"]}, {"example.org--tiles"}),
        ({"glob": ["assets/*"]}, {"example.org--tiles", "example.org--tiles-copy"}),
        ({"kind": "site-mirror"}, {"example.org--post"}),
        ({"grep": "cc-by"}, {"example.org--tiles-copy"}),
        ({"entry": ["pages/example.org--post"]}, {"example.org--post"}),
    ],
)
def test_entries_are_chosen_by_glob_kind_words_or_name(libs, selection, names):
    source, out, _ = libs
    payload = library.cmd_export(export_args(source, out, dry_run=True, **selection), Git())
    chosen = library._selected_entries(source, export_args(source, out, **selection))
    assert {r["name"] for r in chosen} == names
    assert payload["entries"] == len(names)


def test_a_dry_run_writes_nothing(libs):
    source, out, _ = libs
    payload = library.cmd_export(export_args(source, out, all=True, dry_run=True), Git())
    assert payload["copied"] == 7
    assert not out.exists()


def test_dedupe_links_identical_content_inside_the_destination(libs):
    source, out, _ = libs
    payload = library.cmd_export(export_args(source, out, bucket="assets", dedupe=True), Git())
    first = out / "assets" / "example.org--tiles" / "sheet.png"
    second = out / "assets" / "example.org--tiles-copy" / "sheet.png"
    assert second.read_bytes() == first.read_bytes()
    assert payload["linked"] + payload["copied"] == 5
    if payload["linked"]:  # a filesystem with hard links
        assert first.samefile(second)


def test_link_hard_links_from_the_library_where_the_volume_allows(libs):
    source, out, _ = libs
    payload = library.cmd_export(export_args(source, out, bucket="pages", link=True), Git())
    target = out / "pages" / "example.org--post" / "page.txt"
    assert target.read_text(encoding="utf-8") == "a post"
    assert payload["linked"] + payload["copied"] == 2


def test_the_destination_may_not_be_inside_the_library(libs):
    source, _, _ = libs
    with pytest.raises(library.LibraryError, match="inside the library"):
        library.cmd_export(export_args(source, source / "assets" / "x", all=True), Git())


def test_a_destination_in_a_repo_must_be_gitignored(libs):
    source, out, _ = libs
    with pytest.raises(library.LibraryError, match="not gitignored"):
        library.cmd_export(export_args(source, out, all=True), Git(tracked_tree="/repo"))
    library.cmd_export(export_args(source, out, all=True), Git(tracked_tree="/repo", ignored=True))
    assert (out / "EXPORT.json").is_file()
    other = out.parent / "other"
    library.cmd_export(export_args(source, other, all=True, allow_tracked=True), Git(tracked_tree="/repo"))
    assert (other / "EXPORT.json").is_file()


def test_no_git_leaves_a_clones_history_out(libs):
    source, out, _ = libs
    clone = source / "repos" / "github.com--o--r"
    (clone / ".git").mkdir(parents=True)
    (clone / ".git" / "HEAD").write_text("ref", encoding="utf-8")
    (clone / "README.md").write_text("r", encoding="utf-8")
    (clone / "SOURCE.md").write_text("url: u\nkind: repo-clone\nref: r\nfetched: f\n", encoding="utf-8")
    library.cmd_export(export_args(source, out, bucket="repos", no_git=True), Git())
    assert (out / "repos" / "github.com--o--r" / "README.md").is_file()
    assert not (out / "repos" / "github.com--o--r" / ".git").exists()


def test_a_flat_entry_travels_with_its_source_file(libs):
    source, out, _ = libs
    (source / "docs" / "paper.pdf").write_bytes(b"%PDF")
    (source / "docs" / "paper.pdf.source.md").write_text(
        "url: u\nkind: site-mirror\nref: r\nfetched: f\n", encoding="utf-8"
    )
    library.cmd_export(export_args(source, out, glob=["paper.pdf"]), Git())
    assert (out / "docs" / "paper.pdf").read_bytes() == b"%PDF"
    assert (out / "docs" / "paper.pdf.source.md").is_file()


def test_import_merges_into_another_library_and_is_idempotent(libs):
    source, out, destination = libs
    library.cmd_export(export_args(source, out, all=True), Git())
    first = library.cmd_import(import_args(destination, out), Git())
    assert first["copied"] == 7
    assert (destination / "assets" / "example.org--tiles" / "sub" / "more.png").read_bytes() == b"PNG2" * 30
    assert "example.org--tiles-copy" in (destination / "catalog.jsonl").read_text(encoding="utf-8")
    second = library.cmd_import(import_args(destination, out), Git())
    assert (second["copied"], second["kept"]) == (0, 7)


def test_import_never_overwrites_a_file_held_with_other_content_unless_asked(libs):
    source, out, destination = libs
    library.cmd_export(export_args(source, out, all=True), Git())
    add_asset(destination, "example.org--tiles", {"sheet.png": b"MINE"})
    kept = library.cmd_import(import_args(destination, out), Git())
    assert kept["conflicts"] == ["sheet.png: held with other content, kept"]
    assert (destination / "assets" / "example.org--tiles" / "sheet.png").read_bytes() == b"MINE"
    replaced = library.cmd_import(import_args(destination, out, overwrite=True), Git())
    assert replaced["updated"] == 1
    assert (destination / "assets" / "example.org--tiles" / "sheet.png").read_bytes() == b"PNG1" * 50


def test_import_leaves_out_an_entry_with_no_origin_record(tmp_path):
    destination = make_library(tmp_path / "b")
    tree = tmp_path / "tree"
    (tree / "assets" / "orphan").mkdir(parents=True)
    (tree / "assets" / "orphan" / "a.png").write_bytes(b"x")
    payload = library.cmd_import(import_args(destination, tree), Git())
    assert payload["entries"] == []
    assert "no SOURCE.md" in payload["unrecorded"][0]
    assert not (destination / "assets" / "orphan").exists()


def test_import_dry_run_writes_nothing(libs):
    source, out, destination = libs
    library.cmd_export(export_args(source, out, all=True), Git())
    payload = library.cmd_import(import_args(destination, out, dry_run=True), Git())
    assert payload["copied"] == 7
    assert not (destination / "assets" / "example.org--tiles").exists()


def test_import_refuses_a_source_that_is_the_library_itself(libs):
    source, _, _ = libs
    with pytest.raises(library.LibraryError, match="this library"):
        library.cmd_import(import_args(source, source), Git())


# --------------------------------------------------------------------------------------------
# a robots.txt that redirects must not recurse (dwarffortresswiki.org, 2026-12-12)


def test_a_robots_txt_that_redirects_is_read_not_recursed_into():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/robots.txt":
                self.send_response(301)
                self.send_header("Location", "/robots-real.txt")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            body = b"User-agent: *\nDisallow: /private\n" if self.path == "/robots-real.txt" else b"ok"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        # pyrefly: ignore[missing-override-decorator]
        def log_message(self, format, *args):  # noqa: A002 — the base class's name; silence the test run  # pyright: ignore[reportImplicitOverride]
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_port}"
        fetcher = library.polite_fetcher(batch=True)
        status, text = fetcher.robots_txt(base + "/robots.txt")
        assert (status, "Disallow: /private" in text) == (200, True)
        assert fetcher.policy.refusal(base + "/private/x") != ""
        assert fetcher.policy.refusal(base + "/open") == ""
    finally:
        server.shutdown()
        server.server_close()
