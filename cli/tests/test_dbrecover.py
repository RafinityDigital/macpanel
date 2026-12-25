import os
from pathlib import Path

import pytest
from labcli import dbrecover as rc
from labcli import dbswitch as sw
from labcli import dbver


@pytest.fixture(autouse=True)
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("MACPANEL_DB_VERSIONS", str(tmp_path / "v.json"))

    def forbidden(*a, **k):
        raise AssertionError("tes unit tidak boleh menyalakan database sungguhan")

    monkeypatch.setattr(sw, "init_start", forbidden)
    monkeypatch.setattr(sw.subprocess, "Popen", forbidden)


class Fake(rc.Probes):
    def __init__(self, up=True, frozen=False, lock=None, drift=None, left=(), start_ok=True):
        self.up, self._frozen, self.lock, self._drift, self.left, self.start_ok = up, frozen, lock, drift, list(left), start_ok
        self.calls = []

    def lock_pid(self):
        return self.lock

    def clear_lock(self):
        self.calls.append("clear_lock")
        self.lock = None

    def reachable(self):
        return self.up

    def frozen(self):
        return self._frozen and self.up

    def unfreeze(self):
        self.calls.append("unfreeze")
        self._frozen = False

    def pre_start(self):
        self.calls.append("pre_start")

    def start_service(self):
        self.calls.append("start")
        if self.start_ok:
            self.up = True

    def drift(self):
        return self._drift

    def restore_drift(self):
        self.calls.append("restore")
        self._drift = None

    def leftovers(self):
        return self.left


def codes(p):
    return [c for c, _ in rc.diagnose(p)]


DEAD = 2**22 + 12345  # a pid that almost certainly does not exist


def test_healthy_service_has_no_findings_and_recover_does_nothing():
    p = Fake()
    assert codes(p) == [] and rc.recover(p, log=lambda m: None) == [] and p.calls == []


def test_diagnose_never_mutates():
    p = Fake(up=False, frozen=True, lock=DEAD, drift="x")
    assert set(codes(p)) >= {"down", "drift", "lock_stale"}
    assert p.calls == []


def test_frozen_service_is_thawed():
    p = Fake(frozen=True)
    assert codes(p) == ["frozen"]
    assert rc.recover(p, log=lambda m: None) == ["pembekuan tulis dicairkan"] and p.calls == ["unfreeze"] and not p.frozen()


def test_down_service_is_started_after_pre_start():
    p = Fake(up=False)
    acts = rc.recover(p, log=lambda m: None)
    assert p.calls == ["pre_start", "start"] and acts == ["layanan versi aktif dinyalakan"]


def test_down_and_frozen_start_first_then_thaw():
    p = Fake(up=False, frozen=True)
    p._frozen = True
    rc.recover(p, log=lambda m: None)
    assert p.calls[:2] == ["pre_start", "start"] and p.calls[-1] == "unfreeze"


def test_stale_lock_is_cleared_but_a_live_lock_refuses_everything():
    p = Fake(lock=DEAD)
    assert rc.recover(p, log=lambda m: None) == ["kunci basi dibersihkan"] and p.lock is None
    q = Fake(up=False, frozen=True, lock=os.getpid())
    with pytest.raises(sw.SwitchError, match="masih berjalan"):
        rc.recover(q, log=lambda m: None)
    assert q.calls == [], "a version switch that is still running must not be touched"


@pytest.mark.parametrize("pid", [0, -1])
def test_corrupt_lock_content_is_stale_not_alive(pid):
    # os.kill(0, 0) marks the whole process group as alive: pid <= 0 must not count as a running process
    p = Fake(lock=pid)
    assert codes(p) == ["lock_stale"]
    assert rc.recover(p, log=lambda m: None) == ["kunci basi dibersihkan"]


def test_drift_while_service_down_restores_config_before_starting():
    p = Fake(up=False, drift="plist menunjuk mariadb@12.3")
    rc.recover(p, log=lambda m: None)
    assert p.calls.index("restore") < p.calls.index("start")


def test_drift_while_service_is_up_is_never_rolled_back_automatically():
    p = Fake(up=True, drift="plist menunjuk mariadb@12.3")
    with pytest.raises(sw.SwitchError, match="tulis di sana bisa hilang"):
        rc.recover(p, log=lambda m: None)
    assert p.calls == []


def test_service_that_will_not_start_is_reported_not_hidden():
    p = Fake(up=False, start_ok=False)
    with pytest.raises(sw.SwitchError, match="tidak naik"):
        rc.recover(p, log=lambda m: None)


def test_unthawable_freeze_is_reported():
    class Stuck(Fake):
        def unfreeze(self):
            self.calls.append("unfreeze")

    p = Stuck(frozen=True)
    with pytest.raises(sw.SwitchError, match="tidak bisa dicairkan"):
        rc.recover(p, log=lambda m: None)


def test_leftovers_are_only_reported():
    p = Fake(left=["folder sisa: /x/mariadb-12.3.failed-T"])
    assert codes(p) == ["leftover"] and rc.recover(p, log=lambda m: None) == [] and p.calls == []


def test_recover_is_idempotent():
    p = Fake(up=False, frozen=True, lock=DEAD)
    p._frozen = True
    rc.recover(p, log=lambda m: None)
    assert rc.recover(p, log=lambda m: None) == []


# ---- LiveProbes: configuration files in a temporary folder


def make_live(eng, tmp_path):
    from labcli import dbcutdrv as dv

    inst = sw.Inst(eng, dbver.active(eng), str(tmp_path / "data"), 1, "pw")
    return rc.LiveProbes(eng, live=inst, home=tmp_path, lock=tmp_path / "lock", sh=lambda *a, **k: None, var=tmp_path / "var"), dv


def plist_for(formula):
    import plistlib

    return plistlib.dumps(
        {"Label": "com.macminiops.mariadb", "ProgramArguments": [f"/opt/homebrew/opt/{formula}/bin/mariadbd", "--defaults-file=/x", f"--basedir=/opt/homebrew/opt/{formula}"], "WorkingDirectory": "/v"}
    )


def test_mariadb_drift_detected_and_restored_from_the_matching_backup(tmp_path, monkeypatch):
    p, dv = make_live("mariadb", tmp_path)
    la = tmp_path / "Library/LaunchAgents"
    la.mkdir(parents=True)
    pl = la / "com.macminiops.mariadb.plist"
    cnf = tmp_path / "my.cnf"
    cnf.write_text("[mysqld]\ndatadir = /opt/homebrew/var/mariadb-12.3\n")
    monkeypatch.setattr(dv.MariaLive, "cnf_path", cnf)
    old_plist = plist_for("mariadb@11.8")
    pl.write_bytes(plist_for("mariadb@12.3"))
    (la / "com.macminiops.mariadb.plist.bak-A").write_bytes(plist_for("mariadb@10.11"))  # backup that does not match
    (la / "com.macminiops.mariadb.plist.bak-B").write_bytes(old_plist)
    Path(str(cnf) + ".bak-B").write_text("[mysqld]\ndatadir = /opt/homebrew/var/mariadb\n")
    assert "mariadb@12.3" in p.drift()
    p.restore_drift()
    assert pl.read_bytes() == old_plist and "var/mariadb\n" in cnf.read_text()
    assert p.drift() is None


def test_mariadb_restore_refuses_when_no_backup_matches_active_version(tmp_path, monkeypatch):
    p, dv = make_live("mariadb", tmp_path)
    la = tmp_path / "Library/LaunchAgents"
    la.mkdir(parents=True)
    (la / "com.macminiops.mariadb.plist").write_bytes(plist_for("mariadb@12.3"))
    (la / "com.macminiops.mariadb.plist.bak-A").write_bytes(plist_for("mariadb@12.3"))
    with pytest.raises(sw.SwitchError, match="tidak ada cadangan"):
        p.restore_drift()


def test_mysql_orphan_plist_is_moved_aside_never_deleted(tmp_path):
    p, _ = make_live("mysql", tmp_path)
    la = tmp_path / "Library/LaunchAgents"
    la.mkdir(parents=True)
    pl = la / f"{dbver.LAUNCHD_LABEL['mysql']}.plist"
    pl.write_text("x")
    assert "sisa pindah versi" in p.drift()
    p.restore_drift()
    assert not pl.exists() and any(f.name.startswith(pl.name + ".orphan-") for f in la.iterdir())


def test_mysql_plist_is_not_drift_when_service_is_launchd(tmp_path):
    dbver.save_service("mysql", "launchd")
    p, _ = make_live("mysql", tmp_path)
    la = tmp_path / "Library/LaunchAgents"
    la.mkdir(parents=True)
    (la / f"{dbver.LAUNCHD_LABEL['mysql']}.plist").write_text("x")
    assert p.drift() is None


def test_live_lock_states(tmp_path):
    p, _ = make_live("pgsql", tmp_path)
    assert p.lock_pid() is None
    (tmp_path / "lock").write_text("123")
    assert p.lock_pid() == 123
    (tmp_path / "lock").write_text("sampah")
    assert p.lock_pid() == 0
    p.clear_lock()
    assert not (tmp_path / "lock").exists()


def test_leftovers_listed_but_active_datadir_is_not(tmp_path):
    p, _ = make_live("mariadb", tmp_path)
    v = tmp_path / "var"
    for n in ("mariadb-12.3.failed-T", "postgresql@18.fresh-T", "mariadb"):
        (v / n).mkdir(parents=True)
    out = " ".join(p.leftovers())
    assert "mariadb-12.3.failed-T" in out and "postgresql@18.fresh-T" in out and "/mariadb " not in out + " "


def test_pg_freeze_in_file_is_stripped_before_start(tmp_path, monkeypatch):
    p, _ = make_live("pgsql", tmp_path)
    d = Path(p.live.datadir)
    d.mkdir()
    (d / "postgresql.auto.conf").write_text("default_transaction_read_only = 'on'\nmax_connections = '50'\n")
    p.pre_start()
    assert (d / "postgresql.auto.conf").read_text() == "max_connections = '50'\n"
