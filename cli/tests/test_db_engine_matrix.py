"""Database matrix by engine: MariaDB (3306), MySQL 8.4 (3307), PostgreSQL (5432) x all `macpanel db` commands, through the real CLI dispatch.

Purpose: the is_my()/pgsql branches in db.py, dbcore.py, dbusers.py must not crash or mix up the port/binary/password on any engine. The database servers are
faked at the subprocess level (mariadb/mysql/psql/dump are never run): the fake checks that every command uses the port of its engine and the right password,
then answers the SQL it knows. Unknown SQL = a failed test, so a new path has to be added to the fake. Credentials, dumps, and the user list are in tmp_path.
"""

import functools
import gzip
import io
import json
import re
import sys
import types
from pathlib import Path

import pytest
from labcli import cli, db, dbcore, dbusers

ENGINES = ["mariadb", "mysql", "pgsql"]
PORT = {"mariadb": 3306, "mysql": 3307, "pgsql": 5432}
BIN = {"mariadb": "mariadb", "mariadb-dump": "mariadb", "mysql": "mysql", "mysqldump": "mysql", "psql": "pgsql", "pg_dump": "pgsql"}
ROOTPW = {"mariadb": "rootma-1234567", "mysql": "rootmy-1234567", "pgsql": "rootpg-1234567"}
KEY = {"mariadb": "MARIADB_ROOT_PASSWORD", "mysql": "MYSQL_ROOT_PASSWORD", "pgsql": "POSTGRES_PASSWORD"}
DUMP = b"-- dump\nCREATE TABLE t1 (id int);\nCREATE TABLE t2 (id int);\nINSERT INTO t1 VALUES (1);\n"


class _R:
    def __init__(self, rc=0, out="", err=""):
        self.returncode, self.stdout, self.stderr = rc, out, err


class FakeServer:
    """Three fake database servers. Key of the state: the engine."""

    def __init__(self):
        self.dbs = {e: set() for e in ENGINES}
        self.users = {e: {} for e in ENGINES}  # name -> password
        self.tables = {}
        self.root = dict(ROOTPW)
        self.down = set()
        self.trust = False  # log_bin_trust_function_creators: only on MySQL is the binlog on by default
        self.calls = []
        self.cred = self.tmp = Path()

    # ---- identification and checks per command
    def _engine(self, cmd, env):
        eng = BIN.get(Path(cmd[0]).name)
        assert eng, f"biner tak dikenal: {cmd[0]}"
        if eng == "pgsql":
            assert not any(a.startswith(("-p", "-P")) for a in cmd), "PostgreSQL should use its default port 5432"
            pw = env.get("PGPASSWORD")
        else:
            assert f"-P{PORT[eng]}" in cmd, f"{eng} harus ke port {PORT[eng]}: {cmd}"
            pw = env.get("MYSQL_PWD")
        user = next((a[2:] for a in cmd if a.startswith("-u") and len(a) > 2), None) or (cmd[cmd.index("-U") + 1] if "-U" in cmd else None)
        user = user or next((a[2:] for a in cmd if a.startswith("-U")), None)
        return eng, user, pw

    def _auth(self, eng, user, pw):
        if eng in self.down:
            return "server tidak jalan"
        if user in ("root", "dev"):
            return None if pw == self.root[eng] else "Access denied (root)"
        return None if self.users[eng].get(user) == pw else f"Access denied ({user})"

    def run(self, cmd, env=None, input=None, text=False, capture_output=False, stdin=None, **kw):
        cmd = list(cmd)
        env = env or {}
        self.calls.append(cmd)
        eng, user, pw = self._engine(cmd, env)
        err = self._auth(eng, user, pw)
        if err:
            return _R(1, b"" if not text else "", err.encode() if not text else err)
        name = Path(cmd[0]).name
        if name in ("mariadb-dump", "mysqldump", "pg_dump"):
            target = cmd[-1]
            assert target in self.dbs[eng], f"dump database yang tidak ada: {target}"
            if eng == "mysql":
                assert "--no-tablespaces" in cmd
            return _R(0, DUMP, b"")
        sql = input if input is not None else (cmd[cmd.index("-e") + 1] if "-e" in cmd else cmd[cmd.index("-c") + 1] if "-c" in cmd else "")
        return _R(0, self.sql(eng, sql, cmd), "")

    def sql(self, eng, sql, cmd):
        s = " ".join(sql.split())
        my = eng != "pgsql"
        dbs, users = self.dbs[eng], self.users[eng]
        if s == "SELECT 1":
            return "1\n"
        if s == "SELECT @@log_bin AND NOT @@log_bin_trust_function_creators":
            assert my
            return "1\n" if eng == "mysql" and not self.trust else "0\n"
        if m := re.fullmatch(r"SET GLOBAL log_bin_trust_function_creators=([01])", s):
            assert eng == "mysql", "this setting needs to be touched only when the binlog is on"
            self.trust = m.group(1) == "1"
            return ""
        if m := re.search(r"schemata WHERE schema_name='(\w+)'" if my else r"pg_database WHERE datname='(\w+)'", s):
            return "1\n" if m.group(1) in dbs else "0\n"
        if "SUM(data_length" in s or "pg_database_size" in s:
            return "".join(f"{d}\t{1024 * (i + 1)}\n" for i, d in enumerate(sorted(dbs)))
        if s.startswith("SELECT schema_name") or s.startswith("SELECT datname"):
            return "".join(f"{d}\n" for d in sorted(dbs))
        if m := re.search(r"COUNT\(\*\) FROM (?:mysql\.user WHERE user|pg_roles WHERE rolname)='(\w+)'", s):
            return "1\n" if m.group(1) in users else "0\n"
        if m := re.search(r"SELECT user,host FROM mysql.user WHERE user='(\w+)'", s):
            return "".join(f"{m.group(1)}\t{h}\n" for h in ("127.0.0.1", "localhost")) if m.group(1) in users else ""
        if m := re.search(r"SELECT rolname FROM pg_roles WHERE rolname='(\w+)'", s):
            return m.group(1) + "\n" if m.group(1) in users else ""
        if "information_schema.tables" in s:
            m = re.search(r"table_schema='(\w+)'", s)
            d = m.group(1) if my and m else cmd[cmd.index("-d") + 1]
            return f"{self.tables.get((eng, d), 0)}\n"
        known = False
        for stmt in filter(None, (x.strip() for x in s.split(";"))):
            if m := re.match(r'CREATE DATABASE [`"](\w+)[`"]', stmt):
                assert m.group(1) not in dbs
                dbs.add(m.group(1))
            elif m := re.match(r"CREATE USER '(\w+)'@'[\w.]+' IDENTIFIED BY '([^']+)'", stmt) or re.match(r"CREATE ROLE \"(\w+)\" LOGIN PASSWORD '([^']+)'", stmt):
                users[m.group(1)] = m.group(2)
            elif m := re.match(r"ALTER USER (?:IF EXISTS )?'(\w+)'@'[\w.]+' IDENTIFIED BY '([^']+)'", stmt) or re.match(r"ALTER ROLE \"?(\w+)\"? PASSWORD '([^']+)'", stmt):
                if m.group(1) in ("root", "dev"):
                    self.root[eng] = m.group(2)
                else:
                    assert m.group(1) in users, f"ALTER user yang tidak ada: {m.group(1)}"
                    users[m.group(1)] = m.group(2)
            elif m := re.match(r'DROP DATABASE IF EXISTS [`"](\w+)[`"]', stmt):
                dbs.discard(m.group(1))
                self.tables.pop((eng, m.group(1)), None)
            elif m := re.match(r"DROP USER IF EXISTS '(\w+)'", stmt) or re.match(r'DROP ROLE IF EXISTS "(\w+)"', stmt):
                users.pop(m.group(1), None)
            elif re.match(r"(GRANT|REVOKE|FLUSH|ALTER DEFAULT PRIVILEGES|DROP OWNED BY)\b", stmt):
                pass
            else:
                raise AssertionError(f"SQL tak dikenal tiruan ({eng}): {stmt[:120]}")
            known = True
        assert known, f"SQL kosong/tak dikenal: {s[:120]}"
        return ""

    def popen(self, cmd, env=None, **kw):
        if Path(cmd[0]).name in ("mariadb-dump", "mysqldump", "pg_dump"):  # the dump is streamed; its error messages go to a file
            r = self.run(cmd, env=env)
            if r.returncode:
                kw["stderr"].write(r.stderr)
            return types.SimpleNamespace(stdout=io.BytesIO(r.stdout), wait=lambda: r.returncode, kill=lambda: None)
        eng, user, pw = self._engine(list(cmd), env or {})
        target = cmd[cmd.index("-d") + 1] if eng == "pgsql" else cmd[-1]
        srv = self

        class Proc:
            def __init__(self):
                self.stdin, self.stdout, self.stderr = io.BytesIO(), io.BytesIO(), io.BytesIO()
                self.stdin.close = lambda: None

            def wait(self):
                err = srv._auth(eng, user, pw)
                if err:
                    self.stderr = io.BytesIO(err.encode())
                    return 1
                assert user == target, "the restore must use the project user, not root"
                assert srv.trust == (eng == "mysql"), "without this setting MySQL refuses triggers and functions of the project user"
                body = self.stdin.getvalue()
                assert b"DEFINER" not in body
                srv.tables[(eng, target)] = srv.tables.get((eng, target), 0) + body.count(b"CREATE TABLE")
                return 0

        p = Proc()
        self.last_proc = p
        return p


@pytest.fixture
def srv(monkeypatch, tmp_path):
    f = FakeServer()
    cred = tmp_path / "cred"
    cred.mkdir()
    (cred / "db.env").write_text("".join(f"{KEY[e]}={ROOTPW[e]}\n" for e in ENGINES))
    fake_sp = types.SimpleNamespace(run=f.run, Popen=f.popen, PIPE=-1, DEVNULL=-3)
    for mod in (dbcore, db, dbusers):
        monkeypatch.setattr(mod, "subprocess", fake_sp)
    for mod in (dbcore, dbusers):
        monkeypatch.setattr(mod, "CRED", cred)
    for mod in (dbcore, db, dbusers):
        monkeypatch.setattr(mod, "PROJ", cred / "projects")
    monkeypatch.setattr(dbusers, "USERS_F", cred / "dbusers.json")
    monkeypatch.setattr(db, "BK", tmp_path / "backup/db")
    f.cred, f.tmp = cred, tmp_path
    return f


@functools.cache
def _parser():
    return cli.build_parser()


def lab(*argv, stdin="", confirm=None):
    a = _parser().parse_args([str(x) for x in argv])
    old_in, old_input = sys.stdin, db.input if hasattr(db, "input") else None
    sys.stdin = io.StringIO(stdin)
    db.input = lambda prompt="": confirm or ""  # confirmation for `db drop` (input() is looked up in the db module first)
    try:
        return cli.HANDLERS[a.mod](a)
    finally:
        sys.stdin = old_in
        if old_input is None:
            del db.input
        else:
            db.input = old_input


def ok(capsys, *argv, **kw):
    try:
        lab(*argv, **kw)
    except SystemExit as e:
        pytest.fail(f"lab {' '.join(map(str, argv))}: die({capsys.readouterr().err.strip()}) code={e.code}")
    return capsys.readouterr().out


def rejected(capsys, *argv, **kw):
    with pytest.raises(SystemExit) as e:
        lab(*argv, **kw)
    assert e.value.code == 1
    return capsys.readouterr().err


@pytest.mark.parametrize("chosen", [False, True], ids=["generated-pw", "stdin-pw"])
@pytest.mark.parametrize("privs", ["ro", "rw", "all"])
@pytest.mark.parametrize("eng", ENGINES)
def test_every_engine_full_lifecycle(srv, capsys, eng, privs, chosen):
    E = ["--engine", eng]
    appenv = srv.tmp / "app/.env"
    out = ok(capsys, "db", "create", "toko", *E, "--env", appenv)
    assert "toko" in srv.dbs[eng] and "toko" in srv.users[eng]
    creds = json.loads(ok(capsys, "db", "creds", "toko", *E))
    assert creds["DB_PORT"] == str(PORT[eng]) and creds["DB_CONNECTION"] == ("pgsql" if eng == "pgsql" else "mysql")
    assert creds["DB_PASSWORD"] == srv.users[eng]["toko"], "the saved credentials must match the server"
    assert f"DB_PORT={PORT[eng]}" in appenv.read_text() and (appenv.stat().st_mode & 0o777) == 0o600

    u = json.loads(ok(capsys, "db", "users", "toko", *E))
    assert u["cred"] is True and [x["user"] for x in u["users"]] == ["toko"] * (1 if eng == "pgsql" else 2)

    out = ok(capsys, "db", "list")
    assert out.count("toko") == 1 and "(tidak terjangkau" not in out
    sizes = json.loads(ok(capsys, "db", "sizes"))
    assert list(sizes[eng]) == ["toko"] and all(not v for e, v in sizes.items() if e != eng)

    pw = "PilihanSendiri-98765"
    stdin_kw = dict(stdin=pw + "\n") if chosen else {}
    pwflag = ["--password-stdin"] if chosen else []
    add = json.loads(ok(capsys, "db", "user", "add", "toko", "pembaca", *E, "--privs", privs, *pwflag, **stdin_kw))
    assert add["port"] == PORT[eng] and add["privs"] == privs and ("password" in add) == (not chosen)
    assert srv.users[eng]["pembaca"] == (pw if chosen else add["password"])
    ul = json.loads(ok(capsys, "db", "user", "list", "toko", *E))
    assert ul["port"] == PORT[eng] and [(x["user"], x["privs"]) for x in ul["users"]] == [("toko", "all"), ("pembaca", privs)]
    other = {"ro": "rw", "rw": "all", "all": "ro"}[privs]
    assert json.loads(ok(capsys, "db", "user", "privs", "toko", "pembaca", *E, "--privs", other))["privs"] == other
    res = json.loads(ok(capsys, "db", "user", "passwd", "toko", "pembaca", *E, *pwflag, **stdin_kw))
    assert res["ok"] and srv.users[eng]["pembaca"] == (pw if chosen else res["password"])
    ok(capsys, "db", "user", "remove", "toko", "pembaca", *E)
    assert "pembaca" not in srv.users[eng] and json.loads((srv.cred / "dbusers.json").read_text()) == {}

    out = ok(capsys, "db", "passwd", "toko", *E, *pwflag, **stdin_kw)
    assert "diganti" in out and srv.users[eng]["toko"] == json.loads(ok(capsys, "db", "creds", "toko", *E))["DB_PASSWORD"]

    out = ok(capsys, "db", "dump", "toko", *E)
    dumps = list((srv.tmp / "backup/db").glob(f"toko-{eng}-*.sql.gz"))
    assert len(dumps) == 1 and gzip.decompress(dumps[0].read_bytes()) == DUMP

    out = ok(capsys, "db", "restore", "toko", *E)
    assert "(2 tabel)" in out, "the restore should use the project user on an empty database"
    assert srv.trust is False, "the server setting must be back to what it was"
    assert "tidak kosong (2 tabel)" in rejected(capsys, "db", "restore", "toko", *E), "a restore must not overwrite data"

    ok(capsys, "db", "user", "add", "toko", "penulis", *E, "--privs", "rw")
    assert "nama tidak cocok" in rejected(capsys, "db", "drop", "toko", *E, confirm="salah")
    ok(capsys, "db", "drop", "toko", *E, confirm="toko")
    assert "toko" not in srv.dbs[eng] and "toko" not in srv.users[eng] and "penulis" not in srv.users[eng], "drop must clean up the extra users"
    assert not (srv.cred / f"projects/toko.{eng}.env").exists()

    res = json.loads(ok(capsys, "db", "root-passwd", *E, *pwflag, **stdin_kw))
    assert res["ok"] and srv.root[eng] == (pw if chosen else res["password"])
    assert f"{KEY[eng]}={srv.root[eng]}" in (srv.cred / "db.env").read_text(), "db.env must follow the new root password"
    assert all(srv.root[e] == ROOTPW[e] for e in ENGINES if e != eng), "other engines must not be touched"


@pytest.mark.parametrize("eng", ENGINES)
def test_every_engine_rejections_are_controlled(srv, capsys, eng):
    E = ["--engine", eng]
    assert "nama harus" in rejected(capsys, "db", "create", "Toko", *E)
    assert "dicadangkan" in rejected(capsys, "db", "create", "postgres", *E)
    for act in ("dump", "drop", "users", "passwd"):
        assert "database tidak ada" in rejected(capsys, "db", act, "hilang", *E, confirm="hilang")
    assert "belum ada; buat dulu" in rejected(capsys, "db", "restore", "hilang", *E)
    assert "kredensial proyek hilang" in rejected(capsys, "db", "creds", "hilang", *E)
    ok(capsys, "db", "create", "toko", *E)
    assert "sudah ada" in rejected(capsys, "db", "create", "toko", *E)
    assert "tidak ada dump" in rejected(capsys, "db", "restore", "toko", *E)
    assert "harus ada di ~/MacPanel/backup/db" in rejected(capsys, "db", "restore", "toko", *E, "--file", srv.tmp / "cred/db.env")
    for act in ("privs", "passwd", "remove"):
        extra = ["--privs", "ro"] if act == "privs" else []
        assert "tidak dikelola panel" in rejected(capsys, "db", "user", act, "toko", "asing", *E, *extra)
    assert "nama user" in rejected(capsys, "db", "user", "add", "toko", "root", *E, "--privs", "ro")
    ok(capsys, "db", "user", "add", "toko", "pembaca", *E, "--privs", "ro")
    assert "user sudah ada" in rejected(capsys, "db", "user", "add", "toko", "pembaca", *E, "--privs", "ro")
    assert "kata sandi: 12-100" in rejected(capsys, "db", "user", "passwd", "toko", "pembaca", *E, "--password-stdin", stdin="pendek\n")
    srv.root[eng] = "berubah-di-luar-panel"
    assert "tidak cocok dengan server" in rejected(capsys, "db", "root-passwd", *E)


@pytest.mark.parametrize("eng", ENGINES)
def test_engine_down_does_not_crash_list_or_sizes(srv, capsys, eng):
    """One engine is down: list marks it "tidak terjangkau", sizes skips it; the other engines are still read."""
    for e in ENGINES:
        srv.dbs[e].add(f"d_{e}")
    srv.down.add(eng)
    out = ok(capsys, "db", "list")
    assert all((f"d_{e}" in out) == (e != eng) for e in ENGINES)
    sizes = json.loads(ok(capsys, "db", "sizes"))
    assert sizes[eng] == {} and all(sizes[e] for e in ENGINES if e != eng)
    assert "server tidak jalan" in rejected(capsys, "db", "create", "baru", "--engine", eng)


def test_missing_root_credentials_is_a_message_not_a_crash(srv, capsys):
    (srv.cred / "db.env").unlink()
    for eng in ENGINES:
        assert "kredensial root database belum ada" in rejected(capsys, "db", "create", "toko", "--engine", eng)


def test_matrix_covers_every_engine():
    assert set(ENGINES) == set(dbcore.ENGINES), "new engine: add it to the fake and to this matrix"
    assert {e: g["port"] for e, g in dbcore.ENG.items()} == {e: p for e, p in PORT.items() if e != "pgsql"}
