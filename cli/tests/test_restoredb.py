"""Satu database proyek dari dump seluruh mesin: pemisahan, pembersihan, dan pemuatan ke mesin yang sudah berisi database lain."""

import gzip
import os
import subprocess
import time

import pytest
from labcli import db, dbcore, dbver
from labcli import dbswitch as sw
from labcli import restoredb as D
from labcli.setup import SetupError

REAL_DB = pytest.mark.skipif(os.environ.get("MACPANEL_DB_INTEGRATION") != "1", reason="biner database asli; set MACPANEL_DB_INTEGRATION=1")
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
    assert b"SET NAMES" in s and b"VIEW `v`" in s, "bagian view ada di blok kedua database yang sama"
    assert b"`t`" not in s and b"USE " not in s and b"CREATE DATABASE" not in s and b"GTID" not in s
    assert b"DEFINER=`a`@`b` tetap" in s, "isi baris tidak boleh diubah"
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
    """Dulu `lab db restore` mengosongkan baris data yang diawali GRANT."""
    one = PG.split(b"\\connect toko\n")[1].split(b"\\connect lain\nCREATE")[0]
    assert b"GRANT ini isi baris, bukan perintah\n" in b"".join(db.clean_lines(put(tmp_path, one), "pgsql"))


@pytest.fixture
def engine(request, tmp_path, monkeypatch):
    """Dua mesin asli di port sementara; modul diarahkan ke mesin tujuan. Database mesin ini tidak disentuh."""
    eng = request.param
    ver = dbver.active(eng)
    a, b = sw.new_temp(eng, ver), sw.new_temp(eng, ver)
    try:
        for i in (a, b):
            sw.init_start(i)
        cred = tmp_path / "cred"
        (cred / "projects").mkdir(parents=True)
        (cred / "db.env").write_text(f"{sw.ROOT_KEY[eng]}={b.rootpw}\n")
        for m in (dbcore, db, D):
            monkeypatch.setattr(m, "PROJ", cred / "projects")
        monkeypatch.setattr(dbcore, "CRED", cred)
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
    return out.replace("2099-01-01", "2020-01-01").encode()  # jadwal yang sudah lewat waktunya: akan langsung berjalan bila tidak dimatikan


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
    assert sw.user_dbs(b) == ["sudah_ada", "toko"], "database lain di dump tidak ikut, yang sudah ada tetap"
    assert list(sw.table_rows(b, "toko").values()) == [2] and list(sw.table_rows(b, "sudah_ada").values()) == [1]
    if eng != "pgsql":
        assert sw.my_cli(b, "SELECT status FROM information_schema.events WHERE event_name='e'").stdout.strip() == "DISABLED" and r["events"] == ["e"]
        assert "DEFINER=`a`@`b`" in sw.my_cli(b, "SELECT x FROM toko.t WHERE id=1").stdout
    with pytest.raises(SetupError, match="sudah ada"):
        D.restore_one(f, eng, "toko", None)
    assert list(sw.table_rows(b, "toko").values()) == [2]
    r = D.restore_one(f, eng, "lain", {"user": "toko_app", "password": "sandi-lain-22"})
    assert r["changed"] and r["user"] != "toko_app", "pengguna milik proyek lain tidak dipakai atau diubah"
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
