import plistlib
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from labcli import dbcutdrv as dv
from labcli import dbswitch as sw
from labcli import dbver

REAL_PLIST = Path.home() / "Library/LaunchAgents/com.macminiops.mariadb.plist"
REAL_CNF = Path("/opt/homebrew/etc/mariadb/my.cnf")


@pytest.fixture(autouse=True)
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("MACPANEL_DB_VERSIONS", str(tmp_path / "v.json"))
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))

    def forbidden(*a, **k):
        raise AssertionError("tes unit tidak boleh menginisialisasi atau menyalakan database sungguhan (pakai tiruan)")

    # Permanent fence: an early version of a test once really ran initdb/mariadbd in /opt/homebrew/var.
    monkeypatch.setattr(sw, "init_start", forbidden)
    monkeypatch.setattr(sw.subprocess, "Popen", forbidden)


def sample_plist():
    return plistlib.dumps(
        {
            "Label": "com.macminiops.mariadb",
            "ProgramArguments": ["/opt/homebrew/opt/mariadb@11.8/bin/mariadbd", "--defaults-file=/opt/homebrew/etc/mariadb/my.cnf", "--basedir=/opt/homebrew/opt/mariadb@11.8"],
            "WorkingDirectory": "/opt/homebrew/var/mariadb",
            "KeepAlive": True,
        }
    )


def test_mariadb_plist_rewrite_changes_only_binary_basedir_workdir():
    d = plistlib.loads(dv.rewrite_mariadb_plist(sample_plist(), "mariadb@11.8", "mariadb@12.3", "/opt/homebrew/var/mariadb-12.3"))
    a = d["ProgramArguments"]
    assert a[0] == "/opt/homebrew/opt/mariadb@12.3/bin/mariadbd" and a[2] == "--basedir=/opt/homebrew/opt/mariadb@12.3"
    assert a[1] == "--defaults-file=/opt/homebrew/etc/mariadb/my.cnf"
    assert d["WorkingDirectory"].endswith("mariadb-12.3") and d["KeepAlive"] is True and d["Label"] == "com.macminiops.mariadb"


@pytest.mark.parametrize("bad", [{"ProgramArguments": ["x"]}, {"ProgramArguments": ["/bin/other", "a", "b"]}, {}])
def test_mariadb_plist_rewrite_refuses_unknown_shapes(bad):
    with pytest.raises(sw.SwitchError):
        dv.rewrite_mariadb_plist(plistlib.dumps(bad), "mariadb@11.8", "mariadb@12.3", "/x")


@pytest.mark.skipif(not REAL_PLIST.exists(), reason="the real MariaDB plist does not exist")
def test_rewrite_works_on_a_copy_of_the_real_mariadb_plist_and_leaves_original_alone():
    before = REAL_PLIST.read_bytes()
    new = plistlib.loads(dv.rewrite_mariadb_plist(before, "mariadb@11.8", "mariadb@12.3", "/opt/homebrew/var/mariadb-12.3"))
    assert new["ProgramArguments"][0].endswith("mariadb@12.3/bin/mariadbd")
    assert "mariadb@11.8" not in " ".join(new["ProgramArguments"])
    assert REAL_PLIST.read_bytes() == before


def test_cnf_datadir_rewrite():
    t = "[client]\nsocket = /tmp/m.sock\n[mysqld]\ndatadir = /opt/homebrew/var/mariadb\nport = 3306\n"
    out = dv.rewrite_cnf_datadir(t, "/opt/homebrew/var/mariadb-12.3")
    assert "datadir = /opt/homebrew/var/mariadb-12.3\n" in out and "port = 3306" in out and out.endswith("\n")
    assert out.count("datadir") == 1
    with pytest.raises(sw.SwitchError):
        dv.rewrite_cnf_datadir("[mysqld]\nport = 1\n", "/x")
    with pytest.raises(sw.SwitchError):
        dv.rewrite_cnf_datadir("datadir = /a\ndatadir = /b\n", "/x")


@pytest.mark.skipif(not REAL_CNF.exists(), reason="the real MariaDB my.cnf does not exist")
def test_cnf_rewrite_on_the_real_file_content_keeps_everything_else():
    t = REAL_CNF.read_text()
    out = dv.rewrite_cnf_datadir(t, "/opt/homebrew/var/mariadb-12.3")
    assert sorted(set(t.splitlines()) - set(out.splitlines())) == [next(x for x in t.splitlines() if x.strip().startswith("datadir"))]
    assert REAL_CNF.read_text() == t


def test_mysql_plist_shape():
    d = plistlib.loads(dv.mysql_plist("com.macminiops.mysql", "mysql@9.7", "/opt/homebrew/var/mysql-9.7", "/tmp/l.log"))
    assert d["ProgramArguments"] == ["/opt/homebrew/opt/mysql@9.7/bin/mysqld", "--basedir=/opt/homebrew/opt/mysql@9.7", "--datadir=/opt/homebrew/var/mysql-9.7"]
    assert d["Label"] == "com.macminiops.mysql" and d["KeepAlive"] and d["RunAtLoad"]
    assert not any("password" in str(v).lower() for v in d.values()), "there must be no password in the plist"


def test_fresh_pg_cluster_detection(tmp_path):
    c = tmp_path / "c"
    (c / "base" / "1").mkdir(parents=True)
    (c / "base" / "5").mkdir()
    (c / "PG_VERSION").write_text("18")
    assert dv.fresh_pg_cluster(c) is True
    (c / "base" / "16384").mkdir()  # there is a user database
    assert dv.fresh_pg_cluster(c) is False
    (c / "base" / "16384").rmdir()
    (c / "postmaster.pid").write_text("1")  # running
    assert dv.fresh_pg_cluster(c) is False
    assert dv.fresh_pg_cluster(tmp_path / "tidak-ada") is False


def test_aside_moves_never_deletes(tmp_path):
    d = tmp_path / "data"
    d.mkdir()
    (d / "f").write_text("penting")
    new = dv.aside(d, "T1")
    assert not d.exists() and (new / "f").read_text() == "penting" and new.name == "data.failed-T1"
    assert dv.aside(d, "T2") is None
    d.mkdir()
    assert dv.aside(d, "T3", "fresh").name == "data.fresh-T3"


# ---- order of the service commands with a fake sh


class Rec:
    def __init__(self):
        self.calls = []

    def __call__(self, cmd, env=None, inp=None, check=True, timeout=900):
        self.calls.append([str(c) for c in cmd])
        return SimpleNamespace(stdout="", stderr="", returncode=0)

    def has(self, *seq):
        return any(c[: len(seq)] == list(seq) for c in self.calls)

    def idx(self, *seq):
        return next(i for i, c in enumerate(self.calls) if c[: len(seq)] == list(seq))


def drv(eng, tmp_path, monkeypatch, src_ver):
    rec = Rec()
    src = sw.Inst(eng, src_ver, f"/opt/homebrew/var/{'postgresql@' + src_ver if eng == 'pgsql' else eng}", {"pgsql": 5432, "mariadb": 3306, "mysql": 3307}[eng], "pw", started=True)
    d = dv.make(eng, {"pgsql": "18", "mariadb": "12.3", "mysql": "9.7"}[eng], src_inst=src, sh=rec, sleep=lambda s: None, uid=501, home=tmp_path, ts="T", wait_tries=2)
    monkeypatch.setattr(d, "_wait", lambda inst, up=True: None)
    return d, rec


def test_pg_driver_stops_with_brew_and_strips_freeze(tmp_path, monkeypatch):
    d, rec = drv("pgsql", tmp_path, monkeypatch, "17")
    d._src.datadir = str(tmp_path / "pg17")
    Path(d._src.datadir).mkdir()
    (Path(d._src.datadir) / "postgresql.auto.conf").write_text("default_transaction_read_only = 'on'\nx = 1\n")
    d.stop_src()
    assert rec.has(dv.BREW, "services", "stop", "postgresql@17")
    assert (Path(d._src.datadir) / "postgresql.auto.conf").read_text() == "x = 1\n"


def test_pg_driver_activate_and_restart_use_the_right_formulas(tmp_path, monkeypatch):
    d, rec = drv("pgsql", tmp_path, monkeypatch, "17")
    d.dst = sw.Inst("pgsql", "18", "/d", 1, "pw")
    monkeypatch.setattr(sw, "stop", lambda i: None)
    live = d.activate_dst()
    assert rec.has(dv.BREW, "services", "start", "postgresql@18") and live.port == 5432 and live.ver == "18" and d.activated
    d.restart_src()
    assert rec.has(dv.BREW, "services", "start", "postgresql@17")


def test_activated_flag_is_set_before_starting_the_service(tmp_path, monkeypatch):
    d, rec = drv("pgsql", tmp_path, monkeypatch, "17")
    d.dst = sw.Inst("pgsql", "18", "/d", 1, "pw")
    monkeypatch.setattr(sw, "stop", lambda i: None)

    def boom():
        raise sw.SwitchError("brew gagal")

    monkeypatch.setattr(d, "_start_dst_service", boom)
    with pytest.raises(sw.SwitchError):
        d.activate_dst()
    assert d.activated is True, "a service that came up halfway must still be stopped by the rollback"


def test_mariadb_activation_backs_up_rewrites_and_rollback_restores(tmp_path, monkeypatch):
    d, rec = drv("mariadb", tmp_path, monkeypatch, "11.8")
    (tmp_path / "Library/LaunchAgents").mkdir(parents=True)
    plist = tmp_path / "Library/LaunchAgents/com.macminiops.mariadb.plist"
    plist.write_bytes(sample_plist())
    cnf = tmp_path / "my.cnf"
    cnf.write_text("[mysqld]\ndatadir = /opt/homebrew/var/mariadb\n")
    monkeypatch.setattr(dv.MariaLive, "cnf_path", cnf)
    d.dst = sw.Inst("mariadb", "12.3", "/d", 1, "pw")
    monkeypatch.setattr(sw, "stop", lambda i: None)
    orig_plist, orig_cnf = plist.read_bytes(), cnf.read_text()
    d.activate_dst()
    assert b"mariadb@12.3" in plist.read_bytes() and "mariadb-12.3" in cnf.read_text()
    assert Path(f"{plist}.bak-T").read_bytes() == orig_plist and Path(f"{cnf}.bak-T").read_text() == orig_cnf
    assert rec.has(dv.LAUNCHCTL, "bootstrap", "gui/501", str(plist))
    d.discard_dst()
    d.restart_src()
    assert plist.read_bytes() == orig_plist and cnf.read_text() == orig_cnf, "the rollback must restore the files exactly"
    assert rec.idx(dv.LAUNCHCTL, "bootout", "gui/501/com.macminiops.mariadb") < len(rec.calls)


def test_mysql_commit_marks_service_as_launchd_and_rollback_removes_new_plist(tmp_path, monkeypatch):
    d, rec = drv("mysql", tmp_path, monkeypatch, "8.4")
    (tmp_path / "Library/LaunchAgents").mkdir(parents=True)
    d.dst = sw.Inst("mysql", "9.7", "/d", 1, "pw")
    monkeypatch.setattr(sw, "stop", lambda i: None)
    d.stop_src()
    assert rec.has(dv.BREW, "services", "stop", "mysql@8.4")
    d.activate_dst()
    assert d.plist_path.exists() and rec.has(dv.LAUNCHCTL, "bootstrap", "gui/501", str(d.plist_path))
    d.discard_dst()
    d.restart_src()
    assert not d.plist_path.exists(), "the new plist that the switch created must be removed on rollback"
    assert rec.has(dv.BREW, "services", "start", "mysql@8.4")
    assert dbver.service_kind("mysql") == "brew"
    d.commit()
    assert dbver.service_kind("mysql") == "launchd"


def test_prepare_refuses_missing_formula_and_existing_datadir(tmp_path, monkeypatch):
    d, rec = drv("mariadb", tmp_path, monkeypatch, "11.8")
    monkeypatch.setattr(dbver, "bindir", lambda e, v=None: str(tmp_path / "tidak-ada") + "/")
    with pytest.raises(sw.SwitchError, match="belum terpasang"):
        d.prepare_dst()
    assert rec.calls == []
    fake = tmp_path / "bin"
    fake.mkdir()
    (fake / "mariadbd").write_text("")
    monkeypatch.setattr(dbver, "bindir", lambda e, v=None: str(fake) + "/")
    existing = tmp_path / "sudah-ada"
    existing.mkdir()
    (existing / "data.txt").write_text("penting")
    d.dst_datadir = str(existing)
    with pytest.raises(sw.SwitchError, match="tidak ditimpa"):
        d.prepare_dst()
    assert (existing / "data.txt").read_text() == "penting" and d.dst is None


def test_take_lock_is_exclusive_and_reclaims_stale(tmp_path):
    p = tmp_path / "l"
    assert dv.take_lock(p) == p
    with pytest.raises(sw.SwitchError, match="sedang berjalan"):
        dv.take_lock(p)
    p.write_text("999999")  # no such pid
    assert dv.take_lock(p) == p


def test_service_kind_defaults_and_validation(tmp_path):
    f = tmp_path / "s.json"
    assert dbver.service_kind("mysql", f) == "brew" and dbver.service_kind("mariadb", f) == "launchd" and dbver.service_kind("pgsql", f) == "brew"
    dbver.save_service("mysql", "launchd", f)
    assert dbver.service_kind("mysql", f) == "launchd"
    dbver.save("mysql", "9.7", f)
    assert dbver.service_kind("mysql", f) == "launchd", "save() must not delete the service kind"
    for eng, kind in (("pgsql", "launchd"), ("mysql", "cron"), ("oracle", "brew")):
        with pytest.raises(ValueError):
            dbver.save_service(eng, kind, f)


def test_guard_makes_a_real_database_start_impossible_in_unit_tests(tmp_path, monkeypatch):
    d, _ = drv("mariadb", tmp_path, monkeypatch, "11.8")
    monkeypatch.setattr(dbver, "bindir", lambda e, v=None: str(tmp_path) + "/")
    (tmp_path / "mariadbd").write_text("")
    d.dst_datadir = str(tmp_path / "belum-ada")
    with pytest.raises(AssertionError, match="tidak boleh menginisialisasi"):
        d.prepare_dst()  # without this fence, this line would run a real database
    assert not Path(d.dst_datadir).exists()


def test_failed_preparation_stops_the_temporary_server_and_can_be_repeated(tmp_path, monkeypatch):
    """The orchestrator does not hold the target yet when prepare_dst fails, so it does not clean it up: the temporary server keeps running and its data folder
    gets every following attempt refused ("already exists and is not an empty cluster")."""
    d, rec = drv("mariadb", tmp_path, monkeypatch, "11.8")
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin/mariadbd").touch()
    monkeypatch.setattr(dbver, "bindir", lambda e, v=None: str(tmp_path / "bin") + "/")
    d.dst_datadir = str(tmp_path / "mariadb-12.3")
    stopped = []
    monkeypatch.setattr(sw, "destroy_temp", lambda i: stopped.append(i.datadir))
    monkeypatch.setattr(sw, "stop", lambda i: None)

    def init(i):
        Path(i.datadir).mkdir()
        raise sw.SwitchError("server tujuan tidak siap")

    monkeypatch.setattr(sw, "init_start", init)
    with pytest.raises(sw.SwitchError, match="tidak siap"):
        d.prepare_dst()
    assert stopped == [d.dst_datadir] and not Path(d.dst_datadir).exists() and Path(d.dst_datadir + ".failed-T").is_dir()
    with pytest.raises(sw.SwitchError, match="tidak siap"):
        d.prepare_dst()
