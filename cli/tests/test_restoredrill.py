"""macpanel restore drill: when it runs, what it records, and that a dump is loaded without the lines that would lock the loader out."""

import gzip
import io
import json
import os
import sqlite3
from types import SimpleNamespace

import pytest
from labcli import restoredb
from labcli import restoredrill as D
from labcli.setup import SetupError

DAY = 86400


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(D, "STATE", tmp_path / "restore-drill.json")
    monkeypatch.setattr(D, "ROOT", tmp_path / "MacPanel")
    monkeypatch.setattr(D.box, "verify", lambda f: ["a", "b"])
    folder = tmp_path / "20260102-030405"
    folder.mkdir()
    (folder / "SHA256SUMS").touch()
    monkeypatch.setattr(D.box, "find_backup", lambda n: folder)
    monkeypatch.setattr(D.plan, "lock", lambda: io.StringIO())
    monkeypatch.setattr(D.plan, "running", lambda: False)
    return folder


def args(**k):
    return SimpleNamespace(**{"backup": None, "every": None, "json": False, "auto": False, "lang": "id", **k})


@pytest.mark.parametrize(
    "every, last, want",
    [
        (7, None, True),
        (0, None, False),
        (7, {"backup": "b", "ok": True, "at": 0}, False),  # this one was tested already
        (7, {"backup": "a", "ok": True, "at": 100 * DAY - 3 * DAY}, False),
        (7, {"backup": "a", "ok": True, "at": 100 * DAY - 7 * DAY + 600}, True),  # a schedule at the same hour is not skipped by minutes
        (7, {"backup": "a", "ok": False, "at": 100 * DAY - DAY}, True),  # after a failure every new backup is tested
        (7, {"backup": "b", "ok": False, "at": 100 * DAY - DAY}, False),
    ],
)
def test_due(every, last, want):
    assert D.due({"every": every, "last": last}, "b", 100 * DAY) is want


def test_a_good_backup_is_recorded(world, capsys):
    (world / "panel.db").touch()
    with sqlite3.connect(world / "panel.db") as c:
        c.execute("CREATE TABLE a (x)")
    (world / "secrets.tar.gz.age").write_text("x")
    (world / "docker-gitea-pgsql.sql.gz").write_text("x")
    assert D.cmd(args()) == 0
    last = D.load()["last"]
    assert last["ok"] and last["backup"] == world.name
    assert [(p["id"], p["ok"], p.get("skip")) for p in last["parts"]] == [("files", True, None), ("panel", True, None), ("docker", True, "read"), ("secrets", True, "key")]
    assert D.STATE.stat().st_mode & 0o777 == 0o600
    assert list((D.ROOT / "backup/.work").iterdir()) == []
    capsys.readouterr()
    assert D.cmd(args(auto=True)) == 0 and capsys.readouterr().out == ""


def test_a_damaged_part_fails_and_the_rest_is_still_tested(world, capsys):
    (world / "config.tar.gz").write_bytes(b"bukan gzip")
    with sqlite3.connect(world / "panel.db") as c:
        c.execute("CREATE TABLE a (x)")
    assert D.cmd(args()) == 1
    parts = {p["id"]: p for p in D.load()["last"]["parts"]}
    assert not parts["config"]["ok"] and parts["config"]["error"] and parts["panel"]["ok"]
    assert "GAGAL" in capsys.readouterr().out


def test_changed_files_stop_the_test(world, monkeypatch):
    def changed(_):
        raise SetupError("SHA256SUMS tidak cocok")

    monkeypatch.setattr(D.box, "verify", changed)
    (world / "panel.db").write_text("x")
    assert D.cmd(args()) == 1
    assert [p["id"] for p in D.load()["last"]["parts"]] == ["files"]


@pytest.mark.parametrize("auto, code", [(True, 0), (False, 1)])
def test_what_stops_the_test_is_not_held_against_the_backup(world, monkeypatch, capsys, auto, code):
    """No space, no server, a disk that was pulled out: the last real result stays, and the reason is kept beside it."""
    old = {"backup": "20260101-000000", "at": 5, "secs": 1, "ok": True, "parts": []}
    (world / "panel.db").write_text("x")

    def pulled(*a):
        (world / "SHA256SUMS").unlink()
        raise OSError(5, "Input/output error")

    def full(*a):
        raise OSError(28, "No space left on device")

    for stop, why in ((full, "disk Mac penuh"), (lambda *a: D.room(1 << 60, world), "ruang disk kurang"), (pulled, "terlepas")):
        D.save(last=old, halted=None)
        monkeypatch.setattr(D, "panel_db", stop)
        assert D.cmd(args(auto=auto)) == code
        st = D.load()
        assert st["last"] == old and why in st["halted"]["why"] and why in capsys.readouterr().out
        assert D.due(st, world.name, 100 * DAY), "it is tried again after the next backup"


def test_a_good_result_clears_the_reason(world):
    D.save(halted={"backup": "x", "at": 1, "why": "y"})
    assert D.cmd(args()) == 0 and D.load()["halted"] is None


def test_a_server_that_does_not_start_is_not_a_bad_dump(world, monkeypatch, tmp_path):
    (tmp_path / "mariadbd").touch()

    def broken(_):
        raise D.sw.SwitchError("server tidak menyala")

    monkeypatch.setattr(D.dbver, "active", lambda e: "11.8")
    monkeypatch.setattr(D.dbver, "bindir", lambda e, v: f"{tmp_path}{os.sep}")
    monkeypatch.setattr(D.restoredb, "databases", lambda p, e: {})
    monkeypatch.setattr(D.sw, "new_temp", lambda e, v: "inst")
    monkeypatch.setattr(D.sw, "destroy_temp", lambda i: None)
    monkeypatch.setattr(D.sw, "init_start", broken)
    with pytest.raises(D.Halted, match="tidak menyala"):
        D.database(world, "mariadb")


def test_interval(world, capsys):
    assert D.cmd(args(every=14)) == 0 and D.load()["every"] == 14
    assert D.cmd(args(every=91)) == 1
    capsys.readouterr()
    D.cmd(args(json=True))
    assert json.loads(capsys.readouterr().out) == {"every": 14, "last": None, "halted": None, "running": False}
    D.STATE.write_text("rusak")
    assert D.load() == {"every": 7, "last": None, "halted": None}


def test_a_database_that_did_not_arrive_fails(world, monkeypatch, tmp_path):
    binary = tmp_path / "bin/"
    binary.mkdir()
    (binary / "mariadbd").touch()
    gone = []
    monkeypatch.setattr(D.dbver, "active", lambda e: "11.8")
    monkeypatch.setattr(D.dbver, "bindir", lambda e, v: f"{binary}{os.sep}")
    monkeypatch.setattr(D.restoredb, "databases", lambda p, e: {"toko": {"tables": 2, "size": 10}, "blog": {"tables": 1, "size": 10}})
    monkeypatch.setattr(D.sw, "new_temp", lambda e, v: "inst")
    monkeypatch.setattr(D.sw, "init_start", lambda i: None)
    monkeypatch.setattr(D.sw, "destroy_temp", gone.append)
    monkeypatch.setattr(D.sw, "user_dbs", lambda i: ["toko"])
    monkeypatch.setattr(D.sw, "table_rows", lambda i, d: {"a": 5})
    monkeypatch.setattr(D, "load_dump", lambda i, p: None)
    with pytest.raises(SetupError, match="blog, toko"):
        D.database(world, "mariadb")
    assert gone == ["inst"]


def test_the_account_that_loads_the_dump_keeps_its_rights():
    dump = b"CREATE ROLE dev;\nALTER ROLE dev WITH NOSUPERUSER;\nCREATE ROLE devops;\nALTER ROLE devops WITH LOGIN;\n\\connect toko\nALTER ROLE dev isi data\n"
    got = b"".join(restoredb.dump_parts("pgsql", io.BytesIO(dump)))
    assert got == b"CREATE ROLE devops;\nALTER ROLE devops WITH LOGIN;\n\\connect toko\nALTER ROLE dev isi data\n"
    assert b"".join(restoredb.dump_parts("mysql", io.BytesIO(dump))) == dump


def test_both_root_accounts_are_made_before_their_password_is_set():
    sql = restoredb.root_again("pw")
    for who in ("'root'@'127.0.0.1'", "'root'@'localhost'"):
        assert sql.index(f"CREATE USER IF NOT EXISTS {who}") < sql.index(f"GRANT ALL ON *.* TO {who}") < sql.index(f"ALTER USER {who}")


def test_a_cut_off_archive_is_noticed(tmp_path):
    (tmp_path / "folders.tar.gz").write_bytes(gzip.compress(b"x" * 5000)[:-20])
    with pytest.raises((SetupError, OSError, *D.idx.DAMAGED)):
        D.folders(tmp_path, None)
