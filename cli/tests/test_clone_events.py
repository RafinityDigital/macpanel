"""The schedules (EVENT) in the database of a cloned site, on real MariaDB and MySQL servers: temporary data folders, their own sockets and free ports. The
databases of this machine are not touched.

Run: MACPANEL_DB_INTEGRATION=1 pytest cli/tests/test_clone_events.py
"""

import contextlib
import io
import subprocess
import time

import pytest
from labcli import cli, db, dbcore, dbusers, dbver, install, restoredb
from labcli import dbswitch as sw
from test_restoredb import REAL_DB

EVENTS = """
CREATE TABLE toko.kirim(n int);
CREATE EVENT toko.tagih ON SCHEDULE EVERY 1 SECOND DO INSERT INTO toko.kirim VALUES (1);
CREATE EVENT toko.`akhir bulan` ON SCHEDULE EVERY 1 SECOND ON COMPLETION PRESERVE COMMENT 'ENABLE' DO INSERT INTO toko.kirim VALUES (2);
CREATE EVENT toko.mati ON SCHEDULE EVERY 1 SECOND DISABLE DO INSERT INTO toko.kirim VALUES (3);
"""


def names_of(server, database):
    rows = sw.my_cli(server, f"SELECT event_name, status FROM information_schema.events WHERE event_schema='{database}'").stdout.splitlines()
    return dict(r.split("\t") for r in rows)


def count(server, database):
    return int(sw.my_cli(server, f"SELECT COUNT(*) FROM {database}.kirim").stdout)


@pytest.fixture(params=["mariadb", "mysql"])
def server(request, tmp_path, monkeypatch):
    """One real server with the project "toko" in it, and `macpanel db ...` pointed at it."""
    eng = request.param
    i = sw.new_temp(eng, dbver.active(eng))
    assert i.port not in (3306, 3307, 5432)
    try:
        sw.init_start(i)
        cred = tmp_path / "cred"
        (cred / "projects").mkdir(parents=True)
        (cred / "db.env").write_text(f"{sw.ROOT_KEY[eng]}={i.rootpw}\n")
        for m in (dbcore, db, restoredb, dbusers):
            monkeypatch.setattr(m, "PROJ", cred / "projects")
        monkeypatch.setattr(dbcore, "CRED", cred)
        monkeypatch.setattr(dbusers, "USERS_F", cred / "dbusers.json")
        monkeypatch.setattr(db, "BK", tmp_path / "backup")
        monkeypatch.setitem(dbcore.ENG, eng, dict(dbcore.ENG[eng], port=i.port))
        monkeypatch.setattr(install, "lab", lab)
        for n in ("toko", "salinan"):
            install.need(lab("db", "create", n, "--engine", eng), "buat")
        sw.my_cli(i, "SET GLOBAL event_scheduler=ON;" + EVENTS)
        yield i
    finally:
        sw.destroy_temp(i)


def lab(*args, inp=None, timeout=900):
    """`macpanel ...` in this process, so that it sees the temporary server."""
    out, err, rc = io.StringIO(), io.StringIO(), 0
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            a = cli.build_parser().parse_args(args)
            cli.HANDLERS[a.mod](a)
        except SystemExit as e:
            rc = e.code or 0
    return subprocess.CompletedProcess(args, rc, out.getvalue(), err.getvalue())


@REAL_DB
def test_the_schedules_of_the_copy_never_run_and_the_source_goes_on(server, capsys):
    time.sleep(1.5)
    install.copy_db("toko", "salinan", server.eng)
    said, had, at = capsys.readouterr().out, count(server, "salinan"), count(server, "toko")
    time.sleep(3)
    assert names_of(server, "salinan") == {"tagih": "DISABLED", "akhir bulan": "DISABLED", "mati": "DISABLED"}
    assert count(server, "salinan") == had, "a schedule of the copy ran"
    assert names_of(server, "toko") == {"tagih": "ENABLED", "akhir bulan": "ENABLED", "mati": "DISABLED"} and count(server, "toko") > at, "the source has to go on"
    assert "OK: jadwal di database salinan (EVENT) mati: " in said and all(n in said for n in ("tagih", "akhir bulan", "mati"))
    assert not list(db.BK.glob("*.sql.gz")), "the intermediate dump should be cleaned up"


@REAL_DB
def test_the_schedules_are_already_off_while_the_dump_is_loaded(server, monkeypatch):
    """A large dump takes minutes. Turned off only afterwards, they would run until then."""
    monkeypatch.setattr(restoredb, "disable_events", lambda *_: [])
    install.copy_db("toko", "salinan", server.eng)
    assert set(names_of(server, "salinan").values()) == {"DISABLED"}


@REAL_DB
def test_what_the_pattern_misses_is_turned_off_afterwards(server, monkeypatch):
    monkeypatch.setattr(restoredb, "event_off", lambda raw: raw)
    install.copy_db("toko", "salinan", server.eng)
    assert set(names_of(server, "salinan").values()) == {"DISABLED"}


@REAL_DB
def test_an_ordinary_restore_keeps_the_schedules_on(server):
    dump = install.dump_path(install.need(lab("db", "dump", "toko", "--engine", server.eng), "dump"))
    mine = dump.rename(dump.with_name(dump.name.replace("toko-", "salinan-", 1)))
    install.need(lab("db", "restore", "salinan", "--engine", server.eng, "--file", str(mine)), "pulihkan")
    assert names_of(server, "salinan") == {"tagih": "ENABLED", "akhir bulan": "ENABLED", "mati": "DISABLED"}
