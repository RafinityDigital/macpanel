"""lab php: pasang dan hapus versi PHP beserta pool FPM."""

import os
import pwd
import time
from pathlib import Path

from labcli import phpdefault, phpenv, pkglock, worker
from labcli.core import BREW, OPS, PHP_MIN, PHPS, die, formula, latest_php_series, sh, stream
from labcli.phpenv import php_prefix

POOL = """; Dev pool of PHP {v}. Managed by `lab php`. Unix socket 0600, no TCP.
[dev]
user = {user}
group = staff
listen = /opt/homebrew/var/run/php-fpm-dev-{v}.sock
listen.mode = 0600
pm = ondemand
pm.max_children = 8
pm.process_idle_timeout = 30s
security.limit_extensions = .php
php_admin_value[expose_php] = 0
php_admin_value[memory_limit] = 512M
php_admin_value[upload_max_filesize] = 64M
php_admin_value[post_max_size] = 64M
php_admin_value[error_log] = /opt/homebrew/var/log/php-fpm-dev-{v}.log
php_admin_flag[log_errors] = on
"""


ETC = Path("/opt/homebrew/etc/php")


def prepare_fpm(v, etc=None):
    """Siapkan FPM versi v: nonaktifkan www.conf bawaan (membuka TCP 127.0.0.1:9000 dan merebut port dari versi lain),
    pastikan pool dev ada, lalu uji konfigurasi. Aman diulang. Dipanggil setelah install DAN setiap `brew upgrade` PHP,
    karena Homebrew mengembalikan www.conf bawaan saat upgrade. Mengembalikan daftar yang dilakukan."""
    d = Path(etc or ETC) / v / "php-fpm.d"
    done = []
    www = d / "www.conf"
    if www.exists():
        www.rename(d / "www.conf.disabled")
        done.append("www.conf dinonaktifkan")
    if write_pool(d / "dev.conf", v):
        done.append("pool dev ditulis")
    t = sh([php_prefix(v) + "/sbin/php-fpm", "-t"])
    if t.returncode:
        die("php-fpm -t gagal: " + (t.stderr or t.stdout)[-300:])
    return done


CELLAR = Path("/opt/homebrew/Cellar")


def _series_key(v):
    return tuple(int(x) for x in v.split("."))


def stale_series(cellar=None, opt=None):
    """Seri lama yang masih menumpang di formula `php` (keg lama di Cellar/php) padahal `php` sudah berpindah ke seri lebih baru."""
    import re

    from labcli.core import BREW_OPT

    cur = latest_php_series(opt or BREW_OPT)
    out = set()
    try:
        for k in (Path(cellar or CELLAR) / "php").iterdir():
            m = re.match(r"^(\d+\.\d+)", k.name)
            if m and m.group(1) != cur and _series_key(m.group(1)) >= PHP_MIN:
                out.add(m.group(1))
    except OSError:
        pass
    return sorted(out, key=_series_key)


def _service_state(name):
    """Status layanan menurut Homebrew: "started", "none" (dimatikan), "error", ...; "" bila tidak terdaftar."""
    rows = (ln.split() for ln in sh([BREW, "services", "list"]).stdout.splitlines())
    return next((p[1] for p in rows if len(p) > 1 and p[0] == name), "")


def _started(name):
    return _service_state(name) == "started"


def rotate(a):
    """Lepas seri lama dari formula `php` ke `php@X.Y` supaya BERDAMPINGAN dengan seri terbaru, bukan digantikan.
    Urutan menjaga waktu mati sependek mungkin: pasang php@X.Y dulu (lama, tanpa mematikan apa pun), baru ganti proses FPM."""
    cur = latest_php_series()
    if not cur:
        die("formula php belum terpasang")
    olds = [o for o in stale_series() if not (Path(f"/opt/homebrew/opt/php@{o}").exists() and _started(f"php@{o}"))]
    if not olds:
        print(f"tidak ada seri lama yang menumpang di formula php (php sekarang {cur}); semua sudah berdampingan")
        return
    print(f"php sekarang {cur}; dilepas ke formula berversi: {', '.join('php@' + o for o in olds)}")
    if a.dry_run:
        return
    state = _service_state("php")
    was, off = state == "started", state == "none"  # yang dimatikan lewat Stop tetap mati: pembaruan paket tidak boleh menyalakannya
    for o in olds:
        f = f"php@{o}"
        if not Path(f"/opt/homebrew/opt/{f}").exists():
            for i in range(3):
                if stream([BREW, "install", f]) == 0:
                    break
                print("percobaan", i + 1, "gagal, ulangi...")
                time.sleep(8)
            else:
                die(f"brew install {f} gagal; tidak ada layanan yang diubah")
    if was:
        sh([BREW, "services", "stop", "php"])
    for o in olds:
        f = f"php@{o}"
        for step in prepare_fpm(o):
            print(f"  FPM {o}: {step}")
        if not off:
            sh([BREW, "services", "restart", f], check=True)
    for step in prepare_fpm(cur):
        print(f"  FPM {cur}: {step}")
    if off:
        print(f"OK: PHP {', '.join([*olds, cur])} terpasang berdampingan; FPM-nya tetap mati seperti semula")
        return
    if was:
        sh([BREW, "services", "restart", "php"], check=True)
    time.sleep(3)
    bad = [v for v in [*olds, cur] if not Path(f"/opt/homebrew/var/run/php-fpm-dev-{v}.sock").exists()]
    if bad:
        die("socket FPM tidak muncul untuk: " + ", ".join(bad))
    print(f"OK: PHP {', '.join([*olds, cur])} berjalan berdampingan")


def version_of_formula(name):
    """'php@8.3' -> '8.3'; formula tak dikenal -> None."""
    return next((v for v in PHPS if formula(v) == name), None)


def write_pool(path, v):
    """Tulis pool dev bila belum ada. Bila sudah ada dan sah (socket yang benar), BIARKAN: file itu memuat penyetelan
    pengguna (lab ini set / panel) yang tidak boleh hilang saat `php install` dijalankan ulang. Bila ada tetapi tidak
    sah, simpan cadangan berstempel waktu lalu tulis ulang dari templat."""
    want = f"listen = /opt/homebrew/var/run/php-fpm-dev-{v}.sock"
    if path.exists():
        cur = path.read_text()
        if want in cur and "[dev]" in cur:
            return False
        path.rename(path.with_name(f"{path.name}.bak.{time.strftime('%Y%m%d-%H%M%S')}"))
    path.write_text(POOL.format(v=v, user=os.environ.get("USER") or pwd.getpwuid(os.getuid()).pw_name))
    return True


def users(v):
    """Yang berhenti bekerja bila PHP v dihapus: (situs nginx dan Apache, juga yang dijeda; worker dan cron)."""
    sites = {}
    for d in (OPS / "nginx/sites", OPS / "apache/sites"):
        for p in sorted([*d.glob("*.conf"), *d.glob("*.conf.disabled")]):
            if f"php-fpm-dev-{v}.sock" in p.read_text(errors="replace"):
                n = p.name.split(".conf")[0]
                sites[n] = n if (OPS / f"nginx/sites/{n}.conf").exists() else f"{n} (dijeda)"
    tasks = []
    for p in sorted([*worker.AGENTS.glob("com.lab.*.plist"), *worker.DISABLED.glob("com.lab.*.plist")]):
        if f"{worker.php_bin(v)}:" in p.read_text(errors="replace"):
            _, _, kind, n, _ = p.name.split(".", 4)
            tasks.append(f"{'cron' if kind == 'job' else 'worker'} {n}")
    return list(sites.values()), tasks


def remove(v, f):
    sites, tasks = users(v)
    if sites or tasks:
        die(f"masih dipakai: {', '.join(sites + tasks)}")
    sh([BREW, "services", "stop", f])
    r = sh([BREW, "uninstall", f])
    if r.returncode:
        sh([BREW, "services", "start", f])  # PHP-nya masih ada: jangan tinggalkan FPM mati
        die(f"brew uninstall {f} gagal: " + (r.stderr or r.stdout).strip()[-300:])
    print(f"OK: PHP {v} dihapus")
    if phpdefault.read_default() == v:
        left = [x for x in PHPS if x != v and phpenv.php_home(x).exists()]
        if left:
            phpdefault.set_default(left[-1])
            print(f"PHP CLI default dipindah ke {left[-1]}")
        else:
            phpdefault.DEFAULT_FILE.unlink(missing_ok=True)


def install(v, f):
    if not Path(php_prefix(v)).exists():
        for i in range(3):
            if stream([BREW, "install", f]) == 0:
                break
            print("percobaan", i + 1, "gagal, ulangi...")
            time.sleep(8)
        else:
            die("brew install gagal")
    prepare_fpm(v)
    if not phpenv.restart_fpm(v):  # berkas socket saja tidak cukup: bisa sisa proses yang sudah mati
        die(f"PHP {v} terpasang, tetapi FPM-nya tidak menjawab; periksa log: /opt/homebrew/var/log/php-fpm-dev-{v}.log")
    print(f"OK: PHP {v} terpasang, FPM socket aktif. Pakai: lab site add <nama> <folder> --php {v}")


def php(a):
    if a.act == "list":
        for v in PHPS:
            ok = Path(php_prefix(v)).exists()
            ver = phpenv.php_out(v, "-r", "echo PHP_VERSION;") if ok else "-"
            print(f"{v}  terpasang={'ya' if ok else 'tidak':5} versi={ver or '?':8} fpm_socket={'ada' if phpenv.sock(v).exists() else '-'}")
        return
    # Satu kunci dengan pembaruan otomatis, `lab update apply`, dan `lab pkg`. Dipegang di sini, bukan di rotate(): `lab update` memanggilnya selagi
    # memegang kunci yang sama.
    if a.act == "rotate":
        if a.dry_run:
            return rotate(a)
        with pkglock.hold("php rotate"):
            return rotate(a)
    v = a.version
    if v not in PHPS:
        die(f"versi didukung: {', '.join(PHPS)} (8.1 dan lebih lama dinyatakan deprecated di Homebrew)")
    with pkglock.hold(f"php {a.act} {v}"):
        install(v, formula(v)) if a.act == "install" else remove(v, formula(v))
