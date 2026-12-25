"""Fondasi bersama: jalur, lingkungan, die/sh/stream/lab, validator situs. Tidak mengimpor modul domain."""

import os
import re
import subprocess
import sys
from pathlib import Path
from typing import NoReturn

HOME = Path.home()


ROOT = Path(os.environ.get("MACPANEL_HOME") or (HOME / "MacPanel"))


OPS = ROOT / "server"


def tld():
    """Akhiran domain lokal yang berlaku (berkas server/tld; bawaan 'lab'). Selama migrasi nama lama ikut lewat active_tlds()."""
    try:
        v = (OPS / "tld").read_text().strip().lower()
    except OSError:
        return "lab"
    return v if re.fullmatch(r"[a-z]([a-z0-9-]{0,18}[a-z0-9])?(\.[a-z]([a-z0-9-]{0,18}[a-z0-9])?){0,2}", v) else "lab"


def active_tlds():
    """Akhiran yang sedang dilayani: yang utama dan (selama migrasi) yang lama (server/tld-old)."""
    out = [tld()]
    try:
        old = (OPS / "tld-old").read_text().strip().lower()
    except OSError:
        return out
    return out + [old] if old and old != out[0] and re.fullmatch(r"[a-z][a-z0-9.-]{0,39}", old) else out


BREW = "/opt/homebrew/bin/brew"


MISE = "/opt/homebrew/bin/mise"


# Angka dari ps, sysctl, dan top dibaca sebagai teks, sedangkan locale Jerman, Prancis, atau Brasil menulis "0,3". Berlaku untuk semua proses anak,
# juga yang dijalankan tanpa ENV. LC_ALL mengalahkan semua LC_* yang lain, jadi nilainya dipindah ke LANG dan LC_* yang tadinya kalah dibuang.
if os.environ.get("LC_ALL"):
    os.environ["LANG"] = os.environ["LC_ALL"]
    for _k in [k for k in os.environ if k.startswith("LC_")]:
        del os.environ[_k]
os.environ["LC_NUMERIC"] = "C"


ENV = dict(os.environ, PATH="/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin", HOMEBREW_NO_AUTO_UPDATE="1", HOMEBREW_CURL_RETRIES="5")


PHP_BASE = ["8.2", "8.3", "8.4", "8.5"]
PHP_MIN = (8, 2)
BREW_OPT = "/opt/homebrew/opt"


def php_series_at(path):
    """Seri (mayor.minor) dari sebuah keg Homebrew, mis. /opt/homebrew/opt/php -> .../Cellar/php/8.6.0 -> '8.6'. None bila tak terbaca."""
    try:
        name = os.path.realpath(path).rstrip("/").split("/")[-1]
    except OSError:
        return None
    m = re.match(r"^(\d+)\.(\d+)", name)
    return f"{m.group(1)}.{m.group(2)}" if m else None


def latest_php_series(opt=BREW_OPT):
    """Seri yang saat ini dipegang formula `php` (yang terbaru). Formula ini berpindah seri saat PHP baru rilis."""
    return php_series_at(f"{opt}/php")


def phps(opt=BREW_OPT):
    """Semua seri PHP yang dikenal: daftar dasar, php@X.Y yang terpasang, dan seri formula `php`. Terurut menurut angka, minimal 8.2."""
    found = set(PHP_BASE)
    try:
        for n in os.listdir(opt):
            m = re.fullmatch(r"php@(\d+\.\d+)", n)
            if m:
                found.add(m.group(1))
    except OSError:
        pass
    cur = latest_php_series(opt)
    if cur:
        found.add(cur)
    key = lambda v: tuple(int(x) for x in v.split("."))  # noqa: E731
    return sorted((v for v in found if key(v) >= PHP_MIN), key=key)


PHPS = phps()


SITES = OPS / "nginx/sites"


PROTECTED = {"home", "nginx", "db", "kuma", "stats", "hello", "panel"}


def formula(v, opt=BREW_OPT):
    """Nama formula Homebrew untuk seri v. `php@v` bila ada (terpasang atau seri sudah dilepas Homebrew); `php` hanya untuk seri terbaru."""
    # Homebrew membuat alias php@X.Y -> formula php untuk seri terbaru; itu bukan formula berversi sungguhan.
    try:
        real = os.path.realpath(f"{opt}/php@{v}").split("/")
    except OSError:
        real = []
    if len(real) >= 2 and real[-2] == f"php@{v}":
        return f"php@{v}"
    return "php" if v == latest_php_series(opt) else f"php@{v}"


def du_kb(path, timeout=40):
    try:
        r = subprocess.run(["/usr/bin/du", "-sk", str(path)], capture_output=True, text=True, timeout=timeout)
        return int(r.stdout.split()[0]) if r.stdout.strip() else None
    except (subprocess.TimeoutExpired, ValueError, IndexError):
        return None


APPS_DIR = ROOT / "wwwroot"


LABBIN = str(OPS / "scripts/lab")


CHILD_GRACE = 15  # seconds; shorter than StopGrace in internal/core/runner.go, after which the panel ends the whole group


def run_child(cmd, inp=None, timeout=None, **kw):
    """subprocess.run, except when we are told to stop (Ctrl+C, a job that ran out of time). The child got the same signal and may be undoing
    its own work, so it gets time to finish. subprocess.run would SIGKILL it at once and leave half a site behind."""
    with subprocess.Popen(cmd, **kw) as p:
        try:
            out, err = p.communicate(inp, timeout=timeout)
        except subprocess.TimeoutExpired:
            p.kill()
            raise
        except BaseException:
            try:
                p.communicate(timeout=CHILD_GRACE)
            except subprocess.TimeoutExpired:
                p.kill()
            raise
    return subprocess.CompletedProcess(cmd, p.returncode, out, err)


def lab(*args, inp=None, timeout=900):
    pipe = subprocess.PIPE
    return run_child([LABBIN, *args], inp, timeout, env=ENV, text=True, stdin=None if inp is None else pipe, stdout=pipe, stderr=pipe)


def need(r, what):
    if r.returncode:
        die(f"{what} gagal: " + ((r.stderr or r.stdout).strip()[-300:] or "tanpa pesan"))
    return r.stdout


def site_exists(n):
    return (OPS / "nginx/sites" / f"{n}.conf").exists() or (OPS / "nginx/sites" / f"{n}.conf.disabled").exists()


UID = os.getuid()


def tail_file(path, n, limit=1 << 20):
    """n baris terakhir sebuah log sebagai teks. Hanya ekornya yang dibaca (paling banyak `limit` byte): log yang membengkak sampai gigabyte
    tidak boleh ikut dimuat ke memori hanya untuk menampilkan 60 baris."""
    with open(path, "rb") as fh:
        size = fh.seek(0, os.SEEK_END)
        fh.seek(max(0, size - limit))
        lines = fh.read().decode(errors="replace").splitlines()
    if size > limit and len(lines) > 1:
        lines = lines[1:]  # potongan baris di awal jendela
    return "\n".join(lines[-max(1, n) :])


def die(m, code=1) -> NoReturn:
    print("lab:", m, file=sys.stderr)
    sys.exit(code)


def sh(cmd, check=False, **kw):
    """Jalankan perintah (list, tanpa shell). Mengembalikan CompletedProcess; check=True menghentikan program bila gagal."""
    env = kw.pop("env", ENV)
    capture = kw.pop("capture", True)
    r = subprocess.run(cmd, env=env, text=True, capture_output=capture, **kw)
    if check and r.returncode:
        die(f"{' '.join(cmd[:3])} gagal: {(r.stderr or r.stdout).strip()[-300:]}")
    return r


def stream(cmd, cwd=None, env=None, stdin=None):
    """Jalankan perintah dengan keluaran langsung ke terminal; mengembalikan kode keluar."""
    sys.stdout.flush()  # di job panel stdout berupa pipa: tanpa ini teks kita muncul SESUDAH keluaran perintahnya
    return run_child(cmd, env=env or ENV, cwd=cwd, stdin=stdin).returncode
