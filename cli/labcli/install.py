"""lab appinstall / siteclone: pemasang satu klik (Laravel, WordPress) dan kloning situs."""

import json
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from labcli.core import (
    APPS_DIR,
    ENV,
    PHPS,
    die,
    lab,
    need,
    site_exists,
    stream,
    tld,
)
from labcli.dbcfg import DBPORT
from labcli.dbcore import DBNAME_RE
from labcli.dbcore import RESERVED as DB_RESERVED
from labcli.deploy import project, served
from labcli.phpenv import COMPOSER, php_binary, php_home
from labcli.projects import PROJ_KINDS, app_project, meta_of, new_name
from labcli.undo import on_failure


def set_env_kv(text, kv):
    """Tetapkan KEY=... di .env. Semua baris aktif diganti (aplikasi memakai yang TERAKHIR); bila tidak ada, contoh yang dikomentari diaktifkan;
    bila itu pun tidak ada, ditambahkan di akhir."""
    for k, v in kv.items():
        line = f"{k}=" + (v if re.fullmatch(r"[A-Za-z0-9_./:@+-]*", v) else '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"')
        key = rf"[ \t]*(?:export[ \t]+)?{re.escape(k)}[ \t]*=.*$"
        for pat, count in ((rf"^{key}", 0), (rf"^#{key}", 1)):
            text, n = re.subn(pat, lambda _, line=line: line, text, count=count, flags=re.MULTILINE)
            if n:
                break
        else:
            text = text.rstrip("\n") + f"\n{line}\n"
    return text


def write_secret(path, text):
    """Tulis berkas berisi kredensial dengan mode 0600 sejak awal."""
    path.unlink(missing_ok=True)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        f.write(text)


def db_name(site):
    """Nama database untuk sebuah situs. Aturannya lebih sempit daripada nama situs: huruf kecil, angka, garis bawah; diawali huruf."""
    n = site.replace("-", "_")
    return n if DBNAME_RE.fullmatch(n) and n not in DB_RESERVED else f"db_{n}"[:32]


def make_db(name, eng, made):
    """Buat database berikut penggunanya, catat di `made` untuk pembatalan, dan kembalikan kredensialnya."""
    need(lab("db", "create", name, "--engine", eng), "buat database")
    made.append((name, eng))
    return json.loads(need(lab("db", "creds", name, "--engine", eng), "baca kredensial"))


def dump_path(out):
    m = re.search(r"^OK: (/\S+\.sql\.gz) \(", out, re.MULTILINE)
    return Path(m.group(1)) if m else None


def rollback(dest, dbs):
    """Hapus yang baru dibuat. Dump yang selalu ditulis `lab db drop` ikut dibuang: database itu baru dibuat beberapa saat lalu."""
    n = dest.name
    if site_exists(n):
        lab("site", "remove", n)
    shutil.rmtree(dest, ignore_errors=True)
    for name, eng in dbs:
        f = dump_path(lab("db", "drop", name, "--engine", eng, inp=name + "\n").stdout)
        if f and f.name.startswith(f"{name}-{eng}-"):
            f.unlink(missing_ok=True)


# ---------------------------------------------------------------- pasang


def pick_php(v):
    if not v:
        from labcli.phpdefault import preferred_php

        v = preferred_php()
        if not v:
            die("tidak ada PHP terpasang")
    if v not in PHPS:
        die(f"versi PHP: {', '.join(PHPS)}")
    if not php_home(v).exists():
        die(f"PHP {v} belum terpasang")
    return v


def app_install(a):
    if a.kind in PROJ_KINDS:
        return app_project(a)
    n = a.name
    new_name(n)
    v = pick_php(a.php)
    dest = APPS_DIR / n
    APPS_DIR.mkdir(parents=True, exist_ok=True)
    dbs = []
    with on_failure(lambda: rollback(dest, dbs), "dibatalkan: folder dan database yang baru dibuat dibersihkan"):
        print("== database ==", flush=True)
        db = db_name(n)
        cred = make_db(db, a.db, dbs)
        kv = {"DB_HOST": "127.0.0.1", "DB_PORT": str(DBPORT[a.db]), "DB_DATABASE": db, "DB_USERNAME": cred["DB_USERNAME"], "DB_PASSWORD": cred["DB_PASSWORD"]}
        root = get_laravel(n, dest, v, kv) if a.kind == "laravel" else get_wordpress(dest, kv)
        print("== daftarkan situs ==", flush=True)
        need(lab("site", "add", n, str(root), "--php", v, *(["--wordpress"] if a.kind == "wordpress" else [])), "tambah situs")
    print(f"OK: {a.kind} terpasang di {dest}. Buka https://{n}.{tld()}" + (" dan selesaikan wizard WordPress (kredensial database sudah terisi)." if a.kind == "wordpress" else "."))


def get_laravel(n, dest, v, kv):
    php = php_binary(v)
    env = dict(ENV, COMPOSER_NO_INTERACTION="1", COMPOSER_ALLOW_SUPERUSER="0")
    print("== composer create-project laravel/laravel (bisa beberapa menit) ==", flush=True)
    for attempt in range(3):
        if not stream([php, COMPOSER, "create-project", "laravel/laravel", str(dest), "--no-interaction", "--prefer-dist"], env=env):
            break
        shutil.rmtree(dest, ignore_errors=True)
        if attempt == 2:
            die("composer create-project gagal setelah 3 percobaan (cek koneksi internet)")
        print(f"percobaan {attempt + 1} gagal, mengulang…", flush=True)
        time.sleep(4)
    ef = dest / ".env"
    if not ef.exists():
        die("composer selesai tetapi tidak membuat .env")
    write_secret(ef, set_env_kv(ef.read_text(), dict(kv, DB_CONNECTION="mysql", APP_URL=f"https://{n}.{tld()}", SESSION_DRIVER="file", CACHE_STORE="file", QUEUE_CONNECTION="sync")))
    print("== artisan migrate ==", flush=True)
    if stream([php, "artisan", "migrate", "--force"], cwd=str(dest), env=env):
        die("artisan migrate gagal")
    return dest / "public"


def get_wordpress(dest, kv):
    print("== unduh WordPress dari wordpress.org ==", flush=True)
    with tempfile.TemporaryDirectory(prefix="wp-") as tmp:
        tgz = f"{tmp}/wp.tar.gz"
        # unduhan yang macet harus berhenti sendiri: bila panel yang menghentikan (SIGKILL di batas waktu), pembatalan tidak sempat jalan
        slow = ["--connect-timeout", "20", "--speed-limit", "1000", "--speed-time", "60"]
        r = subprocess.run(["/usr/bin/curl", "-fsSL", "--retry", "4", "--retry-all-errors", *slow, "-o", tgz, "https://wordpress.org/latest.tar.gz"], env=ENV, text=True, capture_output=True)
        if r.returncode:
            die("unduh gagal: " + (r.stderr or "").strip()[-200:])
        dest.mkdir(mode=0o755)
        need(subprocess.run(["/usr/bin/tar", "-xzf", tgz, "-C", str(dest), "--strip-components=1"], text=True, capture_output=True), "ekstrak")
    text = wp_db((dest / "wp-config-sample.php").read_text(), kv)
    if text is None:
        die("wp-config-sample.php dari WordPress tidak dikenali")
    write_secret(dest / "wp-config.php", re.sub(r"'put your unique phrase here'", lambda m: "'" + secrets.token_urlsafe(48) + "'", text))
    return dest


# ---------------------------------------------------------------- wp-config.php


def wp_define(key):
    return re.compile(rf"""define\(\s*(['"]){key}\1\s*,\s*(['"])(.*?)\2\s*\)""")


def wp_get(text, key):
    m = wp_define(key).search(text)
    return m.group(3) if m else None


def wp_set(text, key, val):
    """Tetapkan sebuah konstanta wp-config.php; yang belum ada ditulis di baris pertama, sebelum WordPress dimuat."""
    line = "define( '{}', '{}' )".format(key, val.replace("\\", "\\\\").replace("'", "\\'"))
    text, n = wp_define(key).subn(lambda _: line, text)
    return text if n else re.sub(r"\A(\s*<\?php\b)", lambda m: f"{m.group(1)}\n{line};", text)


def wp_db(text, kv):
    """Arahkan wp-config.php ke database lain; None bila berkasnya tidak memakai define() biasa. Port selain 3306 (MySQL) harus ikut di DB_HOST."""
    if any(wp_get(text, k) is None for k in ("DB_NAME", "DB_USER", "DB_PASSWORD", "DB_HOST")):
        return None
    host = kv["DB_HOST"] + ("" if kv["DB_PORT"] == "3306" else ":" + kv["DB_PORT"])
    for k, v in (("DB_NAME", kv["DB_DATABASE"]), ("DB_USER", kv["DB_USERNAME"]), ("DB_PASSWORD", kv["DB_PASSWORD"]), ("DB_HOST", host)):
        text = wp_set(text, k, v)
    return text


# ---------------------------------------------------------------- kloning

# Tidak ikut disalin: riwayat git, dependensi yang dipasang ulang, log, cadangan .env, dan yang memuat jalur atau kredensial SUMBER: cache config Laravel
# (selama ada, .env diabaikan sehingga salinan bekerja di database sumber) serta penanda server dev Vite.
SKIP = (".git", "node_modules", "storage/logs/*", ".env.bak.*", "*.log", "/bootstrap/cache/*.php", "/public/hot")


# Koneksi lain di .env (log, arsip, tenant). Hanya database utama yang dibuatkan salinannya.
OTHER_DB = re.compile(
    r"^[ \t]*(?:export[ \t]+)?((?!DB_DATABASE[ \t]*=|\w*REDIS)(?:\w+_(?:DATABASE|DATABASE_URL|DB_NAME|DB_URL)|(?:DB_DATABASE|DATABASE_URL)_\w+))[ \t]*=[ \t]*[\"']?[^\s#\"']", re.MULTILINE
)


def env_get(text, key):
    m = re.findall(rf"^[ \t]*(?:export[ \t]+)?{key}[ \t]*=[ \t]*(.*?)[ \t]*$", text, re.MULTILINE)
    return m[-1].strip("\"'") if m else ""


def relink(d, out):
    """Symlink absolut ke dalam proyek sumber (mis. public/storage dari `artisan storage:link`) diarahkan ke salinannya."""
    for base, dirs, files in os.walk(out):
        for name in dirs + files:
            p = os.path.join(base, name)
            if os.path.islink(p):
                to = os.readlink(p)
                if to == str(d) or to.startswith(f"{d}/"):
                    os.unlink(p)
                    os.symlink(str(out) + to[len(str(d)) :], p)


def copy_db(srcdb, dst, eng):
    """Salin isi database sumber ke database baru lewat dump. Dump perantaranya selalu dibuang."""
    f = dump_path(need(lab("db", "dump", srcdb, "--engine", eng), "dump database sumber"))
    if f is None:
        die("dump database sumber tidak ditemukan")
    nf = f.with_name(f.name.replace(f"{srcdb}-{eng}-", f"{dst}-{eng}-", 1))  # restore hanya menerima dump bernama sesuai database tujuan
    try:
        os.rename(f, nf)
        need(lab("db", "restore", dst, "--engine", eng, "--file", str(nf)), "pulihkan ke database baru")
    finally:
        nf.unlink(missing_ok=True)


def clone_db(srcdb, eng, dst, with_db, made):
    print("== database baru untuk kloning ==", flush=True)
    new = db_name(dst)
    cred = make_db(new, eng, made)
    if with_db:
        if DBNAME_RE.fullmatch(srcdb) and lab("db", "users", srcdb, "--engine", eng).returncode == 0:
            copy_db(srcdb, new, eng)
        else:
            print("catatan: database sumber bukan database proyek lab; hanya database kosong dibuat")
    return {"DB_DATABASE": new, "DB_USERNAME": cred["DB_USERNAME"], "DB_PASSWORD": cred["DB_PASSWORD"], "DB_HOST": "127.0.0.1", "DB_PORT": str(cred.get("DB_PORT") or DBPORT.get(eng, 5432))}


def clone_env(envf, d, out, src, dst, with_db, made):
    """.env salinan: database sendiri, dan nilai yang menunjuk ke alamat atau folder sumber ikut pindah. Mengembalikan keterangan soal database."""
    text = envf.read_text()
    text = re.sub(rf"(?<![\w-]){re.escape(src)}\.{re.escape(tld())}(?![\w-]|\.\w)", f"{dst}.{tld()}", text)
    text = re.sub(rf"{re.escape(str(d))}(?=[/\"'\s]|$)", lambda _: str(out), text)
    kv = {"APP_URL": f"https://{dst}.{tld()}"} if "APP_URL=" in text else {}
    conn, srcdb = env_get(text, "DB_CONNECTION") or "mysql", env_get(text, "DB_DATABASE")
    note = "Salinan tidak memakai database server."
    if not srcdb and conn != "sqlite" and re.search(r"^[ \t]*[^#\n]*(?:\bDB_NAME|\bDB_URL|DATABASE_URL|database\.default)[\w. ]*=", text, re.MULTILINE):
        note = "PERINGATAN: pengaturan database di .env ini tidak dikenali, jadi salinan masih memakai database SUMBER. Ubah dulu sebelum dipakai."
    elif conn == "sqlite":
        note = "Database SQLite ikut tersalin sebagai berkas terpisah." if (out / "database").is_dir() else note
    elif srcdb:
        eng = "pgsql" if conn in ("pgsql", "postgres", "postgresql") else ("mysql" if env_get(text, "DB_PORT") == str(DBPORT["mysql"]) else "mariadb")
        kv |= clone_db(srcdb, eng, dst, with_db, made)
        note = "Database kloning terpisah dari sumber (.env sudah diarahkan ke database baru)."
        # URL koneksi mengalahkan DB_* di Laravel, jadi harus dimatikan
        text = re.sub(r"^([ \t]*(?:export[ \t]+)?(?:DB_URL|DATABASE_URL)[ \t]*=.*)$", lambda m: "# turned off while cloning: it pointed at the database of the source", text, flags=re.MULTILINE)
        others = ", ".join(dict.fromkeys(OTHER_DB.findall(text)))
        if others:
            note = f"PERINGATAN: database utama sudah dipisah, tetapi {others} di .env masih menunjuk ke database SUMBER. Ubah dulu sebelum dipakai."
    if re.search(r"^[ \t]*[A-Z_]+[ \t]*=[ \t]*[\"']?redis[\"']?[ \t]*$", text, re.MULTILINE):  # tanpa awalan sendiri, antrean dan cache tercampur dengan sumber
        kv |= {"REDIS_PREFIX": f"{db_name(dst)}_", "CACHE_PREFIX": f"{db_name(dst)}_cache_"}
    write_secret(envf, set_env_kv(text, kv))
    return note


def clone_wp(wc, src, dst, with_db, made):
    """wp-config.php salinan: database dan alamat sendiri. WP_HOME/WP_SITEURL mengalahkan alamat sumber yang tersimpan di database."""
    text = wc.read_text()
    srcdb, host = wp_get(text, "DB_NAME"), wp_get(text, "DB_HOST")
    if srcdb is None or host is None:
        die("wp-config.php situs sumber tidak memakai define() biasa untuk database; salinannya akan memakai database yang sama dengan sumber")
    eng = "mysql" if host.endswith(f":{DBPORT['mysql']}") else "mariadb"
    text = wp_db(text, clone_db(srcdb, eng, dst, with_db, made))
    if text is None:
        die("wp-config.php situs sumber tidak dikenali")
    for key in ("WP_HOME", "WP_SITEURL"):
        text = wp_set(text, key, f"https://{dst}.{tld()}")
    for key in ("WP_CACHE_KEY_SALT", "WP_REDIS_PREFIX"):  # cache objek di Redis: dengan awalan sumber (atau tanpa awalan), salinan membaca dan menimpa cache sumbernya
        text = wp_set(text, key, f"{db_name(dst)}_")
    write_secret(wc, text)
    return "Database kloning terpisah dari sumber (wp-config.php sudah diarahkan ke database baru)." + (
        f" Tautan di dalam isi tulisan masih memakai alamat {src}.{tld()}." if with_db else " Database itu kosong: buka situsnya untuk memulai wizard WordPress."
    )


def site_clone(a):
    src, dst = a.src, a.dst
    new_name(dst, "nama tujuan")
    d, v = project(src)
    if meta_of(d):
        die("proyek Go, Python, dan Next.js belum bisa dikloning: aplikasinya butuh port dan proses sendiri. Pasang proyek baru, lalu salin kodenya")
    root, conf, is_apache = served(src)
    out = APPS_DIR / dst
    dbs = []
    with on_failure(lambda: rollback(out, dbs), "dibatalkan: salinan dan database yang baru dibuat dibersihkan"):
        print("== salin berkas (tanpa .git, node_modules, log) ==", flush=True)
        r = subprocess.run(["/usr/bin/rsync", "-a", *(f"--exclude={x}" for x in SKIP), f"{d}/", f"{out}/"], env=ENV, text=True, capture_output=True)
        if r.returncode:
            die("salin gagal: " + (r.stderr or "").strip()[-200:])
        relink(d, out)
        note = ""
        if (out / ".env").is_file():
            note = clone_env(out / ".env", d, out, src, dst, a.with_db, dbs)
        if (out / "wp-config.php").is_file():
            note = clone_wp(out / "wp-config.php", src, dst, a.with_db, dbs)
        if not note and v:
            note = "Tidak ada .env atau wp-config.php: bila kredensial database tertulis di kode, salinan masih memakai database sumber."
        args = ["site", "add", dst, str(out / root.relative_to(d))] + (["--php", v] if v else []) + (["--apache"] if is_apache else [])
        if not is_apache and re.search(r"location ~ \\\.php\$ \{(?!\s*return 404)", conf):
            args.append("--wordpress")  # situs sumber menjalankan semua berkas .php, bukan hanya index.php
        need(lab(*args), "tambah situs")
    guard = [what for pat, what in ((r"^\s*auth_basic\s+(?!off)", "kata sandi dasar"), (r"^\s*deny\s+all;", "batas IP")) if re.search(pat, conf, re.MULTILINE)]
    if guard:
        print(f"catatan: {' dan '.join(guard)} situs sumber TIDAK ikut disalin; atur lagi di tab Akses situs {dst}")
    print(f"OK: {src} dikloning ke {dst} ({out}). Buka https://{dst}.{tld()}. {note}".rstrip())
