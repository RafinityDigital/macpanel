"""Integration test of the database migration with the REAL Homebrew BINARIES, only on temporary instances (live data is not touched).

Skipped automatically when the binaries of the target version are not installed. Run: MACPANEL_DB_INTEGRATION=1 pytest cli/tests/test_dbswitch_integration.py
"""

import os
from pathlib import Path

import pytest
from labcli import dbswitch as sw
from labcli import dbver

ENABLED = os.environ.get("MACPANEL_DB_INTEGRATION") == "1"
PAIRS = [("pgsql", "17", "18", "initdb"), ("mysql", "8.4", "9.7", "mysqld"), ("mariadb", "11.8", "12.3", "mariadbd")]


def have(eng, ver, probe):
    return Path(dbver.bindir(eng, ver) + probe).exists()


def seed(i):
    if i.eng == "pgsql":
        sw.pg_cli(i, "CREATE ROLE app1 LOGIN PASSWORD 'rahasia-uji-1'; CREATE DATABASE app1 OWNER app1 ENCODING 'UTF8';")
        sw.pg_cli(
            i,
            "CREATE TABLE users(id serial primary key, nama text, bio text); CREATE TABLE logs(id serial primary key, msg text); INSERT INTO users(nama,bio) SELECT 'u'||g, repeat('é',50) FROM generate_series(1,250) g; INSERT INTO logs(msg) SELECT 'm'||g FROM generate_series(1,1000) g; CREATE VIEW v AS SELECT count(*) FROM users; GRANT SELECT ON users TO app1; GRANT INSERT, SELECT ON logs TO app1; GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO app1;",
            db="app1",
        )
        sw.pg_cli(i, "CREATE DATABASE kosong;")
    else:
        sw.my_cli(i, "CREATE DATABASE app1 CHARACTER SET utf8mb4; CREATE USER 'app1'@'127.0.0.1' IDENTIFIED BY 'rahasia-uji-1'; GRANT ALL ON app1.* TO 'app1'@'127.0.0.1'; CREATE DATABASE kosong;")
        sw.my_cli(
            i,
            "CREATE TABLE app1.users(id INT AUTO_INCREMENT PRIMARY KEY, nama VARCHAR(40), bio TEXT) ENGINE=InnoDB; CREATE TABLE app1.logs(id INT AUTO_INCREMENT PRIMARY KEY, msg VARCHAR(20)); INSERT INTO app1.users(nama,bio) WITH RECURSIVE s(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM s WHERE n<250) SELECT CONCAT('u',n), REPEAT('é',50) FROM s; INSERT INTO app1.logs(msg) WITH RECURSIVE s(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM s WHERE n<1000) SELECT CONCAT('m',n) FROM s; CREATE VIEW app1.v AS SELECT COUNT(*) c FROM app1.users; CREATE PROCEDURE app1.p() SELECT 1;",
            extra=("--max-allowed-packet=64M",),
        )


@pytest.fixture(params=PAIRS, ids=[p[0] for p in PAIRS])
def pair(request):
    eng, old, new, probe = request.param
    if not ENABLED:
        pytest.skip("integration tests are off (set MACPANEL_DB_INTEGRATION=1)")
    if not (have(eng, old, probe) and have(eng, new, probe)):
        pytest.skip(f"biner {eng} {old} atau {new} belum terpasang")
    src = sw.new_temp(eng, old)
    try:
        sw.init_start(src)
        seed(src)
        yield src, new
    finally:
        sw.destroy_temp(src)


def test_rehearsal_copies_everything_and_matches(pair, tmp_path):
    src, new = pair
    r = sw.rehearse(src, tmp_path / "w", new)
    assert r["ok"], r["problems"]
    assert r["databases"] == 2 and r["tables"] == 2 and r["rows"] == 1250 and r["users"] == 1
    for f in (tmp_path / "w").iterdir():
        assert oct(f.stat().st_mode & 0o777) == "0o600"
    assert oct((tmp_path / "w").stat().st_mode & 0o777) == "0o700"


def test_destination_really_has_data_users_views_and_utf8(pair, tmp_path):
    src, new = pair
    dst = sw.new_temp(src.eng, new)
    try:
        sw.init_start(dst)
        before = sw.migrate(src, dst, tmp_path / "w")
        assert sw.diff(before, sw.fingerprint(dst)) == []
        if src.eng == "pgsql":
            assert sw.pg_cli(dst, "SELECT count FROM v", db="app1").stdout.strip() == "250"
            assert sw.pg_cli(dst, "SELECT length(bio) FROM users LIMIT 1", db="app1").stdout.strip() == "50"
            assert sw.pg_cli(dst, "SELECT has_table_privilege('app1','users','SELECT')", db="app1").stdout.strip() == "t"
            assert sw.pg_cli(dst, "SELECT count(*) FROM pg_roles WHERE rolname='dev'").stdout.strip() == "1"
            assert sw.pg_cli(dst, "SELECT version()").stdout.startswith("PostgreSQL " + new)
        else:
            assert sw.my_cli(dst, "SELECT c FROM app1.v").stdout.strip() == "250"
            assert sw.my_cli(dst, "SELECT CHAR_LENGTH(bio) FROM app1.users LIMIT 1").stdout.strip() == "50"
            assert "app1" in sw.my_cli(dst, "SHOW GRANTS FOR 'app1'@'127.0.0.1'").stdout
            assert sw.my_cli(dst, "SELECT COUNT(*) FROM information_schema.routines WHERE routine_schema='app1'").stdout.strip() == "1"
            assert sw.my_cli(dst, "SELECT VERSION()").stdout.startswith(new)
    finally:
        sw.destroy_temp(dst)


def test_migrated_project_user_can_log_in_with_the_old_password(pair, tmp_path):
    src, new = pair
    dst = sw.new_temp(src.eng, new)
    try:
        sw.init_start(dst)
        sw.migrate(src, dst, tmp_path / "w")
        if src.eng == "pgsql":
            r = sw.sh([dst.bin + "psql", "-h127.0.0.1", f"-p{dst.port}", "-Uapp1", "-d", "app1", "-At", "-c", "SELECT count(*) FROM users"], {"PGPASSWORD": "rahasia-uji-1"})
        else:
            r = sw.sh(
                [dst.bin + ("mariadb" if src.eng == "mariadb" else "mysql"), "-h127.0.0.1", f"-P{dst.port}", "-uapp1", "-N", "-e", "SELECT COUNT(*) FROM app1.users"], {"MYSQL_PWD": "rahasia-uji-1"}
            )
        assert r.stdout.strip() == "250"
    finally:
        sw.destroy_temp(dst)


def test_nonempty_destination_is_refused_and_source_untouched(pair, tmp_path):
    src, new = pair
    dst = sw.new_temp(src.eng, new)
    try:
        sw.init_start(dst)
        sw.migrate(src, dst, tmp_path / "w1")
        with pytest.raises(sw.SwitchError, match="tidak kosong"):
            sw.migrate(src, dst, tmp_path / "w2")
        assert sw.fingerprint(src)["databases"]["app1"]["public.users" if src.eng == "pgsql" else "users"] == 250
    finally:
        sw.destroy_temp(dst)


def test_mismatch_is_detected(pair, tmp_path):
    src, new = pair
    dst = sw.new_temp(src.eng, new)
    try:
        sw.init_start(dst)
        before = sw.migrate(src, dst, tmp_path / "w")
        if src.eng == "pgsql":
            sw.pg_cli(dst, "DELETE FROM users WHERE id<=3", db="app1")
        else:
            sw.my_cli(dst, "DELETE FROM app1.users WHERE id<=3")
        problems = sw.diff(before, sw.fingerprint(dst))
        assert any("users" in p and "250" in p and "247" in p for p in problems), problems
    finally:
        sw.destroy_temp(dst)
