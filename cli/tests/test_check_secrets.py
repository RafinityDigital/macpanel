"""scripts/check-secrets.sh in a temporary repo: what must be caught, and valid examples that must not be caught."""

import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/check-secrets.sh"


@pytest.fixture
def repo(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "scripts").mkdir()
    shutil.copy2(SCRIPT, tmp_path / "scripts")
    (tmp_path / "a.txt").write_text("100.64.0.10 100.100.100.100 /Users/example/x t@example.invalid\n")
    return tmp_path


def run(repo):
    r = subprocess.run(["bash", "scripts/check-secrets.sh"], cwd=repo, capture_output=True, text=True)
    return r.returncode, r.stdout


def test_examples_are_allowed(repo):
    assert run(repo) == (0, "secrets: clean\n")


# Assembled from pieces so that this file itself is not flagged.
@pytest.mark.parametrize("text", ["/Users/" + "Budi.S-1/x", "100." + "77.1.2", "mac.tail" + "0a1b2c.ts.net", "budi" + "@gmail.com"])
@pytest.mark.parametrize("prefix", [b"", b"\x00\xff\x00"], ids=["text", "binary"])
def test_personal_data_is_found_in_text_and_binary_files(repo, text, prefix):
    (repo / "data").write_bytes(prefix + text.encode() + b"\n")
    rc, out = run(repo)
    assert rc == 1 and "data:1:" in out


@pytest.mark.parametrize("name", [".env", "db.env", "cli/.coverage", "x.pem", "panel.db-wal", "id_ed25519", "catatan.md.bak", "a.bak.1", "b.pyc"])
def test_forbidden_file_names(repo, name):
    (repo / name).parent.mkdir(exist_ok=True)
    (repo / name).write_text("x")
    subprocess.run(["git", "add", "-f", name], cwd=repo, check=True)  # even when ignored, a file that was forced in must be found
    rc, out = run(repo)
    assert rc == 1 and name in out


def test_your_own_words_stay_outside_the_repo(repo):
    (repo / ".git/info/private-words").write_text("tokoibu\n")
    assert run(repo)[0] == 0
    (repo / "b.py").write_text('host = "TokoIbu.lab"\n')
    rc, out = run(repo)
    assert rc == 1 and "b.py:1:" in out
