"""herdr-remote's join-script: the script a second Windows PC runs, filled in by the tool."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "skills" / "herdr-remote" / "scripts"
SCRIPT = SCRIPTS / "herdr-remote.py"
PUBLIC_KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIexampleexampleexample my-user's controller"


def join_script(tmp_path: Path, *options: str, key: str = PUBLIC_KEY) -> subprocess.CompletedProcess[str]:
    pub = tmp_path / "id_ed25519_my-pc.pub"
    pub.write_text(key + "\n", encoding="utf-8")
    return subprocess.run(
        [sys.executable, "-I", str(SCRIPT), "join-script", str(pub), *options],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def test_the_address_and_key_are_filled_in_and_nothing_is_downloaded(tmp_path):
    done = join_script(tmp_path, "--from", "100.64.0.10")
    assert done.returncode == 0, done.stderr
    assert "$controller = '100.64.0.10'" in done.stdout
    # A quote in the key's comment must not end the PowerShell string.
    assert f"$key = '{PUBLIC_KEY.replace(chr(39), chr(39) * 2)}'" in done.stdout
    assert "$installHerdr = $false" in done.stdout
    assert "__" not in done.stdout.replace("~~~~", "")


def test_installing_herdr_there_is_opt_in(tmp_path):
    done = join_script(tmp_path, "--from", "100.64.0.10", "--install-herdr")
    assert "$installHerdr = $true" in done.stdout


@pytest.mark.parametrize(
    ("key", "address"),
    [
        ("the text of a PRIVATE KEY file", "100.64.0.10"),
        (PUBLIC_KEY, "100.64.0.0/10"),
        (PUBLIC_KEY, "my-pc'; Remove-Item x #"),
    ],
    ids=["private-key", "network", "not-an-address"],
)
def test_it_prints_no_script_for_what_it_cannot_use(tmp_path, key, address):
    done = join_script(tmp_path, "--from", address, key=key)
    assert done.returncode == 2
    assert done.stdout == ""


@pytest.mark.skipif(shutil.which("powershell") is None, reason="needs Windows PowerShell")
def test_windows_powershell_parses_the_printed_script(tmp_path):
    powershell = shutil.which("powershell")
    assert powershell is not None
    printed = tmp_path / "join-herdr.ps1"
    printed.write_text(join_script(tmp_path, "--from", "100.64.0.10").stdout, encoding="ascii")
    check = (
        "$errors = $null; "
        f"[void][Management.Automation.Language.Parser]::ParseFile('{printed}', [ref]$null, [ref]$errors); "
        "$errors | ForEach-Object Message; exit $errors.Count"
    )
    done = subprocess.run(
        [powershell, "-NoProfile", "-NonInteractive", "-Command", check],
        check=False,
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stdout + done.stderr
