"""Cutover for a switch between major database versions: freeze writes, migrate, verify, swap the service, automatic rollback.

The orchestration (switch) does not know how services work: everything that touches a service is in the Driver. That way the order and the rollback can be
proven with a fake driver (unit tests) and a sandbox driver (real binaries, temporary ports) without touching a live service. The real driver
(brew/launchd) is in dbcutdrv.py.

Order and guarantees:
  1. preflight (changes nothing)
  2. prepare the target in its final location + start it on a temporary port (the source still serves in full)
  3. freeze writes on the source  -- from this point on applications can only read
  4. migrate + verify (row count of every table, users). Failed -> lift the freeze, discard the target, the source is intact
  5. stop the source, activate the target on the live port, verify again on the live port
  6. success -> record the active version. Failed in step 5 -> stop the target, start the source, lift the freeze (rollback)
The source data is NEVER deleted: a manual rollback is always possible.
"""

import os
import time
from pathlib import Path

from labcli import dbswitch as sw
from labcli import dbver


class Driver:
    """Interface. All methods raise sw.SwitchError on failure."""

    def src(self):
        """The source Inst (live)."""
        raise NotImplementedError

    def prepare_dst(self):
        """Create and start the target in its final location on a temporary port. Returns the target Inst."""
        raise NotImplementedError

    def freeze(self):
        raise NotImplementedError

    def unfreeze(self):
        raise NotImplementedError

    def stop_src(self):
        raise NotImplementedError

    def activate_dst(self):
        """Stop the temporary target and start it on the live port. Returns the target Inst that serves on the live port."""
        raise NotImplementedError

    def restart_src(self):
        raise NotImplementedError

    def discard_dst(self):
        """Discard a target that was not activated (the temporary instance + the new datadir created here)."""
        raise NotImplementedError

    def commit(self):
        """What must still happen after a success (e.g. clear the freeze marker on the source)."""


def step(log, msg):
    log(msg)


def switch(drv, target, workdir, log=print, settle=0):
    """Run the cutover. Returns a dict with the result; raises SwitchError on failure (the source is already restored then).

    A closed terminal, a panel that stops and repeated Ctrl+C must not leave a database frozen or down (see sw.unbroken, sw.quiet)."""
    with sw.unbroken():
        return _switch(drv, target, workdir, sw.quiet(log), settle)


def _switch(drv, target, workdir, log, settle):
    src = drv.src()
    eng = src.eng
    t0 = time.time()
    frozen = stopped = False
    dst = None
    try:
        step(log, f"[1/5] menyiapkan {dbver.label(eng, target)} di port sementara (sumber tetap melayani)")
        dst = drv.prepare_dst()
        step(log, "[2/5] membekukan tulis di sumber (aplikasi hanya bisa membaca)")
        frozen = True  # set BEFORE the step: a step that fails halfway can leave half of its effect behind
        drv.freeze()
        step(log, "[3/5] menyalin dan memverifikasi data")
        before = sw.migrate(src, dst, workdir)
        problems = sw.diff(before, sw.fingerprint(dst))
        if problems:
            raise sw.SwitchError("verifikasi gagal, tidak ada yang diubah: " + "; ".join(problems[:3]))
        step(log, f"      cocok: {len(before['databases'])} database, {sum(len(t) for t in before['databases'].values())} tabel")
        step(log, "[4/5] menukar layanan (sumber dimatikan, tujuan dinyalakan di port live)")
        stopped = True
        drv.stop_src()
        live = drv.activate_dst()
        time.sleep(settle)
        step(log, "[5/5] verifikasi ulang di port live")
        after = sw.fingerprint(live)
        problems = sw.diff(before, after)
        if problems:
            raise sw.SwitchError("verifikasi di port live gagal: " + "; ".join(problems[:3]))
        drv.commit()  # before the version is recorded: when commit fails, the recovery runs and the record does not change
        dbver.save(eng, target)
        return {
            "ok": True,
            "engine": eng,
            "from": src.ver,
            "to": target,
            "seconds": round(time.time() - t0, 1),
            "databases": len(before["databases"]),
            "tables": sum(len(t) for t in before["databases"].values()),
            "users": len(before["users"]),
        }
    except BaseException as e:  # including Ctrl+C: the service must not be left frozen
        sw.no_interrupts()
        why = str(e) or "dihentikan"
        log(f"GAGAL: {why}. Memulihkan...")
        errs = []
        with sw.time_box(None):  # even when the total time limit has run out, the recovery must finish
            for name, fn, cond in (
                ("matikan tujuan", drv.discard_dst, dst is not None),
                ("nyalakan sumber", drv.restart_src, stopped),
                ("cairkan beku", drv.unfreeze, frozen),
            ):
                if cond:
                    try:
                        fn()
                    except Exception as e2:  # the recovery must go on to the next step even when one step fails
                        errs.append(f"{name}: {e2}")
        if errs:
            log("PERHATIAN pemulihan tidak sempurna: " + "; ".join(errs))
        raise sw.SwitchError(why + (" | pemulihan: " + "; ".join(errs) + f". Jalankan: macpanel db recover {eng} --yes" if errs else " | sumber dipulihkan")) from e


def freeze_inst(s):
    """Freeze writes for ordinary users (applications). MySQL/MariaDB: SET GLOBAL (not persistent; a restart lifts it automatically).
    PostgreSQL: ALTER SYSTEM (stored in postgresql.auto.conf; strip_pg_freeze cleans it up after the source was stopped)."""
    if s.eng == "pgsql":
        sw.pg_cli(s, "ALTER SYSTEM SET default_transaction_read_only = on; SELECT pg_reload_conf();")
    elif s.eng == "mysql":
        sw.my_cli(s, "SET GLOBAL read_only=1; SET GLOBAL super_read_only=1;")
    else:
        sw.my_cli(s, "SET GLOBAL read_only=1;")


def unfreeze_inst(s):
    if s.eng == "pgsql":
        sw.pg_cli(s, "ALTER SYSTEM RESET default_transaction_read_only; SELECT pg_reload_conf();")
    elif s.eng == "mysql":
        sw.my_cli(s, "SET GLOBAL super_read_only=0; SET GLOBAL read_only=0;")
    else:
        sw.my_cli(s, "SET GLOBAL read_only=0;")


# ------------------------------------------------------------------ sandbox driver (real binaries, temporary ports)


class SandboxDriver(Driver):
    """Source = a temporary instance (old version), target = a temporary instance (new version). 'Live port' = the port of the source."""

    def __init__(self, src_inst, dst_ver):
        self._src = src_inst
        self.dst_ver = dst_ver
        self.dst = None
        self.calls = []

    def src(self):
        return self._src

    def prepare_dst(self):
        self.calls.append("prepare")
        self.dst = sw.new_temp(self._src.eng, self.dst_ver)
        sw.init_start(self.dst)
        return self.dst

    def freeze(self):
        self.calls.append("freeze")
        freeze_inst(self._src)

    def unfreeze(self):
        self.calls.append("unfreeze")
        unfreeze_inst(self._src)

    def stop_src(self):
        self.calls.append("stop_src")
        sw.stop(self._src)

    def activate_dst(self):
        """Move the target to the port of the source: stop it on the temporary port, start it again on the live port."""
        self.calls.append("activate")
        d = self.dst
        assert d is not None
        sw.stop(d)
        d.port = self._src.port
        d.started = False
        _restart(d)
        return d

    def restart_src(self):
        self.calls.append("restart_src")
        _restart(self._src)

    def discard_dst(self):
        self.calls.append("discard")
        if self.dst:
            sw.destroy_temp(self.dst)
            self.dst = None


def _restart(i):
    """Start an instance again whose datadir already exists (no initialization)."""
    if i.eng == "pgsql":
        sw.sh([i.bin + "pg_ctl", "-D", i.datadir, "-l", i.log, "-w", "-t", "60", "-o", f"-p {i.port} -c listen_addresses=127.0.0.1 -c unix_socket_directories={i.run}", "start"])
        i.started = True
        return
    import subprocess

    base = i.bin.rsplit("/bin/", 1)[0]
    srv = [
        i.bin + ("mysqld" if i.eng == "mysql" else "mariadbd"),
        "--no-defaults",
        f"--datadir={i.datadir}",
        f"--basedir={base}",
        f"--port={i.port}",
        "--bind-address=127.0.0.1",
        f"--socket={i.sock}",
        f"--pid-file={i.run}/p.pid",
        "--skip-name-resolve",
    ]
    if i.eng == "mysql":
        srv.append("--mysqlx=OFF")
    logf = open(i.log, "ab")
    i.extra["proc"] = subprocess.Popen(srv, stdout=logf, stderr=logf, stdin=subprocess.DEVNULL, start_new_session=True)
    i.started = True
    for _ in range(120):
        r = sw.sh([i.bin + ("mariadb" if i.eng == "mariadb" else "mysql"), "-h127.0.0.1", f"-P{i.port}", "-uroot", "-N", "-e", "SELECT 1"], {"MYSQL_PWD": i.rootpw}, check=False)
        if r.returncode == 0:
            return
        time.sleep(1)
    raise sw.SwitchError("server tidak siap setelah dinyalakan ulang")


def strip_pg_freeze(datadir):
    """Remove the freeze lines from postgresql.auto.conf so that the old data can be started normally later."""
    p = Path(datadir) / "postgresql.auto.conf"
    try:
        lines = p.read_text().splitlines()
    except OSError:
        return False
    keep = [ln for ln in lines if not ln.strip().startswith("default_transaction_read_only")]
    if keep != lines:
        tmp = p.with_suffix(".tmp")
        tmp.write_text("\n".join(keep) + "\n")
        os.chmod(tmp, 0o600)
        os.replace(tmp, p)
        return True
    return False
