"""lab setup: database baru, agen, worker tersimpan, dan pemeriksaan. Semua jalur palsu; tidak ada brew, launchctl, atau server asli."""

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
    """Prefix, HOME, dan launchctl palsu. b.up menentukan apakah database 'menjawab' setelah layanannya dinyalakan."""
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
    assert (data / "ibdata1").exists() and [p.name for p in data.parent.iterdir()] == [folder], "tidak boleh ada folder sementara tersisa"
    pw = S.root_keys()[sw.ROOT_KEY[eng]]
    assert len(pw) >= 20 and box.env.stat().st_mode & 0o777 == 0o600
    assert pw not in capsys.readouterr().out and pw not in str(box.calls), "kata sandi tidak dicetak dan tidak menjadi argumen"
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
    """Setelah uninstall tingkat 2: data dan db.env masih ada, LaunchAgent MariaDB sudah hilang."""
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
    with pytest.raises(S.SetupError, match="lab service logs mariadb"):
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
    assert [S.LABBIN, "php", "install", "8.5"] in ran and any(x[1:4] == ["setup", "db", "mariadb"] for x in ran), "satu kegagalan tidak menghentikan sisanya"
    assert "Gagal: PHP 8.4." in capsys.readouterr().out
    a.php = "8.4;rm"
    with pytest.raises(S.SetupError):
        S.stack(a)


def test_check_exit_code_follows_the_panel_not_the_todo_items(monkeypatch, capsys):
    a = types.SimpleNamespace(wait=0, json=False)
    rows = [("answers", "must", True, "panel", ""), ("dns", "todo", False, "dns", "perintah")]
    monkeypatch.setattr(S, "checks", lambda w: rows)
    assert S.check(a) == 0 and "-> perintah" in capsys.readouterr().out
    rows.append(("https", "must", False, "https", "lihat"))
    assert S.check(a) == 1 and "BELUM bisa dipakai: https" in capsys.readouterr().out
    a.json = True
    assert S.check(a) == 1 and '"ok": false' in capsys.readouterr().out


@pytest.mark.skipif(os.environ.get("MACPANEL_DB_INTEGRATION") != "1", reason="biner database asli; set MACPANEL_DB_INTEGRATION=1")
@pytest.mark.parametrize("eng", list(dbver.DEFAULTS))
def test_real_server_starts_from_the_new_data_with_our_configuration(tmp_path, monkeypatch, eng):
    """Biner asli di folder dan port sementara: folder data yang sudah diganti nama harus bisa dijalankan dengan berkas konfigurasi yang kita tulis."""
    monkeypatch.setattr(S, "PREFIX", tmp_path)
    monkeypatch.setattr(S, "CRED", tmp_path / "cred")
    (tmp_path / "etc").mkdir()
    ver, port, run = dbver.active(eng), sw.free_port(), sw.new_temp(eng, "1")
    data = tmp_path / "var" / eng
    S.write_db_config(eng, data)
    S.init_data(eng, ver, data, "sandi-uji-123456")
    assert S.root_keys() == {sw.ROOT_KEY[eng]: "sandi-uji-123456"}
    i = sw.Inst(eng, ver, str(data), port, "sandi-uji-123456")
    if eng == "pgsql":
        argv = [i.bin + "postgres", "-D", str(data), "-p", str(port), "-k", run.run]
    else:
        cnf = tmp_path / ("etc/mariadb/my.cnf" if eng == "mariadb" else "etc/my.cnf")
        argv = [
            i.bin + ("mariadbd" if eng == "mariadb" else "mysqld"),
            f"--defaults-file={cnf}",
            f"--basedir={i.bin.removesuffix('/bin/')}",
            f"--datadir={data}",
            f"--port={port}",
            f"--socket={run.run}/s",
        ]
    p = subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env={**os.environ, **sw.LOCALE})
    try:
        ask = sw.pg_cli if eng == "pgsql" else sw.my_cli
        for _ in range(60):
            r = ask(i, "SELECT 1", check=False)
            if r.returncode == 0:
                break
            time.sleep(0.5)
        assert r.stdout.strip() == "1", r.stderr
        if eng != "pgsql":
            assert ask(i, "SELECT @@bind_address").stdout.strip() == "127.0.0.1", "konfigurasi kita harus terbaca"
        i.rootpw = "salah-sandi-1234"
        assert ask(i, "SELECT 1", check=False).returncode != 0, "tanpa kata sandi yang benar harus ditolak"
    finally:
        p.terminate()
        p.wait(60)
        sw.destroy_temp(run)
