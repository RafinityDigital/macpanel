"""Cutover pindah versi mayor database: bekukan tulis, migrasi, verifikasi, tukar layanan, rollback otomatis.

Orkestrasi (switch) tidak tahu cara kerja layanan: semua hal yang menyentuh layanan ada di Driver. Itu membuat urutan dan
rollback bisa dibuktikan dengan driver tiruan (tes unit) dan driver sandbox (biner asli, port sementara), tanpa menyentuh
layanan live. Driver nyata (brew/launchd) ada di dbcutdrv.py.

Urutan dan jaminan:
  1. preflight (tidak mengubah apa pun)
  2. siapkan tujuan di lokasi akhir + nyalakan di port sementara (sumber masih melayani penuh)
  3. bekukan tulis di sumber  -- mulai titik ini aplikasi hanya bisa membaca
  4. migrasi + verifikasi (jumlah baris tiap tabel, pengguna). Gagal -> cairkan beku, buang tujuan, sumber utuh
  5. matikan sumber, aktifkan tujuan di port live, verifikasi ulang di port live
  6. sukses -> catat versi aktif. Gagal di langkah 5 -> matikan tujuan, nyalakan sumber, cairkan beku (rollback)
Data sumber TIDAK pernah dihapus: rollback manual selalu mungkin.
"""

import os
import time
from pathlib import Path

from labcli import dbswitch as sw
from labcli import dbver


class Driver:
    """Antarmuka. Semua metode mengangkat sw.SwitchError bila gagal."""

    def src(self):
        """Inst sumber (live)."""
        raise NotImplementedError

    def prepare_dst(self):
        """Buat dan nyalakan tujuan di lokasi akhir pada port sementara. Mengembalikan Inst tujuan."""
        raise NotImplementedError

    def freeze(self):
        raise NotImplementedError

    def unfreeze(self):
        raise NotImplementedError

    def stop_src(self):
        raise NotImplementedError

    def activate_dst(self):
        """Hentikan tujuan sementara, nyalakan di port live. Mengembalikan Inst tujuan yang melayani di port live."""
        raise NotImplementedError

    def restart_src(self):
        raise NotImplementedError

    def discard_dst(self):
        """Buang tujuan yang belum diaktifkan (instance sementara + datadir baru buatan kita)."""
        raise NotImplementedError

    def commit(self):
        """Hal yang harus tetap terjadi setelah sukses (mis. bersihkan penanda beku di sumber)."""


def step(log, msg):
    log(msg)


def switch(drv, target, workdir, log=print, settle=0):
    """Jalankan cutover. Mengembalikan dict hasil; mengangkat SwitchError bila gagal (sumber sudah dipulihkan).

    Terminal yang ditutup, panel yang berhenti, dan Ctrl+C berulang tidak boleh meninggalkan database beku atau mati (lihat sw.unbroken, sw.quiet)."""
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
        frozen = True  # dipasang SEBELUM langkahnya: langkah yang gagal di tengah bisa meninggalkan efek separuh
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
        drv.commit()  # sebelum mencatat versi: bila commit gagal, pemulihan jalan dan catatan tidak berubah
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
    except BaseException as e:  # termasuk Ctrl+C: layanan tidak boleh ditinggal beku
        sw.no_interrupts()
        why = str(e) or "dihentikan"
        log(f"GAGAL: {why}. Memulihkan...")
        errs = []
        with sw.time_box(None):  # batas waktu total sudah habis pun, pemulihan tetap harus selesai
            for name, fn, cond in (
                ("matikan tujuan", drv.discard_dst, dst is not None),
                ("nyalakan sumber", drv.restart_src, stopped),
                ("cairkan beku", drv.unfreeze, frozen),
            ):
                if cond:
                    try:
                        fn()
                    except Exception as e2:  # pemulihan harus lanjut ke langkah berikutnya meski satu langkah gagal
                        errs.append(f"{name}: {e2}")
        if errs:
            log("PERHATIAN pemulihan tidak sempurna: " + "; ".join(errs))
        raise sw.SwitchError(why + (" | pemulihan: " + "; ".join(errs) + f". Jalankan: lab db recover {eng} --yes" if errs else " | sumber dipulihkan")) from e


def freeze_inst(s):
    """Bekukan tulis untuk pengguna biasa (aplikasi). MySQL/MariaDB: SET GLOBAL (tidak tersimpan; restart = otomatis cair).
    PostgreSQL: ALTER SYSTEM (tersimpan di postgresql.auto.conf; dibersihkan oleh strip_pg_freeze setelah sumber dimatikan)."""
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


# ------------------------------------------------------------------ driver sandbox (biner asli, port sementara)


class SandboxDriver(Driver):
    """Sumber = instance sementara (versi lama), tujuan = instance sementara (versi baru). 'Port live' = port sumber."""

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
        """Pindahkan tujuan ke port sumber: berhenti di port sementara, nyalakan lagi di port live."""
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
    """Nyalakan kembali instance yang datadirnya sudah ada (tanpa inisialisasi)."""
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
    """Hapus baris beku dari postgresql.auto.conf agar data lama bisa dinyalakan normal kelak."""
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
