"""macpanel backup folders: what may be added, what is refused, and that a damaged list is never overwritten."""

import json
import subprocess

import pytest
from labcli import backupfolders as F


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(F, "HOME", tmp_path)
    monkeypatch.setattr(F, "ROOT", tmp_path / "MacPanel")
    monkeypatch.setattr(F, "FILE", tmp_path / ".config/macminiops/backup-folders.json")
    monkeypatch.setattr(F, "du_kb", lambda p, **k: 12)
    for d in ("Documents/kerja/dalam", "Documents/lain", "Developer/x", "MacPanel/wwwroot", "Library/Keychains", ".ssh"):
        (tmp_path / d).mkdir(parents=True)
    return tmp_path


@pytest.mark.parametrize(
    "path, why",
    [
        ("Library/Keychains", "folder sistem"),
        (".ssh", "folder sistem"),
        ("Developer/x", "sudah ikut di setiap backup"),
        ("MacPanel", "sudah ikut di setiap backup"),
        ("../x", "tidak valid"),
        ("Documents/../.ssh", "tidak valid"),
        ("a;b", "tidak valid"),
        ("-C", "tidak valid"),
        ("Documents//kerja", "tidak valid"),
        ("", "tidak valid"),
        ("Tidak Ada", "tidak ditemukan"),
    ],
)
def test_refused(home, path, why, capsys):
    with pytest.raises(SystemExit):
        F.add(path)
    assert why in capsys.readouterr().err
    assert not F.FILE.exists()


def test_add_list_remove(home, capsys):
    F.add("~/Documents/kerja")
    F.add(str(home / "Documents/lain"))
    assert [r["path"] for r in F.read()] == ["Documents/kerja", "Documents/lain"] and F.read()[0]["kb"] == 12
    assert F.FILE.stat().st_mode & 0o777 == 0o600
    for again, why in (("Documents/kerja/dalam", "sudah ikut lewat folder"), ("Documents", "di dalamnya sudah ada di daftar"), ("Documents/kerja", "sudah ikut lewat folder")):
        with pytest.raises(SystemExit):
            F.add(again)
        assert why in capsys.readouterr().err
    F.remove("Documents/kerja")
    assert [r["path"] for r in F.read()] == ["Documents/lain"]
    with pytest.raises(SystemExit):
        F.remove("Documents/kerja")


def test_a_folder_that_holds_macpanel_is_refused(home, monkeypatch, capsys):
    monkeypatch.setattr(F, "ROOT", home / "Data/MacPanel")
    (home / "Data/MacPanel").mkdir(parents=True)
    with pytest.raises(SystemExit):
        F.add("Data")
    assert "memuat MacPanel" in capsys.readouterr().err


def test_a_link_is_refused_also_halfway(home, capsys):
    (home / "pintu").symlink_to(home / "Documents")
    for p in ("pintu", "pintu/kerja"):
        with pytest.raises(SystemExit):
            F.add(p)
        assert "tautan" in capsys.readouterr().err


def test_macos_that_waits_for_an_answer_counts_as_denied(home, monkeypatch):
    def hang(*a, **k):
        raise subprocess.TimeoutExpired(a[0], k["timeout"])

    monkeypatch.setattr(F.subprocess, "run", hang)
    assert F.state("Documents/kerja") == "denied"


def test_a_damaged_list_is_not_overwritten(home, capsys):
    F.FILE.parent.mkdir(parents=True)
    F.FILE.write_text("{rusak")
    assert F.read() == []
    with pytest.raises(SystemExit):
        F.add("Documents/kerja")
    assert "rusak" in capsys.readouterr().err and F.FILE.read_text() == "{rusak"


def test_entries_written_by_hand_are_checked_again(home):
    F.FILE.parent.mkdir(parents=True)
    F.FILE.write_text(json.dumps({"folders": [{"path": ".ssh"}, {"path": "Documents/kerja"}, {"path": "Documents/kerja/dalam"}, "x", {"path": 3}]}))
    assert [r["path"] for r in F.read()] == ["Documents/kerja"]


def test_browse_hides_library_and_says_why(home, capsys):
    F.browse("")
    d = json.loads(capsys.readouterr().out)
    assert {f["name"]: bool(f["why"]) for f in d["folders"]} == {"Developer": True, "Documents": False, "MacPanel": True}
    F.browse("Documents")
    assert [f["path"] for f in json.loads(capsys.readouterr().out)["folders"]] == ["Documents/kerja", "Documents/lain"]
    with pytest.raises(SystemExit):
        F.browse("Documents/../.ssh")
