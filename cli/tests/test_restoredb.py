"""One project database from the dump of a whole engine: splitting, cleaning, and loading into an engine that already has other databases."""

import gzip
import os
import subprocess
import time
from types import SimpleNamespace

import pytest
from labcli import db, dbcore, dbusers, dbver
from labcli import dbswitch as sw
from labcli import restoredb as D
from labcli.setup import SetupError

REAL_DB = pytest.mark.skipif(os.environ.get("MACPANEL_DB_INTEGRATION") != "1", reason="real database binaries; set MACPANEL_DB_INTEGRATION=1")
MY = b"""-- MariaDB dump
/*!40101 SET NAMES utf8mb4 */;
SET @@GLOBAL.GTID_PURGED='x';

--
-- Current Database: `blog`
--

CREATE DATABASE /*!32312 IF NOT EXISTS*/ `blog`;

USE `blog`;
CREATE TABLE `p` (
  `x` text
);
INSERT INTO `p` VALUES ('DEFINER=`a`@`b` tetap','\\n-- Current Database: `toko`');

--
-- Current Database: `mysql`
--

USE `mysql`;
CREATE TABLE `user` (x int);

--
-- Current Database: `toko`
--

USE `toko`;
CREATE TABLE `t` (x int);
CREATE TABLE `u` (x int);

--
-- Current Database: `blog`
--

USE `blog`;
/*!50013 DEFINER=`root`@`localhost` SQL SECURITY DEFINER */
/*!50001 VIEW `v` AS select 1 */;
"""
PG = rb"""CREATE ROLE toko;
\connect template1
SELECT 1;
\connect postgres
SELECT 2;
--
-- Database "toko" dump
--
CREATE DATABASE toko WITH TEMPLATE = template0;
ALTER DATABASE toko OWNER TO toko;
\connect toko
CREATE TABLE public.t (x text);
ALTER TABLE public.t OWNER TO toko;
COPY public.t (x) FROM stdin;
GRANT ini isi baris, bukan perintah
-- Database "lain" dump
\\connect lain
\.
GRANT ALL ON TABLE public.t TO orang;
--
-- Database "lain" dump
--
CREATE DATABASE lain;
\connect lain
CREATE TABLE public.z (x int);
"""


def put(tmp, raw):
    f = tmp / "d.sql.gz"
    f.write_bytes(gzip.compress(raw))
    return f


def test_mysql_dump_is_listed_and_split_without_system_tables(tmp_path):
    f = put(tmp_path, MY)
    assert {n: d["tables"] for n, d in D.databases(f, "mariadb").items()} == {"blog": 1, "toko": 2}
    s = b"".join(D.lines_of(f, "mariadb", "blog"))
    assert b"SET NAMES" in s and b"VIEW `v`" in s, "the view part is in the second block of the same database"
    assert b"`t`" not in s and b"USE " not in s and b"CREATE DATABASE" not in s and b"GTID" not in s
    assert b"DEFINER=`a`@`b` tetap" in s, "row contents must not be changed"
    assert b"DEFINER=`root`" not in s


def test_postgres_dump_is_split_and_table_contents_stay_intact(tmp_path):
    f = put(tmp_path, PG)
    assert {n: d["tables"] for n, d in D.databases(f, "pgsql").items()} == {"toko": 1, "lain": 1}
    s = b"".join(D.lines_of(f, "pgsql", "toko"))
    assert b"GRANT ini isi baris" in s and b'-- Database "lain" dump' in s and b"\\\\connect lain" in s
    assert b"OWNER TO" not in s and b"GRANT ALL" not in s and b"public.z" not in s and b"CREATE DATABASE" not in s and b"CREATE ROLE" not in s


@pytest.mark.parametrize(
    ("eng", "bad"),
    [("mariadb", b"\\! touch x\n"), ("mariadb", b"system touch x\n"), ("pgsql", b"\\! touch x\n"), ("pgsql", b"\\copy t from 'x'\n")],
)
def test_client_commands_in_a_dump_are_refused(tmp_path, eng, bad):
    raw, at = (MY, b"CREATE TABLE `t`") if eng == "mariadb" else (PG, b"CREATE TABLE public.t")
    with pytest.raises(SetupError, match="ditolak"):
        D.precheck(put(tmp_path, raw.replace(at, bad + at)), eng, "toko")


@pytest.mark.parametrize("pw", ["", "pendek", "a'b--------", "a\\b-------", 'a"b-------', "spasi di sini"])
def test_saved_passwords_that_cannot_be_quoted_safely_are_replaced(pw):
    assert D.usable({"user": "toko", "password": pw}) is None


def test_reserved_users_are_not_reused():
    assert D.usable({"user": "toko", "password": "rahasia-uji-1"})
    assert D.usable({"user": "root", "password": "rahasia-uji-1"}) is None


def test_plain_restore_keeps_rows_that_look_like_grants(tmp_path):
    """`macpanel db restore` used to blank data rows that start with GRANT."""
    one = PG.split(b"\\connect toko\n")[1].split(b"\\connect lain\nCREATE")[0]
    assert b"GRANT ini isi baris, bukan perintah\n" in b"".join(db.clean_lines(put(tmp_path, one), "pgsql"))


@pytest.fixture
def engine(request, tmp_path, monkeypatch):
    """Two real engines on temporary ports; the module points to the target engine. The databases of this machine are not touched."""
    eng = request.param
    ver = dbver.active(eng)
    a, b = sw.new_temp(eng, ver), sw.new_temp(eng, ver)
    try:
        for i in (a, b):
            sw.init_start(i)
        cred = tmp_path / "cred"
        (cred / "projects").mkdir(parents=True)
        (cred / "db.env").write_text(f"{sw.ROOT_KEY[eng]}={b.rootpw}\n")
        for m in (dbcore, db, D, dbusers):
            monkeypatch.setattr(m, "PROJ", cred / "projects")
        monkeypatch.setattr(dbcore, "CRED", cred)
        monkeypatch.setattr(dbusers, "USERS_F", cred / "dbusers.json")
        monkeypatch.setattr(db, "BK", tmp_path / "backup")
        if eng == "pgsql":
            monkeypatch.setenv("PGPORT", str(b.port))
        else:
            monkeypatch.setitem(dbcore.ENG, eng, dict(dbcore.ENG[eng], port=b.port))
        yield eng, a, b
    finally:
        sw.destroy_temp(a)
        sw.destroy_temp(b)


def full_dump(eng, a):
    if eng == "pgsql":
        sw.pg_cli(a, "CREATE ROLE toko LOGIN PASSWORD 'x'; CREATE DATABASE toko OWNER toko; CREATE DATABASE lain;")
        sw.pg_cli(a, "CREATE TABLE t(id serial primary key, x text); INSERT INTO t(x) VALUES ('GRANT satu'),('dua'); ALTER TABLE t OWNER TO toko;", db="toko")
        return sw.sh([a.bin + "pg_dumpall", "--no-role-passwords", "-h", "127.0.0.1", "-p", str(a.port), "-U", "dev"], sw.pg_env(a)).stdout.encode()
    sw.my_cli(
        a,
        "CREATE DATABASE toko; CREATE DATABASE lain; CREATE TABLE toko.t(id int primary key, x text); "
        "INSERT INTO toko.t VALUES (1,'DEFINER=`a`@`b`'),(2,'dua'); CREATE VIEW toko.v AS SELECT * FROM toko.t; "
        "CREATE EVENT toko.e ON SCHEDULE EVERY 1 SECOND STARTS '2099-01-01 00:00:00' DO DELETE FROM toko.t;",
    )
    exe, extra = ("mariadb-dump", []) if eng == "mariadb" else ("mysqldump", ["--no-tablespaces"])
    out = sw.sh([a.bin + exe, "-h127.0.0.1", f"-P{a.port}", "-uroot", "--all-databases", "--single-transaction", "--routines", "--events", *extra], sw.my_env(a)).stdout
    assert "2099-01-01" in out
    return out.replace("2099-01-01", "2020-01-01").encode()  # a schedule whose time has passed: it would run at once if it were not turned off


@REAL_DB
@pytest.mark.parametrize("engine", list(dbver.DEFAULTS), indirect=True)
def test_one_project_is_restored_next_to_other_databases(tmp_path, engine):
    eng, a, b = engine
    f = put(tmp_path, full_dump(eng, a))
    if eng == "pgsql":
        sw.pg_cli(b, "CREATE DATABASE sudah_ada;")
        sw.pg_cli(b, "CREATE TABLE k(x int); INSERT INTO k VALUES (7);", db="sudah_ada")
    else:
        sw.my_cli(b, "SET GLOBAL event_scheduler=ON; CREATE DATABASE sudah_ada; CREATE TABLE sudah_ada.k(x int); INSERT INTO sudah_ada.k VALUES (7);")
    assert set(D.databases(f, eng)) == {"toko", "lain"}
    r = D.restore_one(f, eng, "toko", {"user": "toko_app", "password": "rahasia-uji-1"})
    time.sleep(0 if eng == "pgsql" else 2)
    assert r["user"] == "toko_app" and r["password"] == "rahasia-uji-1" and not r["changed"] and r["tables"] == 1
    assert sw.user_dbs(b) == ["sudah_ada", "toko"], "other databases in the dump must be left out, and existing ones must stay"
    assert list(sw.table_rows(b, "toko").values()) == [2] and list(sw.table_rows(b, "sudah_ada").values()) == [1]
    if eng != "pgsql":
        assert sw.my_cli(b, "SELECT status FROM information_schema.events WHERE event_name='e'").stdout.strip() == "DISABLED" and r["events"] == ["e"]
        assert "DEFINER=`a`@`b`" in sw.my_cli(b, "SELECT x FROM toko.t WHERE id=1").stdout
    with pytest.raises(SetupError, match="sudah ada"):
        D.restore_one(f, eng, "toko", None)
    assert list(sw.table_rows(b, "toko").values()) == [2]
    r = D.restore_one(f, eng, "lain", {"user": "toko_app", "password": "sandi-lain-22"})
    assert r["changed"] and r["user"] != "toko_app", "a user that belongs to another project must not be used or changed"
    exe = b.bin + {"pgsql": "psql", "mariadb": "mariadb", "mysql": "mysql"}[eng]
    tail = [f"-p{b.port}", "-Utoko_app", "-dtoko", "-Atc", "SELECT count(*) FROM t"] if eng == "pgsql" else [f"-P{b.port}", "-utoko_app", "-N", "-e", "SELECT COUNT(*) FROM toko.t"]
    out = subprocess.run([exe, "-h127.0.0.1", *tail], env={**os.environ, "MYSQL_PWD": "rahasia-uji-1", "PGPASSWORD": "rahasia-uji-1"}, capture_output=True, text=True)
    assert out.stdout.strip() == "2", out.stderr


@REAL_DB
@pytest.mark.parametrize("engine", list(dbver.DEFAULTS), indirect=True)
def test_a_failed_load_removes_only_what_it_created(tmp_path, engine):
    eng, _, b = engine
    raw, at = (PG, b"CREATE TABLE public.t") if eng == "pgsql" else (MY, b"CREATE TABLE `t`")
    (sw.pg_cli if eng == "pgsql" else sw.my_cli)(b, "CREATE DATABASE sudah_ada;")
    with pytest.raises(SetupError):
        D.restore_one(put(tmp_path, raw.replace(at, b"BUKAN SQL;\n" + at)), eng, "toko", None)
    assert sw.user_dbs(b) == ["sudah_ada"] and sw.project_users(b) == [] and list(dbcore.PROJ.iterdir()) == []


@REAL_DB
@pytest.mark.parametrize("engine", list(dbver.DEFAULTS), indirect=True)
def test_the_contents_go_back_to_the_backup_and_the_users_stay(tmp_path, engine, monkeypatch):
    """The same database name on this Mac: its contents change, its own user, that password and the extra users keep working, also with a connection open."""
    eng, a, b = engine
    monkeypatch.setattr(db, "BK", tmp_path / "bk")
    monkeypatch.setattr(dbusers, "USERS_F", tmp_path / "dbusers.json")
    f = put(tmp_path, full_dump(eng, a))
    assert db.make_db(eng, "toko", "toko", "sandi-sekarang-1") == ""
    dbcore.write_env_file(dbcore.PROJ / f"toko.{eng}.env", db.env_values(eng, "toko", "toko", "sandi-sekarang-1"))
    rc, err = db.load_lines(eng, "toko", dict(DB_USERNAME="toko", DB_PASSWORD="sandi-sekarang-1"), [b"CREATE TABLE baru(x int);\n", b"INSERT INTO baru VALUES (1),(2),(3);\n"])
    assert rc == 0, err
    if eng != "pgsql":
        sw.my_cli(b, "ALTER DATABASE toko CHARACTER SET latin1 COLLATE latin1_swedish_ci;")
    monkeypatch.setattr(dbusers, "read_pw", lambda a: ("sandi-tamu-222", "sandi-tamu-222"))
    dbusers.cmd_user_add(SimpleNamespace(name="toko", engine=eng, user="tamu", privs="ro"))

    def as_user(user, pw, q):
        exe = b.bin + {"pgsql": "psql", "mariadb": "mariadb", "mysql": "mysql"}[eng]
        tail = [f"-p{b.port}", f"-U{user}", "-dtoko", "-Atc", q] if eng == "pgsql" else [f"-P{b.port}", f"-u{user}", "-N", "-e", q, "toko"]
        return subprocess.run([exe, "-h127.0.0.1", *tail], env={**os.environ, "MYSQL_PWD": pw, "PGPASSWORD": pw}, capture_output=True, text=True)

    # an application that sits in an open transaction would make the server wait for hours before it drops anything
    exe = b.bin + {"pgsql": "psql", "mariadb": "mariadb", "mysql": "mysql"}[eng]
    tail = [f"-p{b.port}", "-Utoko", "-dtoko"] if eng == "pgsql" else [f"-P{b.port}", "-utoko", "toko"]
    busy = subprocess.Popen(
        [exe, "-h127.0.0.1", *tail], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env={**os.environ, "MYSQL_PWD": "sandi-sekarang-1", "PGPASSWORD": "sandi-sekarang-1"}
    )
    busy.stdin.write(b"BEGIN; SELECT * FROM baru;\n")
    busy.stdin.flush()
    time.sleep(0.7)
    t0, seen = time.time(), []
    r = D.replace_one(eng, "toko", lambda: D.lines_of(f, eng, "toko", hold_events=False), D.precheck(f, eng, "toko"), seen.append)
    busy.stdin.close()
    busy.wait(10)
    assert time.time() - t0 < 30 and seen == [r["dump"]] and r["tables"] == 1 and list(sw.table_rows(b, "toko").values()) == [2]
    assert as_user("toko", "sandi-sekarang-1", "SELECT count(*) FROM t").stdout.strip() == "2"
    assert as_user("tamu", "sandi-tamu-222", "SELECT count(*) FROM t").stdout.strip() == "2", "an extra user keeps its rights on the new tables"
    assert as_user("tamu", "sandi-tamu-222", "DELETE FROM t").returncode, "and gets no more than it had"
    if eng != "pgsql":
        assert sw.my_cli(b, "SELECT status FROM information_schema.events WHERE event_schema='toko'").stdout.strip() == "ENABLED", "this database is in use here: its schedules go on"
        assert "latin1_swedish_ci" in sw.my_cli(b, "SELECT default_collation_name FROM information_schema.schemata WHERE schema_name='toko'").stdout

    # contents that cannot be loaded: the ones of just before are back, with everything in them
    raw, at = (PG, b"CREATE TABLE public.t") if eng == "pgsql" else (MY, b"CREATE TABLE `t`")
    bad = put(tmp_path, raw.replace(at, b"BUKAN SQL;\n" + at))
    with pytest.raises(SetupError, match="isi database gagal dimuat"):
        D.replace_one(eng, "toko", lambda: D.lines_of(bad, eng, "toko"), 1)
    assert list(sw.table_rows(b, "toko").values()) == [2] and as_user("tamu", "sandi-tamu-222", "SELECT count(*) FROM t").stdout.strip() == "2"

    # and back to what it was, from the dump that was made first
    assert D.put_back(eng, "toko", r["dump"]) == ""
    assert as_user("toko", "sandi-sekarang-1", "SELECT count(*) FROM baru").stdout.strip() == "3" and as_user("tamu", "sandi-tamu-222", "SELECT count(*) FROM baru").stdout.strip() == "3"


# Valid content that looks like client commands: regex patterns, Windows paths, backticks, tabs, `source`/`system`/`GRANT` at the start of a line, binary bytes.
RICH = {
    "pgsql": r"""CREATE ROLE toko LOGIN PASSWORD 'x'; CREATE DATABASE toko OWNER toko;
\connect toko
SET ROLE toko;
CREATE TABLE barang(id serial primary key, kode text CONSTRAINT angka CHECK (kode ~ '^\d{4}$'), ket text, gbr bytea);
INSERT INTO barang(kode, ket, gbr) VALUES ('0001', E'pakai `ls`\n\tlalu \\! touch x\n\\.\nC:\\temp', '\x00ff5c0a0d27'), ('0002', NULL, NULL);
CREATE FUNCTION rapi(x text) RETURNS text LANGUAGE sql AS $_$ SELECT regexp_replace($1, '\s+', ' ', 'g') $_$;
CREATE FUNCTION beri() RETURNS void LANGUAGE plpgsql AS $f$
BEGIN
  PERFORM 1;
GRANT SELECT ON barang TO PUBLIC;
ALTER TABLE barang OWNER TO CURRENT_USER;
/*
COPY barang FROM stdin;
\! touch x
*/
END $f$;
COMMENT ON TABLE barang IS 'C:\data\t';
RESET ROLE;
""",
    "my": r"""CREATE DATABASE toko; USE toko;
CREATE TABLE barang(id INT PRIMARY KEY, kode VARCHAR(20), ket TEXT, gbr BLOB);
CREATE TABLE catatan(source_id INT, system_name TEXT);
INSERT INTO barang VALUES (1, '0001', 'pakai `ls`\n\tlalu \\! touch x\n\\.\nC:\\temp', 0x00ff5c0a0d27), (2, NULL, NULL, NULL);
DELIMITER ;;
CREATE TRIGGER sebelum BEFORE INSERT ON barang FOR EACH ROW
BEGIN
  INSERT INTO catatan(
    source_id,
    system_name) VALUES (NEW.id, 'DEFINER=`a`@`b`');
END ;;
CREATE FUNCTION desimal(x TEXT) RETURNS INT DETERMINISTIC
RETURN x REGEXP '^[0-9]+\.[0-9]+$' ;;
DELIMITER ;
""",
}
LOOK = {
    "pgsql": "SELECT md5(string_agg(b::text, '|' ORDER BY id)) FROM barang b; SELECT rapi(E'a \\t b'); SELECT md5(prosrc) FROM pg_proc WHERE proname IN ('beri', 'rapi') ORDER BY 1; "
    "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname='angka'; SELECT obj_description('barang'::regclass);",
    "my": "SELECT id, MD5(kode), MD5(ket), HEX(gbr) FROM barang; SELECT MD5(action_statement) FROM information_schema.triggers WHERE trigger_schema='toko'; "
    "SELECT MD5(routine_definition) FROM information_schema.routines WHERE routine_schema='toko';",
}


def run_sql(eng, i, sql, db="postgres"):
    cmd = (
        [i.bin + "psql", "-X", "-h127.0.0.1", f"-p{i.port}", "-Udev", "-d", db, "-At", "-v", "ON_ERROR_STOP=1"]
        if eng == "pgsql"
        else [i.bin + eng, "--no-defaults", f"--socket={i.sock}", "-uroot", "-N", *([] if db == "postgres" else [db])]
    )
    r = subprocess.run(cmd, input=sql, env={**os.environ, "PGPASSWORD": i.rootpw, "MYSQL_PWD": i.rootpw}, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout


def seed_rich(eng, a, monkeypatch):
    kind = "pgsql" if eng == "pgsql" else "my"
    run_sql(eng, a, RICH[kind])
    if eng == "pgsql":  # extra users exactly like the ones `macpanel db user add` makes
        run_sql(eng, a, "CREATE ROLE pembaca LOGIN; CREATE ROLE penulis LOGIN;")
        monkeypatch.setattr(dbusers, "pg_run", lambda sql, args=(), db="postgres", binary="psql": sw.pg_cli(a, sql, db=db))
        for u, p in (("pembaca", "ro"), ("penulis", "rw")):
            assert dbusers.pg_apply("toko", u, p).returncode == 0
    return run_sql(eng, a, LOOK[kind], "toko")


@REAL_DB
@pytest.mark.parametrize("engine", list(dbver.DEFAULTS), indirect=True)
def test_ordinary_content_survives_a_restore_of_the_whole_backup(tmp_path, engine, monkeypatch):
    """A nightly backup, then `macpanel restore` on a new Mac: its extra users do not exist yet, and its content has things that look like client commands."""
    eng, a, b = engine
    before = seed_rich(eng, a, monkeypatch)
    if eng == "pgsql":
        cmd, env = [a.bin + "pg_dumpall", "--no-role-passwords", "-h127.0.0.1", f"-p{a.port}", "-Udev"], sw.pg_env(a)
    else:
        exe, extra = ("mariadb-dump", []) if eng == "mariadb" else ("mysqldump", ["--no-tablespaces"])
        cmd, env = [a.bin + exe, "-h127.0.0.1", f"-P{a.port}", "-uroot", "--all-databases", "--single-transaction", "--routines", "--events", *extra], sw.my_env(a)
    f = put(tmp_path, subprocess.run(cmd, env=env, capture_output=True, check=True).stdout)
    D.restore_one(f, eng, "toko", {"user": "toko", "password": "rahasia-uji-1"})
    assert run_sql(eng, b, LOOK["pgsql" if eng == "pgsql" else "my"], "toko") == before
    if eng != "pgsql":
        assert run_sql(eng, b, "SELECT @@log_bin_trust_function_creators") == "0\n", "the server settings must be back as they were"


@REAL_DB
@pytest.mark.parametrize("engine", list(dbver.DEFAULTS), indirect=True)
def test_ordinary_content_survives_dump_drop_and_restore(engine, monkeypatch):
    """The flow on the Databases page: dump, delete, create again, restore. Deleting a database also deletes its extra users."""
    eng, _, b = engine
    ns = lambda: SimpleNamespace(name="toko", engine=eng, file="", env="")
    monkeypatch.setattr("builtins.input", lambda *_: "toko")
    before = seed_rich(eng, b, monkeypatch)
    monkeypatch.setattr(dbusers, "pg_run", dbcore.pg_run)
    if eng == "pgsql":
        dbusers.USERS_F.write_text('{"pgsql/pembaca": {"db": "toko", "privs": "ro"}, "pgsql/penulis": {"db": "toko", "privs": "rw"}}')
    db.cmd_drop(ns())
    assert sw.user_dbs(b) == [] and sw.project_users(b) == []
    db.cmd_create(ns())
    db.cmd_restore(ns())
    assert run_sql(eng, b, LOOK["pgsql" if eng == "pgsql" else "my"], "toko") == before
