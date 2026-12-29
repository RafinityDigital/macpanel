"""macpanel db recover: recover from the state that a version switch leaves behind when it stops halfway (the panel/Mac stopped, the process was killed).

What can be left behind: a stale lock, frozen writes, a stopped source service, a configuration (plist/my.cnf) that already points to the new version
although the active version has not changed, and leftover folders. Without --yes it only diagnoses. The recovery never deletes data: leftover folders
are only reported, an orphaned plist is moved aside.

All access to services goes through `Probes`, so that the order of the recovery can be tested with fakes and with sandbox instances that use real binaries.
"""

import os
import plistlib
import re
import time
from pathlib import Path

from labcli import backupdest, dbcut, dbver, pkglock
from labcli import dbswitch as sw


class Probes:
    """Interface for access to the real state. All methods may raise sw.SwitchError."""

    def lock_pid(self):
        """The pid that holds the lock of the version switch, or None when there is no lock. Stale lock: the pid is dead."""
        raise NotImplementedError

    def lock_alive(self, pid):
        """pid <= 0 (damaged lock content) counts as stale: os.kill(0, 0) would report the whole process group as alive."""
        return pid > 0 and pid_alive(pid)

    def clear_lock(self):
        raise NotImplementedError

    def reachable(self):
        raise NotImplementedError

    def frozen(self):
        raise NotImplementedError

    def unfreeze(self):
        raise NotImplementedError

    def start_service(self):
        raise NotImplementedError

    def drift(self) -> "str | None":
        """Description of a configuration drift (it points to a version that is not active yet), or None."""
        return None

    def restore_drift(self):
        pass

    def pre_start(self):
        """Runs right before a stopped service is started (e.g. PostgreSQL clears the freeze marker in its file)."""

    def leftovers(self):
        return []

    def set_aside(self):
        """Set aside (not delete) the target data folder of an interrupted attempt, so that the next attempt is not refused. Returns a description of it."""
        return []


def pid_alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def diagnose(p):
    """Findings (code, text) without changing anything."""
    out = []
    pid = p.lock_pid()
    if pid is not None:
        if p.lock_alive(pid):
            out.append(("lock_live", f"pindah versi masih berjalan (pid {pid})"))
        else:
            out.append(("lock_stale", f"kunci pindah versi basi (pid {pid}): proses berhenti di tengah jalan"))
    d = p.drift()
    if d:
        out.append(("drift", d))
    up = p.reachable()
    if not up:
        out.append(("down", "layanan versi aktif tidak menjawab"))
    elif p.frozen():
        out.append(("frozen", "tulis masih dibekukan: aplikasi hanya bisa membaca"))
    for lo in p.leftovers():
        out.append(("leftover", lo))
    return out


def recover(p, log=print, settle=0):
    """Recover according to the findings. Returns the list of actions. Refuses while another version switch is still running."""
    found = diagnose(p)
    codes = {c for c, _ in found}
    if "lock_live" in codes:
        raise sw.SwitchError(next(t for c, t in found if c == "lock_live") + "; tidak ada yang diubah")
    actions = []
    if "drift" in codes and "down" not in codes:
        # The service answers although the configuration points to a version that is not active yet: the NEW version is probably serving. Going back to the old
        # version can lose writes made since the activation, so this is a manual decision.
        raise sw.SwitchError(
            next(t for c, t in found if c == "drift")
            + ". Layanan sedang menjawab, dan tulis di sana bisa hilang bila dikembalikan otomatis. Tidak ada yang diubah. Tetap memakai versi yang melayani sekarang: jalankan lagi perintah pindah versi ke versi itu (macpanel db switch <mesin> <versi> --yes), yang tersisa hanya mencatatnya. Kembali ke versi lama: pulihkan konfigurasi dari .bak-* secara manual."
        )
    if "drift" in codes:
        p.restore_drift()
        actions.append("konfigurasi dikembalikan ke versi aktif")
        log(actions[-1])
    if "down" in codes:
        p.pre_start()
        p.start_service()
        time.sleep(settle)
        if not p.reachable():
            raise sw.SwitchError("layanan tidak naik setelah dinyalakan; periksa lognya. Yang sudah dipulihkan: " + "; ".join(actions or ["(belum ada)"]))
        actions.append("layanan versi aktif dinyalakan")
        log(actions[-1])
    if p.frozen():
        p.unfreeze()
        if p.frozen():
            raise sw.SwitchError("pembekuan tulis tidak bisa dicairkan")
        actions.append("pembekuan tulis dicairkan")
        log(actions[-1])
    if "lock_stale" in codes:
        for what in p.set_aside():  # before the lock is deleted: the time of the lock is the proof of which folder comes from this attempt
            actions.append(what)
            log(what)
        p.clear_lock()
        actions.append("kunci basi dibersihkan")
        log(actions[-1])
    return actions


# ------------------------------------------------------------------ real probes


class LiveProbes(Probes):
    def __init__(self, eng, live=None, home=None, lock=None, sh=sw.sh, var=dbver.VAR):
        from labcli import dbcutdrv as dv

        self.eng = eng
        self.live = live or sw.live_inst(eng)
        self.home = Path(home) if home else Path.home()
        self.lock = Path(lock) if lock else dv.LOCK
        self.var = Path(var)
        self.drv = dv.make(eng, self.live.ver, src_inst=self.live, sh=sh, home=self.home)
        self.dv = dv

    # lock
    def lock_pid(self):
        try:
            return int(self.lock.read_text().strip())
        except (OSError, ValueError):
            return None if not self.lock.exists() else 0

    def lock_alive(self, pid):
        return self.dv.lock_owner(self.lock) is not None

    def clear_lock(self):
        self.lock.unlink(missing_ok=True)

    # state
    def reachable(self):
        try:
            r = sw.pg_cli(self.live, "SELECT 1", check=False) if self.eng == "pgsql" else sw.my_cli(self.live, "SELECT 1", check=False)
            return r.returncode == 0
        except Exception:
            return False

    def switched_off(self):
        """Turned off with Stop, not left off by a version switch. `macpanel db recover` without an engine name does not start it."""
        from labcli import services

        return services.switched_off(services.BY_ID[dbver.SERVICE_ID[self.eng]])

    def served(self):
        return sw.served(self.live)

    def _pg_freeze_in_file(self):
        f = Path(self.live.datadir) / "postgresql.auto.conf"
        try:
            return any(ln.strip().startswith("default_transaction_read_only") for ln in f.read_text().splitlines())
        except OSError:
            return False

    def frozen(self):
        if self.eng == "pgsql":
            if self.reachable():
                return sw.pg_cli(self.live, "SHOW default_transaction_read_only", check=False).stdout.strip() == "on"
            return self._pg_freeze_in_file()
        r = sw.my_cli(self.live, "SELECT @@global.read_only", check=False)
        return r.returncode == 0 and r.stdout.strip() == "1"

    def unfreeze(self):
        dbcut.unfreeze_inst(self.live)
        if self.eng == "pgsql":
            dbcut.strip_pg_freeze(self.live.datadir)

    def pre_start(self):
        if self.eng == "pgsql":
            dbcut.strip_pg_freeze(self.live.datadir)  # layer 1: do not come up read-only; layer 2: recover() still unfreezes it when it is frozen

    def start_service(self):
        self.drv._start_src_service()
        self.drv._wait(self.live)

    # configuration
    def _mariadb_plist(self):
        return self.home / "Library/LaunchAgents/com.macminiops.mariadb.plist"

    def _mysql_plist(self):
        return self.home / f"Library/LaunchAgents/{dbver.LAUNCHD_LABEL['mysql']}.plist"

    def _plist(self):
        return {"mariadb": self._mariadb_plist, "mysql": self._mysql_plist}[self.eng]()

    def _plist_formula(self, path):
        """The formula that a plist runs (`mysql@<version>`), None when it is not readable."""
        try:
            args = plistlib.loads(path.read_bytes()).get("ProgramArguments") or [""]
        except (*backupdest.PLIST_ERRORS, AttributeError):
            return None
        m = re.search(rf"/({dbver.FORMULA[self.eng]}@[0-9.]+)/", args[0])
        return m.group(1) if m else None

    def drift(self):
        want, got = dbver.formula(self.eng, self.live.ver), self.served()
        if got and got != self.live.ver:
            return f"{dbver.label(self.eng, got)} yang sedang melayani port {sw.LIVE_PORT[self.eng]}, padahal versi aktif yang tercatat {self.live.ver}"
        if self.eng == "pgsql":
            return None
        has = self._plist_formula(self._plist())
        if has and has != want:
            return f"plist {dbver.LABEL[self.eng]} menunjuk {has} padahal versi aktif {want}"
        if self.eng == "mysql" and self._mysql_plist().exists() and dbver.service_kind("mysql") != "launchd":
            return "plist com.macminiops.mysql ada tetapi MySQL masih berjalan lewat brew (sisa pindah versi yang terhenti)"
        return None

    def restore_drift(self):
        if self.eng == "pgsql":
            return
        plist, want = self._plist(), dbver.formula(self.eng, self.live.ver)
        for b in reversed(sorted(plist.parent.glob(plist.name + ".bak-*"))):
            if self._plist_formula(b) == want:
                self.drv._bootout(dbver.LAUNCHD_LABEL[self.eng])
                plist.write_bytes(b.read_bytes())
                cnf = self.dv.MariaLive.cnf_path
                cb = Path(str(cnf) + b.name[len(plist.name) :])
                if self.eng == "mariadb" and cb.exists():
                    cnf.write_text(cb.read_text())
                return
        if self.eng == "mariadb":
            raise sw.SwitchError("tidak ada cadangan plist yang cocok dengan versi aktif; pulihkan manual dari .bak-*")
        self.drv._bootout(dbver.LAUNCHD_LABEL[self.eng])
        plist.rename(plist.with_name(plist.name + f".orphan-{time.strftime('%Y%m%d-%H%M%S')}"))  # the source is run by brew, so it never had a plist
        if dbver.service_kind("mysql") != "brew":
            dbver.save_service("mysql", "brew")
        self.drv.kind = "brew"

    def _unfinished(self):
        """[(version, folder)] of targets that are not active yet: their version is newer than the active one."""
        name = dbver.FORMULA[self.eng] + ("@" if self.eng == "pgsql" else "-")
        out = []
        for d in sorted(self.var.glob(name + "*")):
            v = d.name[len(name) :]
            if dbver.VER_RE.match(v) and sw.vkey(v) > sw.vkey(self.live.ver) and d.is_dir():
                out.append((v, d))
        return out

    def set_aside(self):
        try:
            since = self.lock.stat().st_mtime
        except OSError:
            return []
        out = []
        for v, d in self._unfinished():
            st = d.stat()
            if getattr(st, "st_birthtime", st.st_ctime) < since - 1:
                continue  # already there before that attempt: not made by it
            if not sw.stop_orphan(self.eng, v, d):
                out.append(f"PERHATIAN: server sementara di {d} tidak mau berhenti; foldernya dibiarkan")
                continue
            out.append(f"folder data percobaan yang terputus dipindah ke {self.dv.aside(d, time.strftime('%Y%m%d-%H%M%S'))} (tidak dihapus)")
        return out

    def leftovers(self):
        out = []
        keep = {Path(dbver.datadir(self.eng, self.live.ver)).name}
        for pat in ("*.failed-*", "*.fresh-*"):
            out += [f"folder sisa: {p} (tidak dihapus; periksa lalu hapus sendiri bila tidak diperlukan)" for p in sorted(self.var.glob(pat)) if p.name not in keep]
        if self.served() in (None, self.live.ver):
            out += [f"folder data versi {v} yang belum aktif: {d} (menghalangi pindah ke versi itu; ganti namanya bila memang sisa percobaan)" for v, d in self._unfinished()]
        return out


# ------------------------------------------------------------------ sandbox probes (temporary instances, real binaries)


class SandboxProbes(Probes):
    def __init__(self, inst, lock):
        self.inst, self.lock = inst, Path(lock)

    def lock_pid(self):
        try:
            return int(self.lock.read_text().strip())
        except (OSError, ValueError):
            return None

    def clear_lock(self):
        self.lock.unlink(missing_ok=True)

    def reachable(self):
        try:
            r = sw.pg_cli(self.inst, "SELECT 1", check=False) if self.inst.eng == "pgsql" else sw.my_cli(self.inst, "SELECT 1", check=False)
            return r.returncode == 0
        except Exception:
            return False

    def frozen(self):
        i = self.inst
        if i.eng == "pgsql":
            if self.reachable():
                return sw.pg_cli(i, "SHOW default_transaction_read_only", check=False).stdout.strip() == "on"
            f = Path(i.datadir) / "postgresql.auto.conf"
            return f.exists() and "default_transaction_read_only" in f.read_text()
        r = sw.my_cli(i, "SELECT @@global.read_only", check=False)
        return r.returncode == 0 and r.stdout.strip() == "1"

    def unfreeze(self):
        dbcut.unfreeze_inst(self.inst)
        if self.inst.eng == "pgsql":
            dbcut.strip_pg_freeze(self.inst.datadir)

    def pre_start(self):
        if self.inst.eng == "pgsql":
            dbcut.strip_pg_freeze(self.inst.datadir)

    def start_service(self):
        dbcut._restart(self.inst)


def cmd_recover(a):
    """macpanel db recover [engine] [--yes]: diagnosis (without --yes) or recovery of what a stopped version switch left behind."""
    import sys

    engines = [a.engine] if a.engine else ["pgsql", "mariadb", "mysql"]
    bad = False
    for eng in engines:
        try:
            p = LiveProbes(eng)
            found = diagnose(p)
        except sw.SwitchError as e:
            print(f"{dbver.LABEL[eng]}: tidak bisa diperiksa ({e})")
            bad = True
            continue
        issues = [f for f in found if f[0] != "leftover"]
        if not a.engine and [c for c, _ in issues] == ["down"] and p.switched_off():  # no lock or configuration left behind: not from a version switch
            found = [f for f in found if f[0] == "leftover"]
            issues = []
            print(f"{dbver.label(eng)}: dimatikan, dibiarkan mati. Menyalakannya: macpanel service start {dbver.SERVICE_ID[eng]}")
        elif not found:
            print(f"{dbver.label(eng)}: sehat")
            continue
        for _, text in found:
            print(f"{dbver.label(eng)}: {text}")
        if not issues:
            continue
        if not a.yes:
            bad = True
            continue
        try:
            with pkglock.hold(f"db recover {eng}"):
                acts = recover(p, log=lambda m: print("  " + m, flush=True))
        except sw.SwitchError as e:
            print(f"  GAGAL: {e}")
            bad = True
            continue
        left = [t for c, t in diagnose(p) if c != "leftover"]
        print("  hasil: " + ("pulih (" + "; ".join(acts) + ")" if not left else "masih ada masalah: " + "; ".join(left)))
        bad = bad or bool(left)
    if bad and not a.yes:
        print("Ada masalah. Jalankan dengan --yes untuk memulihkan.")
    sys.exit(3 if bad and not a.yes else (1 if bad else 0))
