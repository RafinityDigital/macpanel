"""A restore that dies halfway (job timeout, power cut, Terminal closed) while a database is only half loaded, and is then run again.

The server is a fake: databases and users survive the "death" of the process, like on a real server.
"""

import gzip
import types

import pytest
from labcli import db, dbcore, restoredb
from labcli import restoreplan as P
from labcli import restorerun as R
from labcli.setup import SetupError
from test_restorebox import backup, entry
from test_restorerun import args, mac, site_files, state  # noqa: F401 - fixture

DUMP = b"""-- MariaDB dump
--
-- Current Database: `toko`
--

CREATE DATABASE /*!32312 IF NOT EXISTS*/ `toko`;

USE `toko`;
CREATE TABLE `satu` (x int);
CREATE TABLE `dua` (x int);
CREATE TABLE `tiga` (x int);
"""
ENV = b"APP_KEY=k\nDB_CONNECTION=mysql\nDB_HOST=127.0.0.1\nDB_PORT=3306\nDB_DATABASE=toko\nDB_USERNAME=toko\nDB_PASSWORD=sandi-lama-toko\n"


class Killed(BaseException):
    """SIGKILL: no cleanup gets a chance to run."""


class Server:
    def __init__(self):
        self.dbs, self.users, self.dead, self.kill_after, self.dumped = {}, {}, False, None, []

    def alive(self):
        if self.dead:
            raise Killed

    def exists(self, eng, n):
        self.alive()
        return n in self.dbs

    def make_db(self, eng, n, user, pw):
        self.alive()
        assert n not in self.dbs and user not in self.users
        self.dbs[n], self.users[user] = [], pw
        return ""

    def load(self, eng, n, cred, lines):
        assert self.users[cred["DB_USERNAME"]] == cred["DB_PASSWORD"]
        for raw in lines:
            if raw.startswith(b"CREATE TABLE"):
                self.dbs[n].append(raw)
                if len(self.dbs[n]) == self.kill_after:
                    self.dead = True
                    raise Killed
        return 0, ""

    def cleanup(self, eng, n, user=None):
        self.alive()
        self.dbs.pop(n, None)
        self.users.pop(user or n, None)
        return ""


@pytest.fixture
def srv(mac, monkeypatch, tmp_path):  # noqa: F811
    s, proj = Server(), tmp_path / "cred/projects"
    proj.mkdir(parents=True)
    for m in (R, restoredb, dbcore, db):
        monkeypatch.setattr(m, "PROJ", proj)
    monkeypatch.setattr(P, "exists", s.exists)
    monkeypatch.setattr(restoredb, "exists", s.exists)
    monkeypatch.setattr(restoredb, "user_exists", lambda eng, u: (s.alive(), u in s.users)[1])
    monkeypatch.setattr(restoredb, "count_tables", lambda eng, n: len(s.dbs[n]))
    monkeypatch.setattr(restoredb, "disable_events", lambda eng, n: [])
    monkeypatch.setattr(db, "make_db", s.make_db)
    monkeypatch.setattr(db, "load_lines", s.load)
    monkeypatch.setattr(db, "cleanup", s.cleanup)
    monkeypatch.setattr(db, "cmd_dump", lambda a: s.dumped.append((a.engine, a.name, len(s.dbs[a.name]))))
    s.proj = proj
    s.dir = backup(tmp_path, [*site_files(), entry("MacPanel/wwwroot/toko/.env", ENV)], **{"mariadb-all.sql.gz": gzip.compress(DUMP)})
    return s


def interrupted(srv, at=2):
    srv.kill_after = at
    with pytest.raises(Killed):
        R.apply_backup(args(srv.dir, sites="toko", dbs="mariadb:toko"))
    srv.dead, srv.kill_after = False, None
    assert len(srv.dbs["toko"]) == at, "the server should still have the half-loaded database"


def test_a_half_loaded_database_is_restored_again(srv):
    """Before: "already exists on this Mac", and it could not be chosen again. The site could be used with a database that had only part of its data."""
    interrupted(srv)
    o = P.overlay(state(srv.dir))
    assert o["databases"][0]["blocked"] == "", "a leftover of the restore itself must not count as somebody else's database"
    assert R.apply_backup(args(srv.dir, sites="toko", dbs="mariadb:toko")) == 0
    assert len(srv.dbs["toko"]) == 3 and list(srv.users) == ["toko"] and state(srv.dir)["results"]["db:mariadb:toko"]["status"] == "ok"
    assert srv.dumped == [("mariadb", "toko", 2)], "no database may be deleted without a dump, even when only half of its data is there"
    assert [p.name for p in srv.proj.iterdir()] == ["toko.mariadb.env"]


def test_a_database_someone_made_in_the_meantime_is_not_touched(srv):
    """The user deletes the leftover and then creates their own database with the same name: its official credentials exist, so it belongs to the user."""
    interrupted(srv)
    srv.cleanup("mariadb", "toko", "toko")
    srv.dbs["toko"], srv.users["toko"] = [b"milik pengguna"], "x"
    (srv.proj / "toko.mariadb.env").write_text("DB_USERNAME=toko\nDB_PASSWORD=x\n")
    with pytest.raises(SetupError, match="sudah ada"):
        R.apply_backup(args(srv.dir, dbs="mariadb:toko"))
    assert srv.dbs["toko"] == [b"milik pengguna"] and srv.dumped == []


def test_an_existing_database_is_still_refused(srv):
    srv.dbs["toko"] = [b"milik pengguna"]
    with pytest.raises(SetupError, match="sudah ada"):
        R.apply_backup(args(srv.dir, dbs="mariadb:toko"))
    assert srv.dbs["toko"] == [b"milik pengguna"]


def test_a_user_that_now_belongs_to_another_project_is_kept(srv):
    interrupted(srv)
    (srv.proj / "lain.mariadb.env").write_text("DB_USERNAME=toko\nDB_PASSWORD=x\n")
    with pytest.raises(SetupError, match="sudah ada"):
        R.apply_backup(args(srv.dir, dbs="mariadb:toko"))
    assert "toko" in srv.users


def test_an_ordinary_failure_leaves_no_mark(srv, monkeypatch):
    monkeypatch.setattr(db, "load_lines", lambda *a: (1, "ERROR 1064"))
    assert R.apply_backup(args(srv.dir, dbs="mariadb:toko")) == 1
    assert srv.dbs == {} and srv.users == {} and list(srv.proj.iterdir()) == []


def test_a_failed_cleanup_keeps_the_mark_for_the_next_run(srv, monkeypatch):
    """The server dies in the middle of loading: its cleanup fails too. The next run must still recognize the leftover."""
    real_load, real_clean = db.load_lines, db.cleanup
    monkeypatch.setattr(db, "load_lines", lambda eng, n, cred, lines: (srv.dbs[n].append(b"satu"), (1, "ERROR 2013: Lost connection"))[1])
    monkeypatch.setattr(db, "cleanup", lambda *a: "server tidak jalan")
    assert R.apply_backup(args(srv.dir, dbs="mariadb:toko")) == 1
    monkeypatch.setattr(db, "load_lines", real_load)
    monkeypatch.setattr(db, "cleanup", real_clean)
    assert R.apply_backup(args(srv.dir, dbs="mariadb:toko")) == 0 and len(srv.dbs["toko"]) == 3


def test_leftover_folders_of_any_backup_are_removed(srv, mac):  # noqa: F811
    """Temporary folders from the restore of ANOTHER backup that died halfway used to stay in wwwroot forever (they can be many gigabytes)."""
    old, mine = mac.www / ".pulih-0123456789abcdef-4242", mac.www / ".pulih-catatan"
    for d in (old, mine):
        (d / "x").mkdir(parents=True)
    assert R.apply_backup(args(srv.dir, sites="toko")) == 0
    assert not old.exists() and mine.exists()


def test_a_closed_output_does_not_stop_the_restore(srv, monkeypatch):
    """The panel reloads in the middle of a restore: its output pipe is closed. The sites and databases that follow must still be done."""
    import builtins

    real = builtins.print

    def broken(*a, **k):
        if a and str(a[0]).startswith("["):
            raise BrokenPipeError(32, "Broken pipe")
        real(*a, **k)

    monkeypatch.setattr(builtins, "print", broken)
    assert R.apply_backup(args(srv.dir, sites="toko", dbs="mariadb:toko")) == 0
    assert len(srv.dbs["toko"]) == 3 and types.SimpleNamespace(**state(srv.dir)["results"]["site:toko"]).status == "ok"
