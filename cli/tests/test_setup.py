"""macpanel setup: new databases, agents, saved workers, and the checks. All paths are fake; there is no real brew, launchctl or server."""

import os
import plistlib
import subprocess
import time
import types

import pytest
from labcli import dbswitch as sw
from labcli import dbver
from labcli import setup as S


def done(rc=0, out="", err=""):
    return types.SimpleNamespace(returncode=rc, stdout=out, stderr=err)


@pytest.fixture
def box(tmp_path, monkeypatch):
    """Fake prefix, HOME and launchctl. b.up decides whether the database 'answers' after its service is started."""
    b = types.SimpleNamespace(tmp=tmp_path, calls=[], up=True, started=False, inits=[])
    for n, p in {"PREFIX": "brew", "LAUNCH": "home/LaunchAgents", "LOGS": "home/Logs", "CRED": "home/cred", "SAVED": "mp/server/saved-agents", "OPS": "mp/server"}.items():
        monkeypatch.setattr(S, n, tmp_path / p)
    monkeypatch.setattr(dbver, "VAR", str(tmp_path / "brew/var"))
    monkeypatch.setenv("MACPANEL_DB_VERSIONS", str(tmp_path / "versions.json"))
    (tmp_path / "brew/etc").mkdir(parents=True)
    (tmp_path / "home/cred").mkdir(parents=True)

    def sh(cmd, **kw):
        b.calls.append(cmd)
        if cmd[1] == "print":
            return done(1)
        if cmd[1] in ("bootstrap", "services"):
            b.started = True
        return done()

    def init(i):
        b.inits.append(i)
        S.Path(i.datadir).mkdir(parents=True)
        (S.Path(i.datadir) / "ibdata1").write_text("baru")

    monkeypatch.setattr(S, "sh", sh)
    monkeypatch.setattr(S, "answers", lambda e: b.up and b.started)
    monkeypatch.setattr(S, "port_open", lambda p: False)
    monkeypatch.setattr(sw, "install_formula", lambda *a, **k: None)
    monkeypatch.setattr(sw, "init_start", init)
    b.env = tmp_path / "home/cred/db.env"
    return b


@pytest.mark.parametrize(("eng", "folder"), [("mariadb", "mariadb"), ("mysql", "mysql"), ("pgsql", "postgresql@17")])
def test_a_new_database_gets_data_a_private_password_and_a_service(box, capsys, eng, folder):
    S.setup_db(eng, sleep=lambda s: None)
    data = box.tmp / "brew/var" / folder
    assert (data / "ibdata1").exists() and [p.name for p in data.parent.iterdir()] == [folder], "no temporary folder may be left behind"
    pw = S.root_keys()[sw.ROOT_KEY[eng]]
    assert len(pw) >= 20 and box.env.stat().st_mode & 0o777 == 0o600
    assert pw not in capsys.readouterr().out and pw not in str(box.calls), "the password must not be printed or become an argument"
    if eng == "mariadb":
        p = plistlib.loads((S.LAUNCH / "com.macminiops.mariadb.plist").read_bytes())
        assert f"--defaults-file={S.PREFIX}/etc/mariadb/my.cnf" in p["ProgramArguments"]
        assert "bind-address = 127.0.0.1" in (S.PREFIX / "etc/mariadb/my.cnf").read_text()
    if eng == "mysql":
        assert "port = 3307" in (S.PREFIX / "etc/my.cnf.d/10-local.cnf").read_text() and "!includedir" in (S.PREFIX / "etc/my.cnf").read_text()
    if eng == "pgsql":
        assert (S.LAUNCH / "com.macminiops.pg-guard.plist").exists()


def test_existing_data_without_its_password_is_never_touched(box):
    d = box.tmp / "brew/var/mariadb"
    d.mkdir(parents=True)
    (d / "ibdata1").write_text("penting")
    with pytest.raises(S.SetupError, match="Data tidak disentuh"):
        S.setup_db("mariadb")
    assert (d / "ibdata1").read_text() == "penting" and not box.inits and not box.env.exists() and not box.started


def test_reinstall_reuses_existing_data_and_password(box):
    """After uninstall level 2: the data and db.env still exist, the MariaDB LaunchAgent is gone."""
    d = box.tmp / "brew/var/mariadb"
    d.mkdir(parents=True)
    (d / "ibdata1").write_text("penting")
    box.env.write_text("MARIADB_ROOT_PASSWORD=lama-sekali-123\n")
    S.setup_db("mariadb")
    assert not box.inits and (d / "ibdata1").read_text() == "penting" and (S.LAUNCH / "com.macminiops.mariadb.plist").exists()


def test_password_restored_from_a_backup_is_used_for_the_new_engine(box):
    box.env.write_text("MYSQL_ROOT_PASSWORD=dari-backup-123\nPOSTGRES_PASSWORD=pg\n")
    S.setup_db("mysql")
    assert box.inits[0].rootpw == "dari-backup-123" and S.root_keys()["POSTGRES_PASSWORD"] == "pg"


def test_failed_initialisation_leaves_no_half_made_data(box, monkeypatch):
    def boom(i):
        S.Path(i.datadir).mkdir(parents=True)
        raise sw.SwitchError("mysqld gagal")

    monkeypatch.setattr(sw, "init_start", boom)
    with pytest.raises(sw.SwitchError):
        S.setup_db("mysql")
    assert list((box.tmp / "brew/var").iterdir()) == [] and not box.env.exists()


def test_port_taken_by_another_program_is_refused_before_any_change(box, monkeypatch):
    monkeypatch.setattr(S, "port_open", lambda p: True)
    with pytest.raises(S.SetupError, match="3306"):
        S.setup_db("mariadb")
    assert not box.inits and not (S.PREFIX / "etc/mariadb").exists()


def test_a_database_that_never_answers_is_an_error(box):
    box.up = False
    with pytest.raises(S.SetupError, match="macpanel service logs mariadb"):
        S.setup_db("mariadb", tries=2, sleep=lambda s: None)


def test_your_mysql_configuration_is_extended_not_replaced(box):
    cnf = S.PREFIX / "etc/my.cnf"
    cnf.write_text("[mysqld]\nbind-address = 127.0.0.1\n")
    S.write_db_config("mysql", None)
    S.write_db_config("mysql", None)
    assert cnf.read_text().startswith("[mysqld]\nbind-address") and cnf.read_text().count("!includedir") == 1
    assert len(list(cnf.parent.glob("my.cnf.bak-*"))) == 1


def save_worker(box, name, folder):
    S.SAVED.mkdir(parents=True, exist_ok=True)
    f = S.SAVED / f"{name}.plist"
    f.write_bytes(plistlib.dumps({"Label": name, "WorkingDirectory": str(folder), "ProgramArguments": ["/usr/bin/true"]}))
    return f


def test_saved_workers_come_back_only_where_it_is_safe(box, capsys):
    good, gone, kept = (save_worker(box, f"com.lab.{n}", d) for n, d in (("worker.a", box.tmp), ("worker.b", box.tmp / "tidak-ada"), ("job.c", box.tmp)))
    S.LAUNCH.mkdir(parents=True)
    (S.LAUNCH / "com.lab.job.c.plist").write_text("milik saya")
    S.workers()
    assert (S.LAUNCH / "com.lab.worker.a.plist").exists() and not good.exists()
    assert gone.exists() and not (S.LAUNCH / "com.lab.worker.b.plist").exists()
    assert kept.exists() and (S.LAUNCH / "com.lab.job.c.plist").read_text() == "milik saya"
    assert "1 worker" in capsys.readouterr().out


def test_worker_definition_survives_a_failed_load(box, monkeypatch):
    f = save_worker(box, "com.lab.worker.a", box.tmp)
    monkeypatch.setattr(S, "lc", lambda *a: done(5, err="Bootstrap failed"))
    with pytest.raises(S.SetupError):
        S.workers()
    assert f.exists() and not (S.LAUNCH / "com.lab.worker.a.plist").exists()


def test_stack_only_plans_without_yes_and_reports_every_failure(box, monkeypatch, capsys):
    ran = []
    monkeypatch.setattr(S, "stream", lambda argv: ran.append(argv) or (1 if "8.4" in argv else 0))
    a = types.SimpleNamespace(php="8.4,8.5", db="mariadb", no_redis=False, no_runtimes=True, yes=False)
    assert S.stack(a) == 0 and not ran
    a.yes = True
    assert S.stack(a) == 1
    assert [S.LABBIN, "php", "install", "8.5"] in ran and any(x[1:4] == ["setup", "db", "mariadb"] for x in ran), "one failure must not stop the rest"
    assert "Gagal: PHP 8.4." in capsys.readouterr().out
    a.php = "8.4;rm"
    with pytest.raises(S.SetupError):
        S.stack(a)


def test_check_exit_code_follows_the_panel_not_the_todo_items(monkeypatch, capsys):
    a = types.SimpleNamespace(wait=0, json=False)
    rows = [("answers", "must", True, "panel", "", ""), ("dns", "todo", False, "dns", "perintah", "sebab")]
    monkeypatch.setattr(S, "checks", lambda w: rows)
    assert S.check(a) == 0 and "dns (sebab)\n        -> perintah" in capsys.readouterr().out
    rows.append(("https", "must", False, "https", "lihat", ""))
    assert S.check(a) == 1 and "BELUM bisa dipakai: https" in capsys.readouterr().out
    a.json = True
    assert S.check(a) == 1 and '"ok": false' in capsys.readouterr().out


def serve(i, data, port, run, prefix):
    """The engine's own server on this data, with the configuration file we write. The caller stops it."""
    if i.eng == "pgsql":
        argv = [i.bin + "postgres", "-D", str(data), "-p", str(port), "-k", run.run]
    else:
        cnf = prefix / ("etc/mariadb/my.cnf" if i.eng == "mariadb" else "etc/my.cnf")
        argv = [
            i.bin + ("mariadbd" if i.eng == "mariadb" else "mysqld"),
            f"--defaults-file={cnf}",
            f"--basedir={i.bin.removesuffix('/bin/')}",
            f"--datadir={data}",
            f"--port={port}",
            f"--socket={run.run}/s",
        ]
    return subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env={**os.environ, **sw.LOCALE})


@pytest.mark.skipif(os.environ.get("MACPANEL_DB_INTEGRATION") != "1", reason="real database binaries; set MACPANEL_DB_INTEGRATION=1")
@pytest.mark.parametrize("eng", list(dbver.DEFAULTS))
def test_real_server_starts_from_the_new_data_with_our_configuration(tmp_path, monkeypatch, eng):
    """Real binaries in a temporary folder and port: a data folder that was renamed must run with the configuration file that setup writes."""
    monkeypatch.setattr(S, "PREFIX", tmp_path)
    monkeypatch.setattr(S, "CRED", tmp_path / "cred")
    (tmp_path / "etc").mkdir()
    ver, port, run = dbver.active(eng), sw.free_port(), sw.new_temp(eng, "1")
    data = tmp_path / "var" / eng
    S.write_db_config(eng, data)
    S.init_data(eng, ver, data, "sandi-uji-123456")
    assert S.root_keys() == {sw.ROOT_KEY[eng]: "sandi-uji-123456"}
    i = sw.Inst(eng, ver, str(data), port, "sandi-uji-123456")
    p = serve(i, data, port, run, tmp_path)
    try:
        ask = sw.pg_cli if eng == "pgsql" else sw.my_cli
        for _ in range(60):
            r = ask(i, "SELECT 1", check=False)
            if r.returncode == 0:
                break
            time.sleep(0.5)
        assert r.stdout.strip() == "1", r.stderr
        if eng != "pgsql":
            assert ask(i, "SELECT @@bind_address").stdout.strip() == "127.0.0.1", "the configuration that setup writes must be read"
        i.rootpw = "salah-sandi-1234"
        assert ask(i, "SELECT 1", check=False).returncode != 0, "must be refused without the right password"
    finally:
        p.terminate()
        p.wait(60)
        sw.destroy_temp(run)


@pytest.mark.skipif(os.environ.get("MACPANEL_DB_INTEGRATION") != "1", reason="real database binaries; set MACPANEL_DB_INTEGRATION=1")
@pytest.mark.parametrize("eng", list(dbver.DEFAULTS))
def test_real_engine_is_set_up_from_nothing_then_continued_with_its_own_data(tmp_path, monkeypatch, capsys, eng):
    """The whole `macpanel setup db` with real binaries, in temporary folders and on a free port. Only brew and launchctl are left out: serve() stands in for them."""
    port, run, servers = sw.free_port(), sw.new_temp(eng, "1"), []
    for n, p in {"PREFIX": ".", "LAUNCH": "LaunchAgents", "LOGS": "Logs", "CRED": "cred"}.items():
        monkeypatch.setattr(S, n, tmp_path / p)
    monkeypatch.setattr(dbver, "VAR", str(tmp_path / "var"))
    monkeypatch.setenv("MACPANEL_DB_VERSIONS", str(tmp_path / "versions.json"))
    monkeypatch.setitem(sw.LIVE_PORT, eng, port)
    monkeypatch.setattr(sw, "install_formula", lambda *a, **k: None)
    (tmp_path / "etc").mkdir()
    ask = lambda sql: (sw.pg_cli if eng == "pgsql" else sw.my_cli)(sw.Inst(eng, dbver.active(eng), "", port, S.root_keys()[sw.ROOT_KEY[eng]]), sql, check=False)
    monkeypatch.setattr(S, "answers", lambda e: bool(servers) and servers[-1].poll() is None and ask("SELECT 1").returncode == 0)
    monkeypatch.setattr(S, "start_db", lambda e, ver, data: servers.append(serve(sw.Inst(e, ver, str(data), port, ""), data, port, run, tmp_path)))
    try:
        S.setup_db(eng)
        out, keys = capsys.readouterr().out, S.root_keys()
        assert "[1/3]" in out and "[2/3] menyiapkan data baru" in out and f"127.0.0.1:{port}" in out and ask("CREATE DATABASE toko").returncode == 0
        S.setup_db(eng)
        assert "sudah berjalan" in capsys.readouterr().out and len(servers) == 1
        servers[-1].terminate()
        servers[-1].wait(60)
        S.setup_db(eng)
        names = ask("SELECT datname FROM pg_database" if eng == "pgsql" else "SHOW DATABASES").stdout.split()
        assert "[2/3] memakai data yang sudah ada" in capsys.readouterr().out and "toko" in names and S.root_keys() == keys
        assert not list((tmp_path / "var").glob("*.setup-*")), "no temporary data folder is left behind"
    finally:
        for p in servers:
            if p.poll() is None:
                p.terminate()
                p.wait(60)
        sw.destroy_temp(run)
