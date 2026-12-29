"""Driver for the REAL services of `macpanel db switch`: brew services (PostgreSQL, old MySQL) and launchd (MariaDB, new MySQL).

HONEST WARNING: the orchestration (dbcut.switch), freeze, migration and rollback were tested with real binaries in a sandbox. This module touches the
`brew services` and `launchctl` of live services; the order of the commands and the editing of files were tested with fakes and with copies of the
configuration files, but it has NEVER YET been run on a live service.

Rules that hold here:
  - source data is never deleted; a target that failed is moved to `<datadir>.failed-<time>`, not deleted;
  - configuration files are backed up as `.bak-<time>` before a change and put back on a rollback;
  - passwords only go through Inst (memory) and are never printed or written to process arguments.
"""

import os
import plistlib
import re
import shutil
import subprocess
import time
from pathlib import Path

from labcli import dbcut, dbver, launchd, pkglock
from labcli import dbswitch as sw

BREW = "/opt/homebrew/bin/brew"
LAUNCHCTL = "/bin/launchctl"
PREFIX = Path("/opt/homebrew")
FRESH_PG_DIRS = {"1", "4", "5"}  # the template databases that initdb creates


# ------------------------------------------------------------------ pure functions (tested on copies of the files)


def rewrite_mariadb_plist(data, src_formula, dst_formula, dst_datadir):
    """Replace the binary, basedir and working folder in the MariaDB plist. data = content of the plist (bytes). Returns the new bytes."""
    d = plistlib.loads(data)
    args = list(d.get("ProgramArguments", []))
    if len(args) < 3 or src_formula not in args[0]:
        raise sw.SwitchError("plist MariaDB tidak berbentuk yang dikenal; tidak diubah")
    args[0] = args[0].replace(src_formula, dst_formula)
    args = [a.replace(src_formula, dst_formula) if a.startswith("--basedir=") else a for a in args]
    d["ProgramArguments"] = args
    d["WorkingDirectory"] = str(dst_datadir)
    return plistlib.dumps(d)


def rewrite_cnf_datadir(text, new_dir):
    """Replace the line `datadir = ...` in my.cnf. Fails unless there is exactly one such line."""
    lines = text.splitlines()
    idx = [i for i, ln in enumerate(lines) if re.match(r"^\s*datadir\s*=", ln)]
    if len(idx) != 1:
        raise sw.SwitchError("my.cnf: harus ada tepat satu baris datadir; tidak diubah")
    lines[idx[0]] = f"datadir = {new_dir}"
    return "\n".join(lines) + ("\n" if text.endswith("\n") else "")


def mysql_plist(label, formula, datadir, log):
    """The launchd plist for MySQL after a version switch. The configuration (port 3307, socket) still comes from /opt/homebrew/etc/my.cnf(.d)."""
    base = f"{dbver.BREW_OPT}/{formula}"
    return plistlib.dumps(
        {
            "Label": label,
            "ProgramArguments": [f"{base}/bin/mysqld", f"--basedir={base}", f"--datadir={datadir}"],
            "RunAtLoad": True,
            "KeepAlive": True,
            # No ProcessType=Background: database queries would get a low priority too if it were set to Background.
            "ThrottleInterval": 30,
            "Umask": 63,
            "WorkingDirectory": str(datadir),
            "StandardOutPath": str(log),
            "StandardErrorPath": str(log),
        }
    )


def fresh_pg_cluster(path):
    """True when the folder is the empty default PostgreSQL cluster (made by `brew postinstall`): safe to move aside."""
    p = Path(path)
    if (p / "postmaster.pid").exists() or not (p / "PG_VERSION").exists():
        return False
    base = p / "base"
    return base.is_dir() and {x.name for x in base.iterdir()} <= FRESH_PG_DIRS


def aside(path, ts, tag="failed"):
    """Move a folder aside (do not delete it). Returns the new path, or None when it does not exist."""
    p = Path(path)
    if not p.exists():
        return None
    new = Path(f"{p}.{tag}-{ts}")
    p.rename(new)
    return new


# ------------------------------------------------------------------ driver


class LiveDriver(dbcut.Driver):
    def __init__(self, eng, dst_ver, src_inst=None, sh=sw.sh, sleep=time.sleep, uid=None, home=None, ts=None, wait_tries=60):
        self.eng, self.dst_ver = eng, dst_ver
        self._src = src_inst or sw.live_inst(eng)
        self.sh, self.sleep = sh, sleep
        self.uid = uid if uid is not None else os.getuid()
        self.home = Path(home) if home else Path.home()
        self.ts = ts or time.strftime("%Y%m%d-%H%M%S")
        self.tries = wait_tries
        self.dst = None
        self.activated = False
        self.moved = None  # the empty default cluster that was moved aside while preparing the target
        self.baks = {}
        self.kind = dbver.service_kind(eng)  # how the source was run BEFORE commit() records the new way
        self.src_formula = dbver.formula(eng, self._src.ver)
        self.dst_formula = dbver.formula(eng, dst_ver)
        self.dst_datadir = dbver.datadir(eng, dst_ver) if eng == "pgsql" else f"{dbver.VAR}/{dbver.FORMULA[eng]}-{dst_ver}"

    # ---- util
    def src(self):
        return self._src

    def _up(self, inst):
        if inst.eng == "pgsql":
            r = sw.pg_cli(inst, "SELECT 1", check=False)
        else:
            r = sw.my_cli(inst, "SELECT 1", check=False)
        return r.returncode == 0

    def _wait(self, inst, up=True):
        for _ in range(self.tries):
            try:
                ok = self._up(inst)
            except Exception:
                ok = False
            if ok == up:
                return
            self.sleep(1)
        raise sw.SwitchError(f"{dbver.label(inst.eng, inst.ver)} {'tidak naik' if up else 'tidak berhenti'} di port {inst.port}")

    def _stop_src_service(self):
        raise NotImplementedError

    def _start_src_service(self):
        raise NotImplementedError

    def _start_dst_service(self):
        raise NotImplementedError

    def _stop_dst_service(self):
        raise NotImplementedError

    def _prepare_files(self):
        """Engine-specific work before the initialization (e.g. the empty cluster of PostgreSQL)."""

    # ---- Driver
    def prepare_dst(self):
        if not Path(dbver.bindir(self.eng, self.dst_ver) + {"pgsql": "initdb", "mysql": "mysqld", "mariadb": "mariadbd"}[self.eng]).exists():
            raise sw.SwitchError(f"{self.dst_formula} belum terpasang")
        self._prepare_files()
        if Path(self.dst_datadir).exists():
            raise sw.SwitchError(f"{self.dst_datadir} sudah ada dan bukan cluster kosong; tidak ditimpa. Sisa percobaan yang terputus dibereskan oleh: macpanel db recover {self.eng} --yes")
        d = sw.new_temp(self.eng, self.dst_ver, rootpw=self._src.rootpw)  # same root password as the source
        d.datadir = self.dst_datadir
        self.dst = d
        try:
            sw.init_start(d)
            self._after_init(d)
        except BaseException:  # dbcut.switch does not hold this target yet, so it will not discard it
            self.discard_dst()
            raise
        return d

    def _after_init(self, d):
        """After the initialization, before the migration."""

    def freeze(self):
        dbcut.freeze_inst(self._src)

    def unfreeze(self):
        dbcut.unfreeze_inst(self._src)

    def stop_src(self):
        self._stop_src_service()
        self._wait(self._src, up=False)

    def activate_dst(self):
        d = self.dst
        if d is None:
            raise sw.SwitchError("tujuan belum disiapkan")
        sw.stop(d)
        self.activated = True  # BEFORE starting it: when that fails halfway, the rollback still stops it
        self._start_dst_service()
        live = sw.Inst(self.eng, self.dst_ver, self.dst_datadir, self._src.port, self._src.rootpw, started=True)
        self._wait(live)
        sw.destroy_temp(d)  # its temporary server has already stopped; the working folder and its log are no longer needed
        return live

    def restart_src(self):
        self._restore_files()
        self._start_src_service()
        self._wait(self._src)

    def discard_dst(self):
        if self.activated:
            self._stop_dst_service()
            self.activated = False
        elif self.dst is not None:
            sw.stop(self.dst)
        if self.dst is not None:
            sw.destroy_temp(self.dst)
            self.dst = None
        aside(self.dst_datadir, self.ts)

    def _restore_files(self):
        for orig, bak in self.baks.items():
            if Path(bak).exists():
                shutil.copy2(bak, orig)

    def _backup(self, path):
        p = Path(path)
        if p.exists():
            bak = f"{p}.bak-{self.ts}"
            shutil.copy2(p, bak)
            self.baks[str(p)] = bak

    def _launchctl(self, *a):
        return self.sh([LAUNCHCTL, *a], check=False)

    def _bootstrap(self, plist, label=None):
        if label:  # just booted out: wait until the old job is really gone (launchd race "Bootstrap failed: 5")
            launchd.wait_gone(self._launchctl, f"gui/{self.uid}/{label}")
        # A label once stopped with Stop is marked disabled: it refuses bootstrap, and a newly switched database does not come up after the Mac restarts.
        self._launchctl("enable", f"gui/{self.uid}/{Path(plist).stem}")
        r = launchd.bootstrap(self._launchctl, f"gui/{self.uid}", plist)
        if r.returncode:
            raise sw.SwitchError("launchctl bootstrap gagal: " + (r.stderr or r.stdout).strip()[-200:])

    def _bootout(self, label):
        self._launchctl("bootout", f"gui/{self.uid}/{label}")


class PgLive(LiveDriver):
    def _prepare_files(self):
        share = PREFIX / "share" / self.dst_formula
        if not share.exists():  # keg-only formula: the share/lib symlinks are made by post_install
            self.sh([BREW, "postinstall", self.dst_formula])
        d = Path(self.dst_datadir)
        if d.exists():
            if not fresh_pg_cluster(d):
                return  # prepare_dst will refuse: not an empty cluster
            self.moved = aside(d, self.ts, "fresh")

    def _after_init(self, d):
        # pg_hba.conf of the source (authentication rules) is also used for the target; the socket and port keep their defaults
        src_hba = Path(self._src.datadir) / "pg_hba.conf"
        if src_hba.exists():
            shutil.copy2(src_hba, Path(d.datadir) / "pg_hba.conf")
            self.sh([d.bin + "pg_ctl", "-D", d.datadir, "reload"], check=False)

    def _stop_src_service(self):
        self.sh([BREW, "services", "stop", self.src_formula])

    def stop_src(self):
        super().stop_src()
        dbcut.strip_pg_freeze(self._src.datadir)

    def _start_src_service(self):
        self.sh([BREW, "services", "start", self.src_formula])

    def _start_dst_service(self):
        self.sh([BREW, "services", "start", self.dst_formula])

    def _stop_dst_service(self):
        self.sh([BREW, "services", "stop", self.dst_formula], check=False)
        self._wait(sw.Inst("pgsql", self.dst_ver, self.dst_datadir, self._src.port, self._src.rootpw), up=False)


class MariaLive(LiveDriver):
    plist_path = property(lambda s: s.home / "Library/LaunchAgents/com.macminiops.mariadb.plist")
    cnf_path = Path("/opt/homebrew/etc/mariadb/my.cnf")

    def _stop_src_service(self):
        self._bootout(dbver.LAUNCHD_LABEL["mariadb"])

    def _start_src_service(self):
        self._bootout(dbver.LAUNCHD_LABEL["mariadb"])
        self._bootstrap(self.plist_path, dbver.LAUNCHD_LABEL["mariadb"])

    def _start_dst_service(self):
        self._backup(self.plist_path)
        self._backup(self.cnf_path)
        self.plist_path.write_bytes(rewrite_mariadb_plist(self.plist_path.read_bytes(), self.src_formula, self.dst_formula, self.dst_datadir))
        self.cnf_path.write_text(rewrite_cnf_datadir(self.cnf_path.read_text(), self.dst_datadir))
        self._bootstrap(self.plist_path)

    def _stop_dst_service(self):
        self._bootout(dbver.LAUNCHD_LABEL["mariadb"])
        self._wait(sw.Inst("mariadb", self.dst_ver, self.dst_datadir, self._src.port, self._src.rootpw), up=False)


class MysqlLive(LiveDriver):
    label = dbver.LAUNCHD_LABEL["mysql"]
    plist_path = property(lambda s: s.home / f"Library/LaunchAgents/{dbver.LAUNCHD_LABEL['mysql']}.plist")

    def _stop_src_service(self):
        if dbver.service_kind("mysql") == "launchd":
            self._bootout(self.label)
        else:
            self.sh([BREW, "services", "stop", self.src_formula])

    def _start_src_service(self):
        if dbver.service_kind("mysql") != self.kind:  # failed after commit(): its record must go back too
            dbver.save_service("mysql", self.kind)
        if self.plist_path.exists() and self.kind == "launchd":
            self._bootout(self.label)
            self._bootstrap(self.plist_path, self.label)
        else:
            if self.plist_path.exists():
                self.plist_path.unlink()  # the plist made here that failed; the source stays with brew
            self.sh([BREW, "services", "start", self.src_formula])

    def _start_dst_service(self):
        self._backup(self.plist_path)
        self.plist_path.write_bytes(mysql_plist(self.label, self.dst_formula, self.dst_datadir, self.home / "Library/Logs/mysql.log"))
        self._bootstrap(self.plist_path)

    def _stop_dst_service(self):
        self._bootout(self.label)
        self._wait(sw.Inst("mysql", self.dst_ver, self.dst_datadir, self._src.port, self._src.rootpw), up=False)

    def commit(self):
        dbver.save_service("mysql", "launchd")


def make(eng, dst_ver, **kw):
    return {"pgsql": PgLive, "mariadb": MariaLive, "mysql": MysqlLive}[eng](eng, dst_ver, **kw)


LOCK = Path.home() / ".config/macminiops/db-switch.lock"


def lock_owner(p):
    """The pid of the lock holder that is still running, or None. Pids are reused, especially after a reboot: a process that was born AFTER the lock was
    written is not its owner."""
    try:
        pid, written = int(p.read_text().strip()), p.stat().st_mtime
    except (OSError, ValueError):
        return None
    if pid <= 0:
        return None
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return None
    except PermissionError:
        pass
    if pid == os.getpid():
        return pid
    r = subprocess.run(["/bin/ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True, env=dict(os.environ, LC_ALL="C"))
    if r.returncode or not r.stdout.strip():
        return None
    try:
        born = time.mktime(time.strptime(" ".join(r.stdout.split()), "%a %b %d %H:%M:%S %Y"))
    except ValueError:
        return pid  # its start time is not readable: assume that it is still running
    return None if born > written + 1 else pid


def take_lock(path=None):
    """One version switch at a time. The lock holds a pid; the lock of a process that has died is taken over."""
    p = Path(path) if path else LOCK
    p.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(2):
        try:
            fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            return p
        except FileExistsError:
            pid = lock_owner(p)
            if pid:
                raise sw.SwitchError(f"pindah versi lain sedang berjalan (pid {pid})") from None
            p.unlink(missing_ok=True)
    raise sw.SwitchError("tidak bisa mengambil kunci pindah versi")


def finish(eng, target):
    """The target version ALREADY serves the live port: an earlier attempt was cut off after its data was verified and the service swapped, so only recording
    it is left. True when that is the case. No data is touched."""
    if sw.served(sw.live_inst(eng)) != target:
        return False
    make(eng, target).commit()
    dbver.save(eng, target)
    return True


def cmd_switch(a):
    """macpanel db switch <engine> <version> [--dry-run] --yes : switch the major version with frozen writes and automatic rollback."""
    import sys

    from labcli.core import ROOT

    eng, target = a.engine, a.version
    problems = sw.preflight(eng, target)
    if problems:
        for p in problems:
            print("TOLAK:", p)
        sys.exit(1)
    cur = dbver.active(eng)
    size = sw.data_bytes(dbver.datadir(eng, cur))
    print(f"Rencana: {dbver.label(eng, cur)} -> {dbver.label(eng, target)} ({size >> 20} MB data)")
    print("  1. siapkan versi baru di port sementara (aplikasi tetap normal)")
    print("  2. bekukan tulis (aplikasi hanya bisa membaca) -- dari sini ada jeda tulis")
    print("  3. salin dan verifikasi setiap tabel; selisih = batal, tidak ada yang berubah")
    print("  4. matikan lama, nyalakan baru di port yang sama, verifikasi ulang; gagal = kembali ke lama otomatis")
    print("  Data lama TIDAK dihapus. Dump (berisi hash sandi) disimpan di backup/db-switch-*, hapus sendiri bila sudah yakin.")
    if a.dry_run or not a.yes:
        print("(dry-run: tidak ada yang diubah)" if a.dry_run else "Tambahkan --yes untuk menjalankan.")
        sys.exit(0 if a.dry_run else 2)
    with pkglock.hold(f"db switch {eng}"):  # `macpanel update` or an automatic update could restart the server that is being copied
        try:
            lock = take_lock()
        except sw.SwitchError as e:
            print("TOLAK:", e)
            sys.exit(1)
        work = sw._private_dir(ROOT / "backup") / f"db-switch-{time.strftime('%Y%m%d-%H%M%S')}"
        try:
            if finish(eng, target):
                print(f"SELESAI: {dbver.label(eng, target)} sudah melayani sejak percobaan sebelumnya; versinya sekarang tercatat.")
                return
            with sw.unbroken(), sw.time_box(sw.TOTAL):
                r = dbcut.switch(make(eng, target), target, work, log=lambda m: print(m, flush=True))
        except (sw.SwitchError, OSError) as e:
            print("GAGAL:", e)
            print(f"  dump dan log kerja: {work}")
            sys.exit(1)
        finally:
            lock.unlink(missing_ok=True)
    print(f"SELESAI: {dbver.label(eng, target)} melayani di port yang sama ({r['databases']} database, {r['tables']} tabel, {r['seconds']} detik).")
    print(f"  data {dbver.label(eng, cur)} masih ada. Dump: {work}")
