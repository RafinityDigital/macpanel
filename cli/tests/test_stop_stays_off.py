"""Stop means it stays off, also after the Mac restarts, until Start. launchd and `brew services` are faked together with the state that survives a reboot:
the disabled mark, and the plists in LaunchAgents (RunAtLoad)."""

import argparse
import plistlib
import subprocess
from pathlib import Path

import pytest
from labcli import dbcfg, dbcutdrv, dbrecover, dbver, php, pkglock, setup, update
from labcli import dbswitch as sw
from labcli import services as sv

LAUNCHD = [c["id"] for c in sv.CATALOG if c["kind"] == "launchd" and c["ctl"] and c["id"] != "docker"]


class Mac:
    """What launchd remembers: `disabled`. What is lost at a reboot: `loaded`. A disabled label refuses bootstrap, like the real one."""

    def __init__(self, agents):
        self.agents, self.disabled, self.loaded, self.brew, self.calls, self.fail = agents, set(), set(), {}, [], ""

    def sh(self, cmd, **kw):
        cmd = [str(x) for x in cmd]
        self.calls.append(cmd)
        done = lambda rc=0, out="", err="": subprocess.CompletedProcess(cmd, rc, out, err)
        if cmd[0] == sv.BREW and cmd[1:3] == ["services", "list"]:
            if "--json" in cmd:
                return done(0, "[" + ",".join(f'{{"name":"{n}","status":"{s}"}}' for n, s in self.brew.items()) + "]")
            return done(0, "Name Status User File\n" + "".join(f"{n} {s} me x\n" for n, s in self.brew.items()))
        if cmd[0] == sv.BREW and cmd[1] == "services":
            self.brew[cmd[3]] = "none" if cmd[2] == "stop" else "started"
            return done()
        if not cmd[0].endswith("launchctl"):
            return done()
        act, label = cmd[1], Path(cmd[-1]).name.removesuffix(".plist")
        if act == self.fail:
            return done(1, "", "Operation not permitted")
        if act == "print-disabled":
            return done(0, "disabled services = {\n" + "".join(f'\t"{x}" => disabled\n' for x in sorted(self.disabled)) + "}\n")
        if act in ("enable", "disable"):
            (self.disabled.discard if act == "enable" else self.disabled.add)(label)
        elif act == "bootout":
            if label not in self.loaded:
                return done(3, "", "Boot-out failed: 3: No such process")
            self.loaded.discard(label)
        elif act == "bootstrap":
            if label in self.disabled:
                return done(5, "", "Bootstrap failed: 5: Input/output error")
            self.loaded.add(label)
        elif act == "print":
            return done(0 if label in self.loaded else 113)
        return done()

    def reboot(self):
        self.loaded = {p.stem for p in self.agents.glob("*.plist") if p.stem not in self.disabled}

    def runs(self, sid):
        c = sv.BY_ID[sid]
        return self.brew.get(c["name"]) == "started" if c["kind"] == "brew" else c["name"] in self.loaded


@pytest.fixture
def mac(monkeypatch, tmp_path):
    agents = tmp_path / "Library/LaunchAgents"
    agents.mkdir(parents=True)
    m = Mac(agents)
    for mod in (sv, update, setup, dbcfg, php):
        monkeypatch.setattr(mod, "sh", m.sh)
    monkeypatch.setattr(sv, "LAUNCH", agents)
    monkeypatch.setattr(setup, "LAUNCH", agents)
    monkeypatch.setattr(setup, "LOGS", tmp_path / "logs")
    monkeypatch.setattr(sv, "probe", lambda c: m.runs(c["id"]))
    monkeypatch.setattr(sv, "snapshot_one", lambda c: (True,))
    monkeypatch.setattr(sv.time, "sleep", lambda s: None)
    for sid in LAUNCHD:
        (agents / f"{sv.BY_ID[sid]['name']}.plist").write_bytes(plistlib.dumps({"ProgramArguments": ["/bin/ls"]}))
    m.reboot()
    return m


def act(sid, what):
    sv.service(argparse.Namespace(act=what, id=sid, json=False, value=None, n="5"))


@pytest.mark.parametrize("sid", LAUNCHD)
def test_a_stopped_service_stays_off_after_a_reboot_until_it_is_started(mac, sid):
    act(sid, "stop")
    mac.reboot()
    assert not mac.runs(sid), "started by itself after the Mac restarted"
    act(sid, "start")
    assert mac.runs(sid)
    mac.reboot()
    assert mac.runs(sid), "Start must bring back starting at login"


@pytest.mark.parametrize("sid", LAUNCHD)
def test_stopping_a_service_that_is_already_off_also_holds(mac, sid):
    """Stopped by an old version: the job is already unloaded, but the mark to stay off is not there yet."""
    mac.loaded.clear()
    act(sid, "stop")
    mac.reboot()
    assert not mac.runs(sid)


@pytest.mark.parametrize("sid", LAUNCHD)
def test_a_restarted_service_comes_back_after_a_reboot(mac, sid):
    act(sid, "restart")
    mac.reboot()
    assert mac.runs(sid)


def test_the_mark_is_set_before_waiting_for_the_server_to_finish(mac, monkeypatch):
    """MariaDB can take up to a minute to write its remaining data; a power cut during that wait must not make it start again."""
    seen = []
    monkeypatch.setattr(sv, "wait_unloaded", lambda label: seen.append(label in mac.disabled))
    act("mariadb", "stop")
    assert seen == [True]


def test_a_stop_that_does_not_hold_is_not_reported_as_done(mac, capsys):
    mac.fail = "disable"
    with pytest.raises(SystemExit):
        act("mariadb", "stop")
    assert "akan menyala lagi setelah Mac dimulai ulang" in capsys.readouterr().err


def test_a_failed_stop_leaves_the_service_enabled(mac):
    mac.fail = "bootout"
    with pytest.raises(SystemExit):
        act("mariadb", "stop")
    assert not mac.disabled, "the service is still running, so it must still come up after a reboot"


@pytest.mark.parametrize("sid", [*LAUNCHD, "docker", "redis", "postgresql"])
def test_restart_never_starts_what_was_stopped(mac, sid, capsys):
    c = sv.BY_ID[sid]
    mac.brew[c["name"]] = "started"
    if sid == "docker":
        mac.disabled.add(c["name"])  # autostart off, VM off
    else:
        act(sid, "stop")
    capsys.readouterr()
    with pytest.raises(SystemExit):
        act(sid, "restart")
    assert not mac.runs(sid) and f"macpanel service start {sid}" in capsys.readouterr().err


def test_a_service_that_died_on_its_own_can_still_be_restarted(mac):
    mac.brew["redis"] = "error"
    act("redis", "restart")
    assert mac.runs("redis")
    mac.loaded.discard(sv.BY_ID["mariadb"]["name"])  # failed to load, never stopped with Stop
    act("mariadb", "restart")
    assert mac.runs("mariadb")


# ---- pembaruan paket


@pytest.fixture
def router(mac, monkeypatch, tmp_path):
    """9Router (an npm app) with a fake npm and a fake health check."""
    label = sv.BY_ID["9router"]["name"]
    (tmp_path / "MacPanel/server/apps/9router").mkdir(parents=True)
    (tmp_path / "MacPanel/server/apps/9router/package.json").write_text("{}")
    monkeypatch.setattr(update, "HOME", tmp_path)
    monkeypatch.setattr(update, "ROOT", tmp_path / "MacPanel")
    monkeypatch.setattr(update, "OPS", tmp_path / "MacPanel/server")
    monkeypatch.setattr(update, "NPM_DATA", {})
    monkeypatch.setattr(update.uc, "read_npm_outdated", lambda npm, folder: {"9router": {"current": "1.0.0", "latest": "1.0.1"}})
    monkeypatch.setattr(update, "stream", lambda cmd, **k: 0)
    monkeypatch.setattr(update, "_log", lambda s: None)
    mac.healthy, mac.seen = True, []

    def alive(port, wait=45):
        mac.seen.append(label in mac.loaded)
        return mac.healthy and label in mac.loaded

    monkeypatch.setattr(update, "_alive", alive)
    return label


def upgrade():
    update.apply_npm(argparse.Namespace(target="npm:9router", dry_run=False, allow_major=False, yes=True), "9router")


@pytest.mark.parametrize("healthy", [True, False])
def test_an_update_tests_a_stopped_app_and_leaves_it_stopped(mac, router, healthy):
    act("9router", "stop")
    mac.healthy = healthy
    try:
        upgrade()
    except SystemExit:
        assert not healthy
    assert mac.seen[0] is True, "the health check needs the service to run for a moment"
    assert not mac.runs("9router")
    mac.reboot()
    assert not mac.runs("9router")


def test_an_update_cut_off_during_the_health_check_does_not_revive_the_app(mac, router, monkeypatch):
    act("9router", "stop")
    monkeypatch.setattr(update, "_alive", lambda port, wait=45: (_ for _ in ()).throw(KeyboardInterrupt()))
    with pytest.raises(KeyboardInterrupt):
        upgrade()
    mac.reboot()
    assert not mac.runs("9router")


def test_an_update_keeps_a_running_app_running(mac, router):
    upgrade()
    mac.reboot()
    assert mac.runs("9router")


@pytest.mark.parametrize("state,starts", [("none", False), ("started", True)])
def test_splitting_php_series_does_not_start_a_stopped_php(mac, monkeypatch, state, starts):
    mac.brew["php"] = state
    monkeypatch.setattr(php, "stale_series", lambda *a, **k: ["8.5"])
    monkeypatch.setattr(php, "latest_php_series", lambda *a, **k: "8.6")
    monkeypatch.setattr(php, "prepare_fpm", lambda v, etc=None: [])
    monkeypatch.setattr(php, "stream", lambda cmd, **kw: 0)
    monkeypatch.setattr(php.time, "sleep", lambda s: None)
    monkeypatch.setattr(php.Path, "exists", lambda self: True)
    copies = []
    monkeypatch.setattr(php.previewbox, "restart_php", copies.append)
    php.rotate(argparse.Namespace(dry_run=False))
    assert [c[3] for c in mac.calls if c[1:3] == ["services", "restart"]] == (["php@8.5", "php"] if starts else [])
    assert copies == ["8.5", "8.6"], "a test copy has a PHP of its own, which Stop does not turn off"


# ---- settings and switching the database version


def test_saving_settings_of_a_stopped_database_does_not_start_it(mac, monkeypatch, tmp_path, capsys):
    d = tmp_path / "etc"
    (d / "my.cnf.d").mkdir(parents=True)
    (d / "my.cnf").write_text("[mysqld]\n")
    monkeypatch.setattr(dbcfg, "MARIADB_DIR", d)
    monkeypatch.setattr(dbcfg, "MARIADB_FILE", d / "my.cnf.d/20-macpanel.cnf")
    act("mariadb", "stop")
    dbcfg.dbcfg(argparse.Namespace(act="set", engine="mariadb", pairs=["max_connections=200"]))
    assert "max_connections = 200" in (d / "my.cnf.d/20-macpanel.cnf").read_text()
    assert "baru berlaku saat dinyalakan" in capsys.readouterr().out
    mac.reboot()
    assert not mac.runs("mariadb")


def test_moving_a_database_to_a_new_version_leaves_it_enabled(mac, monkeypatch, tmp_path):
    """A version switch from Homebrew MySQL uses a label that may have been stopped with Stop: the target must load and come up again after a reboot."""
    label = dbver.LAUNCHD_LABEL["mysql"]
    mac.disabled.add(label)
    src = sw.Inst("mysql", "8.4", "/opt/homebrew/var/mysql", 3307, "pw", started=True)
    drv = dbcutdrv.make("mysql", "9.7", src_inst=src, sh=lambda cmd, **k: mac.sh(cmd), sleep=lambda s: None, uid=501, home=tmp_path, ts="T", wait_tries=1)
    drv._start_dst_service()
    mac.reboot()
    assert label in mac.loaded and label not in mac.disabled


def test_installing_a_database_starts_it_even_after_a_stop(mac, monkeypatch, tmp_path):
    act("mariadb", "stop")
    setup.start_db("mariadb", "11.8", tmp_path / "data")
    mac.reboot()
    assert mac.runs("mariadb")


@pytest.mark.parametrize("named,starts", [(None, False), ("mariadb", True)])
def test_recover_leaves_a_stopped_database_alone_unless_it_is_named(mac, monkeypatch, capsys, named, starts):
    """`macpanel db recover --yes` checks all three engines. One that was stopped with Stop is not a leftover of a version switch, so it is not started."""
    act("mariadb", "stop")

    class P(dbrecover.Probes):
        def __init__(self, eng):
            self.eng, self.up = eng, eng != "mariadb"

        lock_pid = lambda self: None
        reachable = lambda self: self.up
        frozen = lambda self: False
        switched_off = lambda self: sv.switched_off(sv.BY_ID[dbver.SERVICE_ID[self.eng]])

        def start_service(self):
            started.append(self.eng)
            self.up = True

    started = []
    monkeypatch.setattr(dbrecover, "LiveProbes", P)
    monkeypatch.setattr(pkglock, "PATH", mac.agents / "lock")
    with pytest.raises(SystemExit) as e:
        dbrecover.cmd_recover(argparse.Namespace(engine=named, yes=True))
    assert e.value.code == 0 and started == (["mariadb"] if starts else [])
    assert starts or "macpanel service start mariadb" in capsys.readouterr().out
