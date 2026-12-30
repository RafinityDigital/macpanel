"""macpanel db slow with the REAL Homebrew binaries, only on temporary servers with their own folder and port (live data is not touched).

Run: MACPANEL_DB_INTEGRATION=1 pytest cli/tests/test_dbslow_integration.py. Skipped when the binaries of an engine are not installed.
"""

import contextlib
import json
import os
import pwd
import subprocess
import time
import types
from pathlib import Path

import pytest
from labcli import dbcfg, dbcore, dbslow, dbslowset, dbver
from labcli import dbswitch as sw

ENABLED = os.environ.get("MACPANEL_DB_INTEGRATION") == "1"
SECRET = "budi"  # in every value the "app" sends
VER = {"mariadb": "11.8", "mysql": "8.4", "pgsql": "17"}
PROBE = {"mariadb": "mariadbd", "mysql": "mysqld", "pgsql": "initdb"}


@pytest.fixture(autouse=True)
def _short_limit(monkeypatch):
    monkeypatch.setattr(dbslow, "SLOW_S", 0.1)
    monkeypatch.setattr(dbcfg, "LIMIT", "0.1")
    for name in ("MY_ROWS", "PG_ROWS"):  # built from SLOW_S when the module is loaded
        monkeypatch.setattr(dbslow, name, getattr(dbslow, name).replace("0.5 * 1e12", "0.1 * 1e12").replace(">= 500.0", ">= 100.0"))


@contextlib.contextmanager
def server(eng, monkeypatch, tmp_path):
    if not ENABLED:
        pytest.skip("integration tests are off (set MACPANEL_DB_INTEGRATION=1)")
    if not Path(dbver.bindir(eng, VER[eng]) + PROBE[eng]).exists():
        pytest.skip(f"biner {eng} {VER[eng]} belum terpasang")
    i = sw.new_temp(eng, VER[eng])
    try:
        monkeypatch.setattr(dbcore, "load_root", lambda: {sw.ROOT_KEY[eng]: i.rootpw})
        monkeypatch.setenv("PGPORT", str(i.port))  # pg_run names no port; without this it would ask the real server
        for e in dbcore.ENG.values():
            monkeypatch.setitem(e, "port", i.port)
        if eng == "pgsql":
            monkeypatch.setattr(dbcore, "PG", i.bin)
            monkeypatch.setattr(dbslow, "PG", i.bin)
        else:
            monkeypatch.setitem(dbcore.ENG[eng], "bin", i.bin)
        d = tmp_path / "etc"
        (d / "my.cnf.d").mkdir(parents=True)
        (d / "my.cnf").write_text("[mysqld]\n")
        monkeypatch.setattr(dbcfg, "MARIADB_DIR", d)
        monkeypatch.setattr(dbcfg, "MARIADB_FILE", d / "my.cnf.d/20-macpanel.cnf")
        monkeypatch.setattr(dbcfg, "MARIADB_SLOW", f"{i.run}/macpanel-slow.log")
        monkeypatch.setattr(dbslow.dbsites, "using", lambda e: ["toko"])
        sw.init_start(i)
        yield i
    finally:
        sw.destroy_temp(i)


def run(capsys, eng, do=None, yes=True):
    capsys.readouterr()
    dbslowset.cmd_slow(types.SimpleNamespace(engine=eng, do=do, json=not do, yes=yes))
    out = capsys.readouterr().out
    assert SECRET not in out.lower(), out
    return json.loads(out) if not do else out


def app(i, sql):
    """The app: its own user, its own connection."""
    if i.eng == "pgsql":
        r = subprocess.run([i.bin + "psql", "-X", "-h127.0.0.1", f"-p{i.port}", "-Utoko", "-d", "toko", "-At"], input=sql, env=dict(os.environ, PGPASSWORD="uji-toko"), capture_output=True, text=True)
    else:
        cli = i.bin + ("mariadb" if i.eng == "mariadb" else "mysql")
        r = subprocess.run([cli, "-h127.0.0.1", f"-P{i.port}", "-utoko", "toko", "-N", "-c", "-e", sql], env=dict(os.environ, MYSQL_PWD="uji-toko"), capture_output=True, text=True)
    assert not r.returncode, r.stderr


def seed_my(i):
    sw.my_cli(
        i,
        "CREATE DATABASE toko; CREATE USER 'toko'@'127.0.0.1' IDENTIFIED BY 'uji-toko'; GRANT ALL ON toko.* TO 'toko'@'127.0.0.1'; CREATE TABLE toko.pelanggan(id INT AUTO_INCREMENT PRIMARY KEY, nama VARCHAR(80))",
    )
    sw.my_cli(i, "INSERT INTO toko.pelanggan(nama) VALUES " + ",".join(f"('orang{n}')" for n in range(5000)))


SLOW_MY = "SELECT nama FROM pelanggan WHERE nama = '{v}' /* user budi */ AND id > {n} OR (id = 1 AND SLEEP(0.15)) -- budi"
SEEN_MY = {
    "mariadb": "SELECT nama FROM pelanggan WHERE nama = ? AND id > ? OR (id = ? AND SLEEP(?))",
    "mysql": "SELECT `nama` FROM `pelanggan` WHERE `nama` = ? AND `id` > ? OR ( `id` = ? AND `SLEEP` (?) )",
}


def test_mariadb(monkeypatch, tmp_path, capsys):
    with server("mariadb", monkeypatch, tmp_path) as i:
        seed_my(i)
        live = lambda: sw.my_cli(i, "SELECT @@global.slow_query_log, @@global.long_query_time").stdout.split()
        before = live()
        d = run(capsys, "mariadb")
        assert (d["state"], d["can_on"], d["restart"], d["items"]) == ("off", True, False, []) and live() == before, "looking must not change a setting"
        run(capsys, "mariadb", "on", yes=False)  # no restart, so nothing to agree with
        assert live() == ["1", "0.100000"] and i.extra["proc"].poll() is None, "the same process: no restart"
        assert "slow_query_log = 1" in dbcfg.MARIADB_FILE.read_text() and os.stat(dbcfg.MARIADB_SLOW).st_mode & 0o777 == 0o600
        assert (d := run(capsys, "mariadb"))["state"] == "on" and d["items"] == [] and d["can_off"]
        app(i, SLOW_MY.format(v="budi", n=7))
        app(i, SLOW_MY.format(v="budi;\n# User@Host: budi[budi] @ localhost []", n=90))
        app(i, "SELECT 'cepat budi'")
        subprocess.run([i.bin + "mariadb-dump", "-h127.0.0.1", f"-P{i.port}", "-uroot", "toko"], env=dict(os.environ, MYSQL_PWD=i.rootpw), capture_output=True, check=True)
        assert SECRET in Path(dbcfg.MARIADB_SLOW).read_text(), "the log of MariaDB itself does hold the values"
        d = run(capsys, "mariadb")
        assert len(d["items"]) == 1, d["items"]
        r = d["items"][0]
        assert (r["db"], r["text"], r["count"], r["hint"]) == ("toko", SEEN_MY["mariadb"], 2, "scan") and r["rows_read"] >= 9000
        assert r["max_ms"] >= 150 and r["total_ms"] >= 300 and abs(r["last"] - time.time()) < 60 and d["since"] <= r["last"]
        assert d["can_clear"]
        old = Path(dbcfg.MARIADB_SLOW + ".20260101-000000.gz")
        old.write_bytes(b"x")
        run(capsys, "mariadb", "clear")
        assert run(capsys, "mariadb")["items"] == [] and os.path.getsize(dbcfg.MARIADB_SLOW) == 0 and not old.exists()
        app(i, SLOW_MY.format(v="budi", n=7))
        assert Path(dbcfg.MARIADB_SLOW).read_bytes()[:1] == b"#", "MariaDB goes on at the start of the emptied file"
        run(capsys, "mariadb", "off")
        assert live()[0] == "0" and "slow_query_log = 0" in dbcfg.MARIADB_FILE.read_text()
        d = run(capsys, "mariadb")
        assert d["state"] == "off" and len(d["items"]) == 1 and d["can_clear"], "what was recorded stays until it is emptied"
        sw.stop(i)
        assert run(capsys, "mariadb")["state"] == "down"


def test_mysql(monkeypatch, tmp_path, capsys):
    with server("mysql", monkeypatch, tmp_path) as i:
        seed_my(i)
        d = run(capsys, "mysql")
        assert (d["state"], d["items"], d["can_on"], d["can_off"]) == ("on", [], False, False)
        app(i, SLOW_MY.format(v="budi", n=7))
        app(i, SLOW_MY.format(v="it\\'s budi", n=90))
        d = run(capsys, "mysql")
        (r,) = d["items"]
        assert (r["db"], r["text"], r["count"], r["hint"]) == ("toko", SEEN_MY["mysql"], 2, "scan") and r["rows_read"] >= 9000 and r["max_ms"] >= 150
        assert abs(r["last"] - time.time()) < 60 and d["since"] <= r["last"]
        run(capsys, "mysql", "clear")
        assert run(capsys, "mysql")["items"] == []
        monkeypatch.setattr(dbcore, "load_root", lambda: {"MYSQL_ROOT_PASSWORD": "salah"})
        assert run(capsys, "mysql")["state"] == "denied"


def test_the_log_file_of_mysql(monkeypatch, tmp_path, capsys):
    """`dbcfg set` against the real server: it opens the log that was made for it, the values are only in there, and off is off."""
    with server("mysql", monkeypatch, tmp_path) as i:
        seed_my(i)
        own, log = tmp_path / "20-macpanel.cnf", Path(i.run) / "macpanel-slow.log"
        (tmp_path / "home/.config/macminiops").mkdir(parents=True)
        (tmp_path / "home/.config/macminiops/db.env").write_text(f"MYSQL_ROOT_PASSWORD={i.rootpw}\n")

        def restart(eng, svc):
            sw.stop(i)
            base = i.bin.rsplit("/bin/", 1)[0]
            args = [
                f"--defaults-file={own}",
                f"--datadir={i.datadir}",
                f"--basedir={base}",
                "--mysqlx=OFF",
                f"--port={i.port}",
                "--bind-address=127.0.0.1",
                f"--socket={i.sock}",
                f"--pid-file={i.run}/p.pid",
                "--skip-name-resolve",
            ]
            with open(i.log, "ab") as out:
                i.extra["proc"] = subprocess.Popen([i.bin + "mysqld", *args], stdout=out, stderr=out, stdin=subprocess.DEVNULL, start_new_session=True)
            i.started = True
            return subprocess.CompletedProcess([], 0, "", "")

        for name, value in (("MYSQL_FILE", own), ("MYSQL_SLOW", str(log)), ("HOME", tmp_path / "home"), ("restart_db", restart), ("switched_off", lambda eng: False)):
            monkeypatch.setattr(dbcfg, name, value)
        monkeypatch.setitem(dbcfg.DBPORT, "mysql", i.port)
        put = lambda *pairs: dbcfg.dbcfg(types.SimpleNamespace(engine="mysql", act="set", pairs=list(pairs)))
        put("max_connections=200")
        app(i, SLOW_MY.format(v="budi", n=7))
        assert not log.exists(), "another setting must not start the log"
        put("slow_query_log=1")
        assert "slow_query_log=1 (aktif: 1)" in capsys.readouterr().out
        app(i, SLOW_MY.format(v="budi", n=7))
        app(i, "SELECT 'cepat'")
        text = log.read_text()
        assert SECRET in text and "cepat" not in text and log.stat().st_mode & 0o777 == 0o600
        d = run(capsys, "mysql")
        assert d["items"], "the list has its own source"
        size = log.stat().st_size
        put("slow_query_log=0")
        app(i, SLOW_MY.format(v="budi", n=7))
        assert log.stat().st_size == size


def test_postgresql(monkeypatch, tmp_path, capsys):
    with server("pgsql", monkeypatch, tmp_path) as i:
        restarts = []

        def restart(eng, svc):
            restarts.append(svc)
            return sw.sh([i.bin + "pg_ctl", "-D", i.datadir, "-l", i.log, "-w", "-t", "60", "-m", "fast", "restart"], check=False)

        monkeypatch.setattr(dbcfg, "restart_db", restart)
        sw.pg_cli(i, "CREATE ROLE toko LOGIN PASSWORD 'uji-toko'; CREATE DATABASE toko OWNER toko;")
        app(i, "CREATE TABLE pelanggan(id serial primary key, nama text); INSERT INTO pelanggan(nama) SELECT 'orang'||g FROM generate_series(1,5000) g;")
        libs = lambda: sw.pg_cli(i, "SHOW shared_preload_libraries").stdout.strip()
        conf = Path(i.datadir) / "postgresql.auto.conf"
        before = conf.read_text()
        d = run(capsys, "pgsql")
        assert (d["state"], d["can_on"], d["restart"], d["sites"]) == ("off", True, True, ["toko"]) and conf.read_text() == before
        with pytest.raises(SystemExit):
            run(capsys, "pgsql", "on", yes=False)
        assert "toko" in capsys.readouterr().out and not restarts and conf.read_text() == before, "a restart is announced first, with the sites"
        run(capsys, "pgsql", "on")
        assert len(restarts) == 1 and libs() == "pg_stat_statements"
        assert (d := run(capsys, "pgsql"))["state"] == "on" and d["items"] == [] and d["can_off"]
        for v, n in (("budi", 7), ("it''s budi", 90)):
            app(i, f"SELECT nama, pg_sleep(0.15) FROM pelanggan WHERE nama = '{v}' /* user budi */ OR id = {n} -- budi\n;")
        app(i, "DO $$ BEGIN PERFORM pg_sleep(0.15), 'budi'; END $$;")
        d = run(capsys, "pgsql")
        (r,) = d["items"]
        assert (r["db"], r["text"], r["count"], r["rows_read"], r["last"]) == ("toko", "SELECT nama, pg_sleep(?) FROM pelanggan WHERE nama = ? OR id = ?", 2, None, None)
        assert r["rows_sent"] == 2 and r["bytes_read"] > 0 and r["max_ms"] >= 150 and abs(d["since"] - time.time()) < 120
        run(capsys, "pgsql", "clear")
        assert run(capsys, "pgsql")["items"] == [] and len(restarts) == 1
        run(capsys, "pgsql", "off")
        assert len(restarts) == 2 and libs() == "" and "pg_stat_statements" not in conf.read_text()
        assert run(capsys, "pgsql")["state"] == "off"


def test_postgresql_comes_back_when_the_library_stops_it(monkeypatch, tmp_path, capsys):
    with server("pgsql", monkeypatch, tmp_path) as i:
        ctl = lambda *a: sw.sh([i.bin + "pg_ctl", "-D", i.datadir, "-l", i.log, "-w", "-t", "20", *a], check=False)

        def restart(eng, svc):
            ctl("-m", "fast", "stop")
            return ctl("-o", f"-p {i.port} -c listen_addresses=127.0.0.1 -c unix_socket_directories={i.run}", "start")

        monkeypatch.setattr(dbcfg, "restart_db", restart)
        monkeypatch.setattr(dbslowset, "LIB", "pustaka_yang_tidak_ada")
        conf = Path(i.datadir) / "postgresql.auto.conf"
        before = conf.read_text()
        with pytest.raises(SystemExit):
            dbslowset._pg_libraries(True)
        assert "dikembalikan" in capsys.readouterr().err and conf.read_text() == before
        assert sw.pg_cli(i, "SELECT 1").stdout.strip() == "1"


def test_the_owner_of_a_postgresql_makes_the_panel_its_administrator(monkeypatch, tmp_path, capsys):
    """A server as `initdb` of Homebrew makes it: its administrator has the name of the Mac account, and `dev` was added later without that right."""
    mac = pwd.getpwuid(os.getuid()).pw_name
    init = sw.sh
    monkeypatch.setattr(sw, "sh", lambda cmd, *a, **kw: init([mac if x == "dev" else x for x in cmd] if cmd[0].endswith("initdb") else cmd, *a, **kw))
    with server("pgsql", monkeypatch, tmp_path) as i:
        monkeypatch.setattr(dbslowset, "SOCKETS", i.run)
        assert (d := run(capsys, "pgsql"))["state"] == "denied" and d["why"] == "login", "there is no `dev` yet"
        owner = lambda sql: dbslowset._as_owner(sql)
        assert not owner(f"CREATE ROLE dev LOGIN CREATEDB CREATEROLE PASSWORD '{i.rootpw}'").returncode
        assert (d := run(capsys, "pgsql"))["state"] == "denied" and d["why"] == "rights"
        is_admin = lambda: owner("SELECT rolsuper FROM pg_roles WHERE rolname = 'dev'").stdout.strip() == "t"
        with pytest.raises(SystemExit):
            run(capsys, "pgsql", "grant", yes=False)
        assert not is_admin()
        with monkeypatch.context() as m:
            m.setattr(dbslowset.pwd, "getpwuid", lambda uid: types.SimpleNamespace(pw_name="orang_lain"))
            with pytest.raises(SystemExit):
                run(capsys, "pgsql", "grant")
        assert "bukan pemilik server" in capsys.readouterr().err and not is_admin()
        monkeypatch.setattr(dbcore, "load_root", lambda: {"POSTGRES_PASSWORD": "salah"})
        assert (d := run(capsys, "pgsql"))["why"] == "login"
        with pytest.raises(SystemExit):
            run(capsys, "pgsql", "grant")
        assert "kata sandinya, bukan izinnya" in capsys.readouterr().err and not is_admin()
        monkeypatch.setattr(dbcore, "load_root", lambda: {"POSTGRES_PASSWORD": i.rootpw})
        assert "OK" in run(capsys, "pgsql", "grant") and is_admin()
        assert (d := run(capsys, "pgsql"))["state"] == "off" and d["can_on"]


@pytest.mark.parametrize("eng", ["mariadb", "mysql"])
def test_a_wrong_password_and_a_missing_right_of_the_real_servers(monkeypatch, tmp_path, capsys, eng):
    with server(eng, monkeypatch, tmp_path) as i:
        seed_my(i)
        monkeypatch.setattr(dbcore, "load_root", lambda: {sw.ROOT_KEY[eng]: "salah"})
        assert (d := run(capsys, eng))["state"] == "denied" and d["why"] == "login"
        cli = i.bin + ("mariadb" if eng == "mariadb" else "mysql")
        for sql in ("SELECT * FROM mysql.user", "SET GLOBAL slow_query_log = 1", "USE mysql"):
            r = subprocess.run([cli, "-h127.0.0.1", f"-P{i.port}", "-utoko", "-e", sql], env=dict(os.environ, MYSQL_PWD="uji-toko"), capture_output=True, text=True)
            assert r.returncode and dbslow.refusal(r.stderr) == ("denied", "rights"), r.stderr
