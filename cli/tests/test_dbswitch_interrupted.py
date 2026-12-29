"""An interrupted major version switch: closed output, signals, and a process that dies at every step, then `macpanel db recover` and another attempt.

The fake machine (`World`) models the real one: brew services, launchd reading the plist when it is loaded, the live port, data folders, the write freeze
(kept in a file on PostgreSQL, gone after a restart on MySQL/MariaDB), a temporary server left behind, and a reboot. No database binary is run.
"""

import os
import plistlib
import re
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from labcli import dbcut, dbver
from labcli import dbcutdrv as dv
from labcli import dbrecover as rc
from labcli import dbswitch as sw
from test_dbcut import DBS, Fake

DEAD = 2**22 + 12345


class Killed(BaseException):
    """SIGKILL or a power cut: after this, not a single action may have any effect."""


class World:
    def __init__(self, tmp, monkeypatch, eng, src, dst, kind=None):
        self.eng, self.src_ver, self.dst_ver, self.var, self.home = eng, src, dst, tmp / "var", tmp
        self.kill_at, self.dead, self.steps = None, False, []
        self.running = {}  # service key (brew formula or launchd label) -> (version, data folder)
        self.registered = {}  # services that launchd starts again after a reboot
        self.temp = None  # data folder of the temporary server that is running
        self.frozen_mem = False
        self.agents = tmp / "Library/LaunchAgents"
        self.agents.mkdir(parents=True)
        self.lock = tmp / "db-switch.lock"
        self.cnf = tmp / "my.cnf"
        self.scratch = tmp / "T"
        self.scratch.mkdir()
        monkeypatch.setattr(tempfile, "tempdir", str(self.scratch))
        monkeypatch.setenv("MACPANEL_DB_VERSIONS", str(tmp / "v.json"))
        monkeypatch.setattr(dbver, "VAR", str(self.var))
        monkeypatch.setattr(dbver, "BREW_OPT", str(tmp / "opt"))
        monkeypatch.setattr(dv, "PREFIX", tmp)
        monkeypatch.setattr(dv.MariaLive, "cnf_path", self.cnf)
        monkeypatch.setattr(dv, "LOCK", self.lock)
        dbver.save(eng, src)
        if kind:
            dbver.save_service(eng, kind)
        self.kind = dbver.service_kind(eng)
        for v in (src, dst):
            b = tmp / "opt" / dbver.formula(eng, v) / "bin"
            b.mkdir(parents=True)
            for n in ("initdb", "mysqld", "mariadbd"):
                (b / n).touch()
            (tmp / "share" / dbver.formula(eng, v)).mkdir(parents=True)
        # initial state: the old version is serving
        self.data = self.var / (f"postgresql@{src}" if eng == "pgsql" else eng if self.kind == dbver.SERVICE_DEFAULT[eng] else f"{eng}-{src}")
        self.mkdata(self.data, src, user=True)
        self.label = dbver.LAUNCHD_LABEL.get(eng)
        self.plist = self.agents / f"{self.label}.plist"
        if self.kind == "launchd":
            base = f"{dbver.BREW_OPT}/{dbver.formula(eng, src)}"
            if eng == "mariadb":
                self.plist.write_bytes(
                    plistlib.dumps({"Label": self.label, "ProgramArguments": [f"{base}/bin/mariadbd", f"--defaults-file={self.cnf}", f"--basedir={base}"], "WorkingDirectory": str(self.data)})
                )
                self.cnf.write_text(f"[mysqld]\ndatadir = {self.data}\n")
            else:
                self.plist.write_bytes(dv.mysql_plist(self.label, dbver.formula(eng, src), self.data, "/log"))
            self.running[self.label] = self.registered[self.label] = (src, str(self.data))
        else:
            self.brew("start", dbver.formula(eng, src))
        for name in ("migrate", "init_start", "stop", "fingerprint", "pg_cli", "my_cli"):
            monkeypatch.setattr(sw, name, getattr(self, name))
        monkeypatch.setattr(sw, "stop_orphan", self.stop_orphan)
        monkeypatch.setattr(sw, "live_inst", lambda e: self.inst(dbver.active(e)))
        real = dv.LiveDriver._restore_files
        monkeypatch.setattr(dv.LiveDriver, "_restore_files", lambda d: (self.alive(), real(d)))
        for name in ("save", "save_service"):
            monkeypatch.setattr(dbver, name, self.guard(name, getattr(dbver, name)))

    def mkdata(self, d, ver, user):
        (d / "base/1").mkdir(parents=True)
        if user:
            (d / "base/16384").mkdir()
        (d / "PG_VERSION").write_text(ver)
        (d / "isi.txt").write_text(f"data versi {ver}")

    # ---- dying
    def alive(self):
        if self.dead:
            raise Killed

    def step(self, name):
        """The point of death is right AFTER step `name` has finished."""
        self.steps.append(name)
        if self.kill_at == name:
            self.dead = True
            raise Killed

    def guard(self, name, fn):
        def run(*a, **k):
            self.alive()
            fn(*a, **k)
            if a[0] == self.eng and not getattr(self, "setup_done", True):
                self.step(name)

        return run

    # ---- server
    def serving(self):
        return next(iter(self.running.values()), None)

    def frozen_file(self, d):
        f = Path(d) / "postgresql.auto.conf"
        return f.exists() and "default_transaction_read_only" in f.read_text()

    def cli(self, i, sql):
        self.alive()
        ok = lambda out="": SimpleNamespace(returncode=0, stdout=out + "\n", stderr="")
        live = self.serving()
        if i.port != sw.LIVE_PORT[self.eng] or not live:
            return SimpleNamespace(returncode=2, stdout="", stderr="connection refused")
        ver, data = live
        froz = self.frozen_file(data) if self.eng == "pgsql" else self.frozen_mem
        if "server_version_num" in sql:
            return ok(f"{ver}0004")
        if "VERSION()" in sql.upper():
            return ok(f"{ver}.1" + ("-MariaDB" if self.eng == "mariadb" else ""))
        if "SHOW default_transaction_read_only" in sql:
            return ok("on" if froz else "off")
        if "@@global.read_only" in sql:
            return ok("1" if froz else "0")
        if "read_only" in sql:
            on = "= on" in sql or "read_only=1" in sql
            if self.eng == "pgsql":
                (Path(data) / "postgresql.auto.conf").write_text("default_transaction_read_only = 'on'\n" if on else "")
            else:
                self.frozen_mem = on
            if on:
                self.step("freeze")
        return ok("1")

    def pg_cli(self, i, sql, db="postgres", check=True, extra=()):
        return self.cli(i, sql)

    def my_cli(self, i, sql, extra=(), check=True):
        return self.cli(i, sql)

    def init_start(self, i):
        self.alive()
        self.mkdata(Path(i.datadir), i.ver, user=False)
        if self.eng == "pgsql":
            (Path(i.datadir) / "postmaster.pid").write_text(str(DEAD))
        self.temp, i.started = i.datadir, True
        self.step("prepare")

    def stop(self, i):
        self.alive()
        if self.temp == i.datadir:
            (Path(i.datadir) / "postmaster.pid").unlink(missing_ok=True)
            self.temp = None
        i.started = False

    def stop_orphan(self, eng, ver, datadir):
        self.stop(sw.Inst(eng, ver, str(datadir), 0, ""))
        return True

    def migrate(self, s, d, w):
        self.alive()
        (Path(d.datadir) / "base/16384").mkdir()
        self.step("migrate")
        return DBS

    def fingerprint(self, i):
        self.alive()
        if i.port == sw.LIVE_PORT[self.eng]:
            self.step("verify")
        return DBS

    # ---- services
    def brew(self, act, formula):
        ver = formula.split("@")[1]
        self.running.pop(formula, None)
        self.registered.pop(formula, None)
        self.frozen_mem = False
        if act == "start":
            self.running[formula] = self.registered[formula] = (ver, str(self.var / formula if self.eng == "pgsql" else self.var / "mysql"))

    def load(self, plist):
        d = plistlib.loads(Path(plist).read_bytes())
        ver = re.search(r"@([0-9.]+)/", d["ProgramArguments"][0]).group(1)
        data = d["WorkingDirectory"]
        if not Path(data).exists():
            return
        self.running[d["Label"]] = (ver, data)
        self.frozen_mem = False

    def sh(self, cmd, env=None, inp=None, check=True, timeout=900):
        self.alive()
        cmd = [str(c) for c in cmd]
        r = SimpleNamespace(returncode=0, stdout="", stderr="")
        if cmd[0] == dv.BREW and cmd[1] == "services":
            old = cmd[3].endswith("@" + self.src_ver)
            self.brew(cmd[2], cmd[3])
            self.step({("stop", True): "stop_src", ("start", False): "activate"}.get((cmd[2], old), "-"))
        elif cmd[0] == dv.LAUNCHCTL:
            if cmd[1] == "bootout":
                first = self.label in self.running and self.running[self.label][0] == self.src_ver
                self.running.pop(cmd[2].split("/")[-1], None)
                self.step("stop_src" if first else "-")
            elif cmd[1] == "bootstrap":
                self.step("config")
                self.load(cmd[3])
                self.step("activate")
            elif cmd[1] == "print":
                r.returncode = 0 if cmd[2].split("/")[-1] in self.running else 113
        return r

    def reboot(self):
        self.running, self.frozen_mem = {}, False
        self.temp = None  # the temporary server does not come back; its postmaster.pid is left behind
        for k, v in self.registered.items():
            if "@" in k:
                self.running[k] = v
        if self.plist.exists():
            self.load(self.plist)

    # ---- alur
    def driver(self):
        d = dv.make(self.eng, self.dst_ver, src_inst=self.inst(self.src_ver), sh=self.sh, sleep=lambda s: None, uid=501, home=self.home, ts=f"T{len(self.steps)}", wait_tries=2)
        return d

    def inst(self, ver):
        return sw.Inst(self.eng, ver, str(self.data), sw.LIVE_PORT[self.eng], "pw")

    def switch(self, kill_at=None):
        self.kill_at, self.dead, self.setup_done = kill_at, False, False
        self.lock.write_text(str(DEAD if kill_at else os.getpid()))
        try:
            dbcut.switch(self.driver(), self.dst_ver, self.home / "work", log=lambda m: None)
        except (Killed, sw.SwitchError):
            if not self.dead:
                raise
        else:
            assert not kill_at, f"titik {kill_at} tidak pernah tercapai: {self.steps}"
            self.lock.unlink()
        self.dead, self.setup_done = False, True

    def probes(self):
        p = rc.LiveProbes(self.eng, live=self.inst(dbver.active(self.eng)), home=self.home, lock=self.lock, sh=self.sh, var=self.var)
        p.drv.sleep, p.drv.tries, p.drv.uid = lambda s: None, 2, 501
        return p

    def finish(self, target):
        return dv.finish(self.eng, target)

    def recover(self):
        self.kill_at = None
        return rc.recover(self.probes(), log=lambda m: None)


CASES = {
    "pgsql": ("pgsql", "17", "18", None),
    "mariadb": ("mariadb", "11.8", "12.3", None),
    "mysql": ("mysql", "8.4", "9.0", None),  # brew -> launchd
    "mysql-2": ("mysql", "9.0", "9.4", "launchd"),  # second switch: already on launchd
}


@pytest.fixture(params=CASES)
def world(request, tmp_path, monkeypatch):
    return World(tmp_path, monkeypatch, *CASES[request.param])


def test_the_model_switches_cleanly(world):
    world.switch()
    assert world.serving()[0] == world.dst_ver == dbver.active(world.eng) and not world.lock.exists()
    assert (world.data / "isi.txt").read_text() == f"data versi {world.src_ver}", "the old data must not be deleted"
    assert list(world.scratch.iterdir()) == [], "the working folder of the temporary server was left behind"


def test_finishing_needs_the_target_to_be_the_one_serving(world):
    assert world.finish(world.dst_ver) is False and dbver.active(world.eng) == world.src_ver


POINTS = ["prepare", "freeze", "migrate", "stop_src", "config", "activate", "verify", "save_service", "save"]


@pytest.mark.parametrize("reboot", [False, True], ids=["dead-process", "reboot"])
@pytest.mark.parametrize("point", POINTS)
def test_killed_at_every_step_then_recovered_then_retried(world, point, reboot):
    """After `macpanel db recover --yes`: the version recorded as active serves and can be written to, OR the recovery refuses and names the version that is
    serving. Never "recovered" while another version is the one serving. Another attempt must not be blocked by leftovers of the first one."""
    if point == "config" and world.eng == "pgsql" or point == "save_service" and world.eng != "mysql":
        pytest.skip("this step does not exist for this engine")
    world.switch(kill_at=point)
    if reboot:
        world.reboot()
    found = {c for c, _ in rc.diagnose(world.probes())}
    if point == "save":  # everything is done, only the lock is left
        assert world.recover() and world.serving()[0] == world.dst_ver == dbver.active(world.eng)
        return
    if world.serving() and world.serving()[0] == world.dst_ver:
        assert "drift" in found, f"versi {world.dst_ver} melayani tetapi yang tercatat {dbver.active(world.eng)}, dan diagnosisnya: {found}"
        with pytest.raises(sw.SwitchError, match=re.escape(world.dst_ver)):
            world.recover()
        assert world.finish(world.dst_ver) is True, "running the version switch again to the version that already serves must complete it"
        assert dbver.active(world.eng) == world.dst_ver and dbver.service_kind("mysql") == ("launchd" if world.eng == "mysql" else "brew")
        assert world.recover() == ["kunci basi dibersihkan"] and rc.diagnose(world.probes()) == []
        return
    world.recover()
    p = world.probes()
    assert world.serving() == (world.src_ver, str(world.data)), f"yang melayani: {world.serving()}"
    assert not p.frozen() and not world.lock.exists()
    assert (world.data / "isi.txt").read_text() == f"data versi {world.src_ver}"
    world.switch()  # another attempt
    assert world.serving()[0] == world.dst_ver == dbver.active(world.eng)


# ---------------------------------------------------------------- closed output and signals


STEPS = ["prepare", "freeze", "stop_src", "activate"]


@pytest.fixture
def plain(tmp_path, monkeypatch):
    monkeypatch.setenv("MACPANEL_DB_VERSIONS", str(tmp_path / "v.json"))
    monkeypatch.setattr(sw, "migrate", lambda s, d, w: DBS)
    monkeypatch.setattr(sw, "fingerprint", lambda i: DBS)
    return tmp_path


@pytest.mark.parametrize("fail", [None, *STEPS])
@pytest.mark.parametrize("nth", range(1, 7))
def test_a_closed_output_never_skips_the_rollback(plain, fail, nth):
    """The panel stops or Terminal is closed halfway: the output pipe is closed and every print raises BrokenPipeError. The first line of the recovery block is
    a print, so the database used to be left frozen or stopped."""
    n = []

    def log(m):
        n.append(m)
        if len(n) >= nth:
            raise BrokenPipeError(32, "Broken pipe")

    d = Fake(fail=fail)
    try:
        dbcut.switch(d, "18", plain / "w", log=log)
    except Exception:  # noqa: BLE001 - what counts is the state it ends in
        pass
    if dbver.active("pgsql") == "18":
        assert d.calls[-1] == "commit"
    elif "freeze" in d.calls:
        assert d.calls[-1] == "unfreeze", d.calls
        assert "stop_src" not in d.calls or "restart_src" in d.calls, d.calls


SIGNAL_SCRIPT = """
import os, signal, sys, time
signal.signal(signal.SIGINT, signal.default_int_handler)  # pytest di latar mewariskan SIGINT yang diabaikan
sys.path[:0] = [{cli!r}, {tests!r}]
from labcli import dbcut, dbswitch as sw
from test_dbcut import DBS, Fake
out = open({log!r}, "a", buffering=1)
sw.migrate = lambda s, d, w: DBS
sw.fingerprint = lambda i: DBS
class Slow(Fake):
    def _do(self, name):
        out.write(name + "\\n")
        super()._do(name)
        if name in ("stop_src", "discard", "restart_src", "unfreeze"):
            time.sleep(0.6)
try:
    dbcut.switch(Slow(), "18", {work!r}, log=lambda m: print(m, flush=True))
except sw.SwitchError as e:
    out.write("SwitchError\\n")
else:
    out.write("selesai\\n")
"""


@pytest.mark.parametrize(
    ("sigs", "want"),
    [
        ([signal.SIGHUP], "selesai"),  # Terminal closed or ssh dropped: the version switch goes on until it is finished
        ([signal.SIGTERM], "SwitchError"),  # asked to stop: go back to the old version first
        ([signal.SIGINT], "SwitchError"),
        ([signal.SIGINT, signal.SIGINT, signal.SIGINT], "SwitchError"),  # Ctrl+C pressed again while the recovery is running
        ([signal.SIGTERM, signal.SIGINT, signal.SIGHUP], "SwitchError"),
    ],
    ids=["hup", "term", "int", "int-berulang", "campur"],
)
def test_signals_never_leave_the_database_down(tmp_path, sigs, want):
    here = Path(__file__).resolve().parent
    log = tmp_path / "log"
    log.touch()
    src = SIGNAL_SCRIPT.format(cli=str(here.parent), tests=str(here), log=str(log), work=str(tmp_path / "w"))
    p = subprocess.Popen([sys.executable, "-c", src], env={**os.environ, "MACPANEL_DB_VERSIONS": str(tmp_path / "v.json"), "HOME": str(tmp_path)}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        end = time.time() + 20
        while "stop_src" not in log.read_text() and time.time() < end:
            time.sleep(0.02)
        for s in sigs:
            time.sleep(0.25)
            p.send_signal(s)
        p.wait(20)
    finally:
        p.kill()
    got = log.read_text().split()
    assert got[-1:] == [want], got
    if want != "selesai":
        assert got[-4:-1] == ["discard", "restart_src", "unfreeze"], got


# ---------------------------------------------------------------- lock


def test_a_lock_whose_pid_now_belongs_to_another_program_is_stale(tmp_path, monkeypatch):
    """After a reboot pid numbers are reused. Before: "a version switch is still running", so `recover` refused to work and another attempt was refused."""
    w = World(tmp_path, monkeypatch, *CASES["mariadb"])
    other = subprocess.Popen(["/bin/sleep", "60"])
    try:
        w.lock.write_text(str(other.pid))
        old = time.time() - 3600
        os.utime(w.lock, (old, old))
        assert [c for c, _ in rc.diagnose(w.probes())] == ["lock_stale"]
        assert dv.take_lock(w.lock) == w.lock
    finally:
        other.kill()
        other.wait()


def test_a_running_switch_still_holds_its_lock(tmp_path):
    lock = dv.take_lock(tmp_path / "lock")
    with pytest.raises(sw.SwitchError, match="sedang berjalan"):
        dv.take_lock(lock)
