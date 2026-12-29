"""Database and password CRUD when the server or the disk refuses halfway. The server is a fake: `my_run`/`pg_run`/`sql_as` are answered by a small model
that keeps databases, users, and passwords per host, so that the final state is tested, not the SQL text."""

import os
import re
import subprocess
import types

import pytest
from labcli import db as D
from labcli import dbcore as C
from labcli import dbusers as U


class Server:
    """One engine. users: {(name, host): password} for MySQL/MariaDB; (name, "") for PostgreSQL."""

    def __init__(self, eng):
        self.eng, self.dbs, self.users, self.fail, self.sql = eng, set(), {}, {}, []

    def answer(self, rc=0, out="", err=""):
        return subprocess.CompletedProcess([], rc, out, err)

    def run(self, sql=None, args=(), stdin=None, binary="cli", eng=None, db="postgres"):
        self.sql.append(sql)
        for m in re.finditer(r"SELECT COUNT\(\*\) FROM (information_schema\.schemata|pg_database|mysql\.user|pg_roles) WHERE \w+='(\w+)'", sql):
            pool = self.dbs if m.group(1) in ("information_schema.schemata", "pg_database") else {u for u, _ in self.users}
            n = sum(1 for x in pool if x == m.group(2)) if pool is self.dbs else sum(1 for u, _ in self.users if u == m.group(2))
            return self.answer(out=f"{n}\n")
        for st in (s.strip() for s in sql.split(";")):  # stops at the first statement that fails, like the real client
            for pat, err in self.fail.items():
                if re.search(pat, st):
                    return self.answer(1, err=err)
            r = self.one(st)
            if r:
                return self.answer(1, err=r)
        return self.answer()

    def one(self, st):
        if m := re.match(r"CREATE DATABASE [`\"](\w+)", st):
            self.dbs.add(m.group(1))
        elif m := re.match(r"DROP DATABASE IF EXISTS [`\"](\w+)", st):
            self.dbs.discard(m.group(1))
        elif m := re.match(r"(CREATE|ALTER) (USER|ROLE)( IF EXISTS)? ['\"]?(\w+)['\"]?(?:@'([\w.]+)')?.*?(?:BY|PASSWORD) '([^']*)'", st):
            k = (m.group(4), m.group(5) or "")
            if m.group(1) == "CREATE" and k in self.users:
                return f"ERROR 1396: Operation CREATE USER failed for {k}"
            if m.group(1) == "ALTER" and k not in self.users:
                return "" if m.group(3) else f"ERROR 1396: Operation ALTER USER failed for {k}"
            self.users[k] = m.group(6)
        elif m := re.match(r"DROP (USER|ROLE) IF EXISTS ['\"](\w+)['\"](?:@'([\w.]+)')?", st):
            self.users.pop((m.group(2), m.group(3) or ""), None)
        return ""

    def login(self, eng, pw, sql):
        """`sql_as`: logs in over TCP 127.0.0.1 as root. The account 'root'@'127.0.0.1' is more specific than 'root'@'localhost'."""
        who = ("dev", "") if self.eng == "pgsql" else next((k for k in (("root", "127.0.0.1"), ("root", "localhost")) if k in self.users), None)
        if who is None or self.users[who] != pw:
            return self.answer(1, err="Access denied")
        return self.run(sql) if not sql.startswith("SELECT") else self.answer(out="1\n")


@pytest.fixture
def box(tmp_path, monkeypatch):
    b = types.SimpleNamespace(home=tmp_path, proj=tmp_path / "cred/projects", srv={e: Server(e) for e in ("mariadb", "mysql", "pgsql")})
    b.proj.mkdir(parents=True)
    b.root = tmp_path / "cred/db.env"
    b.root.write_text("MARIADB_ROOT_PASSWORD=lama\nMYSQL_ROOT_PASSWORD=lama\nPOSTGRES_PASSWORD=lama\n")
    my = lambda sql=None, args=(), stdin=None, binary="cli", eng="mysql": b.srv[eng].run(sql)
    pg = lambda sql=None, args=(), db="postgres", binary="psql": b.srv["pgsql"].run(sql)
    for m in (C, D, U):
        for k, v in dict(PROJ=b.proj, CRED=tmp_path / "cred", my_run=my, pg_run=pg).items():
            if hasattr(m, k):
                monkeypatch.setattr(m, k, v)
    monkeypatch.setattr(U, "USERS_F", tmp_path / "cred/dbusers.json")
    monkeypatch.setattr(U, "sql_as", lambda eng, pw, sql: b.srv[eng].login(eng, pw, sql))
    monkeypatch.setattr(D, "BK", tmp_path / "backup")
    monkeypatch.setattr("builtins.input", lambda *_: "toko")
    return b


def ns(**kw):
    return types.SimpleNamespace(**{"name": "toko", "engine": "mariadb", "env": None, "password_stdin": False, **kw})


def made(box, eng, name="toko"):
    D.cmd_create(ns(name=name, engine=eng))
    return box.proj / f"{name}.{eng}.env"


# ---------------------------------------------------------------- hapus


@pytest.mark.parametrize("eng", ["mariadb", "mysql", "pgsql"])
def test_a_refused_drop_is_not_reported_as_done(box, monkeypatch, capsys, eng):
    """PostgreSQL refuses DROP DATABASE while the app is still connected. Before: "OK: deleted", exit 0, and the credentials were gone as well."""
    cred = made(box, eng)
    monkeypatch.setattr(D, "cmd_dump", lambda a: None)
    box.srv[eng].fail["DROP DATABASE"] = 'ERROR:  database "toko" is being accessed by other users'
    with pytest.raises(SystemExit) as e:
        D.cmd_drop(ns(engine=eng))
    out = capsys.readouterr()
    assert e.value.code and "OK: 'toko' dihapus" not in out.out and "being accessed" in out.err
    assert "toko" in box.srv[eng].dbs and cred.exists(), "the database still exists, so its credentials must stay"


def test_a_refused_drop_keeps_the_extra_users(box, monkeypatch, capsys):
    made(box, "pgsql")
    U.cmd_user_add(ns(engine="pgsql", user="laporan", privs="ro"))
    monkeypatch.setattr(D, "cmd_dump", lambda a: None)
    box.srv["pgsql"].fail["DROP DATABASE"] = "ERROR:  database is being accessed by other users"
    with pytest.raises(SystemExit):
        D.cmd_drop(ns(engine="pgsql"))
    assert ("laporan", "") in box.srv["pgsql"].users and U.users_load(), "the database was not deleted after all: its extra user is still in use"


@pytest.mark.parametrize("eng", ["mariadb", "mysql", "pgsql"])
def test_a_drop_removes_database_users_and_credentials(box, monkeypatch, capsys, eng):
    cred = made(box, eng)
    U.cmd_user_add(ns(engine=eng, user="laporan", privs="ro"))
    monkeypatch.setattr(D, "cmd_dump", lambda a: None)
    D.cmd_drop(ns(engine=eng))
    s = box.srv[eng]
    assert not s.dbs and not s.users and not cred.exists() and U.users_load() == {}


# ---------------------------------------------------------------- create


@pytest.mark.parametrize("eng", ["mariadb", "mysql", "pgsql"])
def test_create_never_deletes_a_user_that_was_already_there(box, capsys, eng):
    """The name of the new database equals that of an existing user (an extra user of another project, or one created by hand): CREATE USER fails, and the
    cleanup then used to delete that old user along with its access."""
    hosts = [""] if eng == "pgsql" else ["127.0.0.1", "localhost"]
    for h in hosts:
        box.srv[eng].users["toko", h] = "milik-orang-lain"
    before = dict(box.srv[eng].users)
    with pytest.raises(SystemExit):
        D.cmd_create(ns(engine=eng))
    assert box.srv[eng].users == before, "the existing user was deleted"
    assert "toko" not in box.srv[eng].dbs and not (box.proj / f"toko.{eng}.env").exists()
    assert "sudah" in capsys.readouterr().err


def test_overwriting_db_values_in_a_project_env_keeps_a_copy(box, tmp_path):
    env = tmp_path / "situs.env"
    env.write_text("APP_KEY=base64:kunci\nDB_HOST=db.contoh.example\nDB_PASSWORD=sandi-server-lain\n")
    D.cmd_create(ns(env=str(env)))
    assert "APP_KEY=base64:kunci" in env.read_text() and "sandi-server-lain" not in env.read_text()
    baks = list(tmp_path.glob("situs.env.bak.*"))
    assert len(baks) == 1 and "sandi-server-lain" in baks[0].read_text(), "the old credentials are gone without a backup"
    assert baks[0].stat().st_mode & 0o077 == 0 and env.stat().st_mode & 0o077 == 0


class Full(Exception):
    pass


def disk_full(monkeypatch, name):
    """Writing the file `name` fails halfway, as on a full disk: the file that was opened for writing is already truncated."""
    from pathlib import Path

    real = Path.write_text

    def write(self, data, *a, **kw):
        if name in self.name:
            real(self, data[: len(data) // 3], *a, **kw)
            raise OSError(28, "No space left on device")
        return real(self, data, *a, **kw)

    monkeypatch.setattr(Path, "write_text", write)


def test_a_full_disk_does_not_truncate_the_project_env(box, tmp_path, monkeypatch):
    env = tmp_path / "situs.env"
    env.write_text("APP_KEY=base64:kunci\nAPP_NAME=Toko\nDB_HOST=x\n")
    disk_full(monkeypatch, "situs.env")
    with pytest.raises((SystemExit, OSError)):
        C.write_env_file(env, {"DB_HOST": "127.0.0.1"})
    assert env.read_text() == "APP_KEY=base64:kunci\nAPP_NAME=Toko\nDB_HOST=x\n", "APP_KEY is gone: the app's encrypted data can no longer be read"


# ---------------------------------------------------------------- passwords


@pytest.mark.parametrize("eng", ["mariadb", "mysql", "pgsql"])
def test_project_password_goes_back_when_it_cannot_be_saved(box, monkeypatch, eng):
    """The server already uses the new password, but its file could not be written: that random password is never shown, so the app is locked out."""
    cred = made(box, eng)
    before, text = dict(box.srv[eng].users), cred.read_text()
    disk_full(monkeypatch, f"toko.{eng}.env")
    with pytest.raises((SystemExit, OSError)):
        U.cmd_passwd(ns(engine=eng))
    assert cred.read_text() == text and box.srv[eng].users == before, "the server and the credentials file no longer match"


ROOT = {"mariadb": "MARIADB_ROOT_PASSWORD", "mysql": "MYSQL_ROOT_PASSWORD", "pgsql": "POSTGRES_PASSWORD"}
ACCOUNTS = {
    "mariadb-lab": ("mariadb", [("root", "localhost"), ("root", "127.0.0.1")]),
    "mariadb-brew": ("mariadb", [("root", "localhost")]),
    "mysql-lab": ("mysql", [("root", "localhost"), ("root", "127.0.0.1")]),  # `macpanel setup db mysql` and `macpanel db switch` create both
    "mysql-brew": ("mysql", [("root", "localhost")]),
    "pgsql": ("pgsql", [("dev", "")]),
}


@pytest.mark.parametrize("case", ACCOUNTS)
def test_root_password_changes_for_every_root_account(box, capsys, case):
    eng, accounts = ACCOUNTS[case]
    box.srv[eng].users = dict.fromkeys(accounts, "lama")
    U.cmd_root_passwd(ns(engine=eng))
    new = C.load_root()[ROOT[eng]]
    assert new != "lama" and set(box.srv[eng].users.values()) == {new}
    assert new in capsys.readouterr().out


@pytest.mark.parametrize("case", ACCOUNTS)
def test_root_password_goes_back_when_db_env_cannot_be_written(box, monkeypatch, case):
    eng, accounts = ACCOUNTS[case]
    box.srv[eng].users = dict.fromkeys(accounts, "lama")
    text = box.root.read_text()
    disk_full(monkeypatch, "db.env")
    with pytest.raises((SystemExit, OSError)):
        U.cmd_root_passwd(ns(engine=eng))
    assert box.root.read_text() == text and set(box.srv[eng].users.values()) == {"lama"}, "root is locked out: the new password is not stored anywhere"


def test_failed_extra_user_leaves_nothing_that_blocks_the_next_try(box, capsys):
    """PostgreSQL: DROP ROLE is refused while the role still holds privileges, so the remaining ones must be released first (DROP OWNED BY)."""
    made(box, "pgsql")
    s = box.srv["pgsql"]
    s.fail["GRANT SELECT ON ALL TABLES"] = "ERROR:  permission denied"
    plain = s.one

    def one(st):
        if st.startswith("GRANT CONNECT"):
            s.owned = True
        if st.startswith("DROP OWNED BY"):
            s.owned = False
        if st.startswith("DROP ROLE") and getattr(s, "owned", False):
            return 'ERROR:  role "laporan" cannot be dropped because some objects depend on it'
        return plain(st)

    s.one = one
    with pytest.raises(SystemExit):
        U.cmd_user_add(ns(engine="pgsql", user="laporan", privs="ro"))
    s.fail.clear()
    U.cmd_user_add(ns(engine="pgsql", user="laporan", privs="ro"))
    assert "pgsql/laporan" in U.users_load()


# ---------------------------------------------------------------- restored databases: their user does not always have the same name


def restored(box, eng, user="toko_2"):
    """A restore from a backup uses another user name when `toko` already belongs to another project (restoredb.pick_user)."""
    s, hosts = box.srv[eng], [""] if eng == "pgsql" else ["127.0.0.1", "localhost"]
    s.dbs.add("toko")
    for h in hosts:
        s.users["toko", h] = "milik-proyek-lain"
        s.users[user, h] = "sandi-lama"
    C.write_env_file(box.proj / f"toko.{eng}.env", D.env_values(eng, "toko", user, "sandi-lama"))
    return hosts


@pytest.mark.parametrize("eng", ["mariadb", "mysql", "pgsql"])
def test_changing_a_password_touches_the_user_in_the_credentials(box, eng):
    hosts = restored(box, eng)
    U.cmd_passwd(ns(engine=eng))
    new = C.project_cred("toko", eng)["DB_PASSWORD"]
    assert {box.srv[eng].users["toko", h] for h in hosts} == {"milik-proyek-lain"}, "the password of another project changed too"
    assert new != "sandi-lama" and {box.srv[eng].users["toko_2", h] for h in hosts} == {new}


@pytest.mark.parametrize("eng", ["mariadb", "mysql", "pgsql"])
def test_dropping_removes_the_user_in_the_credentials_only(box, monkeypatch, eng):
    hosts = restored(box, eng)
    monkeypatch.setattr(D, "cmd_dump", lambda a: None)
    D.cmd_drop(ns(engine=eng))
    assert set(box.srv[eng].users) == {("toko", h) for h in hosts}, "the user of another project was deleted, or this database's user was left behind"


@pytest.mark.parametrize("eng", ["mariadb", "pgsql"])
def test_the_user_list_shows_the_real_owner(box, capsys, eng):
    import json

    restored(box, eng)
    capsys.readouterr()
    U.cmd_user_list(ns(engine=eng))
    assert json.loads(capsys.readouterr().out)["users"][0]["user"] == "toko_2"


def test_extra_postgres_users_get_rights_from_the_real_owner(box):
    restored(box, "pgsql")
    U.cmd_user_add(ns(engine="pgsql", user="laporan", privs="all"))
    sql = "\n".join(q for q in box.srv["pgsql"].sql if q and "laporan" in q)
    assert 'FOR ROLE "toko_2"' in sql and 'GRANT "toko_2" TO "laporan"' in sql and '"toko" TO "laporan"' not in sql.replace('DATABASE "toko" TO', "")


def test_an_unreadable_user_register_is_not_treated_as_empty(box):
    """Before: a damaged file was read as empty, then rewritten with just one user; the other users could no longer be managed."""
    made(box, "mariadb")
    U.USERS_F.write_text('{"mariadb/lama": {"db": "toko", "privs": "ro"')
    before = U.USERS_F.read_text()
    with pytest.raises(SystemExit):
        U.cmd_user_add(ns(user="laporan", privs="ro"))
    assert U.USERS_F.read_text() == before and not any(u == "laporan" for u, _ in box.srv["mariadb"].users)


# ---------------------------------------------------------------- dump


def dumper(box, monkeypatch, body):
    f = box.home / "bin/mariadb-dump"
    f.parent.mkdir(exist_ok=True)
    f.write_text("#!/bin/bash\n" + body)
    f.chmod(0o755)
    monkeypatch.setitem(C.ENG["mariadb"], "bin", str(f.parent) + "/")
    box.srv["mariadb"].dbs.add("toko")


def test_a_dump_that_is_cut_off_is_not_listed(box, monkeypatch, capsys):
    """A truncated .sql.gz file used to have its valid name already, so it showed up as the newest dump and `macpanel db restore` picked it."""
    import gzip

    dumper(box, monkeypatch, "echo 'CREATE TABLE a (id int);'; echo 'INSERT INTO a VALUES (1);'")
    real, seen = gzip.GzipFile.write, []

    def full(self, data):
        seen.append(D.dump_files("toko", "mariadb"))  # the state left behind when the process is killed (SIGKILL) right here
        real(self, bytes(data)[:10])
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(gzip.GzipFile, "write", full)
    with pytest.raises((SystemExit, OSError)):
        D.cmd_dump(ns())
    assert seen == [[]] and D.dump_files("toko", "mariadb") == [], "a truncated dump shows up as a valid dump"
    monkeypatch.setattr(gzip.GzipFile, "write", real)
    dead, live = D.BK / ".toko-mariadb-20260101-000000.sql.gz.part", D.BK / ".lain-pgsql-20260102-000000.sql.gz.part"
    for f in (dead, live):
        f.write_bytes(b"x")
    os.utime(dead, (1_700_000_000, 1_700_000_000))
    D.cmd_dump(ns())
    assert len(D.dump_files("toko", "mariadb")) == 1 and not dead.exists(), "the leftovers of a killed process should be cleaned up by the next dump"
    assert live.exists(), "a dump that another process is writing must not be thrown away"


def test_a_large_dump_is_not_held_in_memory(box, monkeypatch):
    import gzip
    import tracemalloc

    dumper(box, monkeypatch, "yes 'INSERT INTO t VALUES (1);' | head -c 60000000")
    tracemalloc.start()
    D.cmd_dump(ns())
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    (f,) = D.dump_files("toko", "mariadb")
    with gzip.open(f) as g:
        n = sum(len(b) for b in iter(lambda: g.read(1 << 20), b""))
    assert n == 60000000 and f.stat().st_mode & 0o077 == 0
    assert peak < 20_000_000, f"puncak memori {peak >> 20} MB untuk dump 57 MB"


def test_a_failed_dump_leaves_no_file(box, monkeypatch, capsys):
    dumper(box, monkeypatch, "echo separuh; echo 'mariadb-dump: Error 2013: Lost connection' >&2; exit 3")
    with pytest.raises(SystemExit):
        D.cmd_dump(ns())
    assert "Lost connection" in capsys.readouterr().err and not list(D.BK.iterdir())


@pytest.mark.parametrize("name", ["toko\n", "toko\nx"])
def test_names_with_a_newline_are_refused(name):
    with pytest.raises(SystemExit):
        C.check_name(name)
