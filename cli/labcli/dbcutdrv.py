"""Driver layanan NYATA untuk `lab db switch`: brew services (PostgreSQL, MySQL lama) dan launchd (MariaDB, MySQL baru).

PERINGATAN KEJUJURAN: orkestrasi (dbcut.switch), freeze, migrasi, dan rollback sudah diuji dengan biner asli di sandbox.
Modul ini menyentuh `brew services` dan `launchctl` milik layanan live; urutan perintah dan penyuntingan berkas diuji
dengan tiruan dan salinan berkas konfigurasi, tetapi BELUM pernah dijalankan pada layanan live.

Aturan yang dipegang di sini:
  - data sumber tidak pernah dihapus; tujuan yang gagal dipindah ke `<datadir>.failed-<waktu>`, bukan dihapus;
  - berkas konfigurasi dicadangkan `.bak-<waktu>` sebelum diubah dan dipulihkan saat rollback;
  - kata sandi hanya lewat Inst (memori), tidak pernah dicetak atau ditulis ke argumen proses.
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
FRESH_PG_DIRS = {"1", "4", "5"}  # database template bawaan initdb


# ------------------------------------------------------------------ fungsi murni (diuji pada salinan berkas)


def rewrite_mariadb_plist(data, src_formula, dst_formula, dst_datadir):
    """Ganti biner, basedir, dan folder kerja pada plist MariaDB. data = isi plist (bytes). Mengembalikan bytes baru."""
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
    """Ganti baris `datadir = ...` pada my.cnf. Gagal bila tidak ada tepat satu baris."""
    lines = text.splitlines()
    idx = [i for i, ln in enumerate(lines) if re.match(r"^\s*datadir\s*=", ln)]
    if len(idx) != 1:
        raise sw.SwitchError("my.cnf: harus ada tepat satu baris datadir; tidak diubah")
    lines[idx[0]] = f"datadir = {new_dir}"
    return "\n".join(lines) + ("\n" if text.endswith("\n") else "")


def mysql_plist(label, formula, datadir, log):
    """Plist launchd untuk MySQL hasil pindah versi. Konfigurasi (port 3307, soket) tetap dari /opt/homebrew/etc/my.cnf(.d)."""
    base = f"{dbver.BREW_OPT}/{formula}"
    return plistlib.dumps(
        {
            "Label": label,
            "ProgramArguments": [f"{base}/bin/mysqld", f"--basedir={base}", f"--datadir={datadir}"],
            "RunAtLoad": True,
            "KeepAlive": True,
            # Tanpa ProcessType=Background: query database ikut berprioritas rendah bila diset Background.
            "ThrottleInterval": 30,
            "Umask": 63,
            "WorkingDirectory": str(datadir),
            "StandardOutPath": str(log),
            "StandardErrorPath": str(log),
        }
    )


def fresh_pg_cluster(path):
    """True bila folder adalah cluster PostgreSQL kosong bawaan (hasil `brew postinstall`): aman dipindahkan ke samping."""
    p = Path(path)
    if (p / "postmaster.pid").exists() or not (p / "PG_VERSION").exists():
        return False
    base = p / "base"
    return base.is_dir() and {x.name for x in base.iterdir()} <= FRESH_PG_DIRS


def aside(path, ts, tag="failed"):
    """Pindahkan folder ke samping (bukan hapus). Mengembalikan path baru atau None bila tidak ada."""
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
        self.moved = None  # cluster kosong bawaan yang kita pindahkan ke samping saat menyiapkan tujuan
        self.baks = {}
        self.kind = dbver.service_kind(eng)  # cara sumber dijalankan SEBELUM commit() mencatat yang baru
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
        """Hal khusus mesin sebelum inisialisasi (mis. cluster kosong PostgreSQL)."""

    # ---- Driver
    def prepare_dst(self):
        if not Path(dbver.bindir(self.eng, self.dst_ver) + {"pgsql": "initdb", "mysql": "mysqld", "mariadb": "mariadbd"}[self.eng]).exists():
            raise sw.SwitchError(f"{self.dst_formula} belum terpasang")
        self._prepare_files()
        if Path(self.dst_datadir).exists():
            raise sw.SwitchError(f"{self.dst_datadir} sudah ada dan bukan cluster kosong; tidak ditimpa. Sisa percobaan yang terputus dibereskan oleh: lab db recover {self.eng} --yes")
        d = sw.new_temp(self.eng, self.dst_ver, rootpw=self._src.rootpw)  # kata sandi root sama dengan sumber
        d.datadir = self.dst_datadir
        self.dst = d
        try:
            sw.init_start(d)
            self._after_init(d)
        except BaseException:  # dbcut.switch belum memegang tujuan ini, jadi tidak akan membuangnya
            self.discard_dst()
            raise
        return d

    def _after_init(self, d):
        """Sesudah inisialisasi, sebelum migrasi."""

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
        self.activated = True  # SEBELUM menyalakan: bila gagal di tengah, rollback tetap mematikannya
        self._start_dst_service()
        live = sw.Inst(self.eng, self.dst_ver, self.dst_datadir, self._src.port, self._src.rootpw, started=True)
        self._wait(live)
        sw.destroy_temp(d)  # server sementaranya sudah berhenti; folder kerja dan lognya tidak dipakai lagi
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
        if label:  # baru saja di-bootout: tunggu job lama benar-benar hilang (balapan launchd "Bootstrap failed: 5")
            launchd.wait_gone(self._launchctl, f"gui/{self.uid}/{label}")
        # Label yang pernah di-Stop ditandai disabled: ia menolak bootstrap, dan database yang baru dipindah tidak naik lagi sesudah Mac dimulai ulang.
        self._launchctl("enable", f"gui/{self.uid}/{Path(plist).stem}")
        r = launchd.bootstrap(self._launchctl, f"gui/{self.uid}", plist)
        if r.returncode:
            raise sw.SwitchError("launchctl bootstrap gagal: " + (r.stderr or r.stdout).strip()[-200:])

    def _bootout(self, label):
        self._launchctl("bootout", f"gui/{self.uid}/{label}")


class PgLive(LiveDriver):
    def _prepare_files(self):
        share = PREFIX / "share" / self.dst_formula
        if not share.exists():  # formula keg-only: symlink share/lib dibuat oleh post_install
            self.sh([BREW, "postinstall", self.dst_formula])
        d = Path(self.dst_datadir)
        if d.exists():
            if not fresh_pg_cluster(d):
                return  # prepare_dst akan menolak: bukan cluster kosong
            self.moved = aside(d, self.ts, "fresh")

    def _after_init(self, d):
        # pg_hba.conf sumber (aturan autentikasi) dipakai juga di tujuan; soket dan port tetap bawaan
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
        if dbver.service_kind("mysql") != self.kind:  # gagal sesudah commit(): catatannya juga harus kembali
            dbver.save_service("mysql", self.kind)
        if self.plist_path.exists() and self.kind == "launchd":
            self._bootout(self.label)
            self._bootstrap(self.plist_path, self.label)
        else:
            if self.plist_path.exists():
                self.plist_path.unlink()  # plist buatan kita yang gagal; sumber tetap brew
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
    """pid pemegang kunci yang masih berjalan, atau None. Nomor pid dipakai ulang, terutama setelah reboot: proses yang lahir SESUDAH kuncinya
    ditulis bukan pemiliknya."""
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
        return pid  # waktu lahirnya tidak terbaca: anggap masih berjalan
    return None if born > written + 1 else pid


def take_lock(path=None):
    """Satu pindah versi pada satu waktu. Kunci berisi pid; kunci milik proses yang sudah mati diambil alih."""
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
    """Versi tujuan SUDAH melayani port live: percobaan sebelumnya terputus sesudah datanya diverifikasi dan layanannya ditukar, tinggal mencatatnya.
    True bila itu keadaannya. Tidak ada data yang disentuh."""
    if sw.served(sw.live_inst(eng)) != target:
        return False
    make(eng, target).commit()
    dbver.save(eng, target)
    return True


def cmd_switch(a):
    """lab db switch <mesin> <versi> [--dry-run] --yes : pindah versi mayor dengan bekukan tulis dan rollback otomatis."""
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
    with pkglock.hold(f"db switch {eng}"):  # `lab update` atau pembaruan otomatis bisa memulai ulang server yang sedang disalin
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
