"""macpanel appinstall / siteclone: one-click installer (Laravel, WordPress) and cloning of sites."""

import json
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from labcli import isolaterec, previewrec, servicekeys, waf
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


def php_quoted(v):
    return v if re.fullmatch(r"[A-Za-z0-9_./:@+-]*", v) else '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'


def set_env_kv(text, kv, quoted=php_quoted):
    """Set KEY=... in .env. All active lines are replaced (applications use the LAST one); when there are none, a commented example is activated; when that is
    missing too, it is added at the end. quoted: how this kind of project writes a value (appenv.quoted for an app that is not PHP)."""
    for k, v in kv.items():
        line = f"{k}={quoted(v)}"
        key = rf"[ \t]*(?:export[ \t]+)?{re.escape(k)}[ \t]*=.*$"
        for pat, count in ((rf"^{key}", 0), (rf"^#{key}", 1)):
            text, n = re.subn(pat, lambda _, line=line: line, text, count=count, flags=re.MULTILINE)
            if n:
                break
        else:
            text = text.rstrip("\n") + f"\n{line}\n"
    return text


def write_secret(path, text):
    """Write a file that contains credentials with mode 0600 from the start."""
    path.unlink(missing_ok=True)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8", errors="surrogateescape") as f:
        f.write(text)


def db_name(site):
    """Database name for a site. The rules are narrower than for a site name: lower-case letters, digits, underscore; starts with a letter."""
    n = site.replace("-", "_")
    return n if DBNAME_RE.fullmatch(n) and n not in DB_RESERVED else f"db_{n}"[:32]


def make_db(name, eng, made):
    """Create a database with its user, record it in `made` for an undo, and return its credentials."""
    need(lab("db", "create", name, "--engine", eng), "buat database")
    made.append((name, eng))
    return json.loads(need(lab("db", "creds", name, "--engine", eng), "baca kredensial"))


def dump_path(out):
    m = re.search(r"^OK: (/\S+\.sql\.gz) \(", out, re.MULTILINE)
    return Path(m.group(1)) if m else None


def rollback(dest, dbs):
    """Delete what was just created. The dump that `macpanel db drop` always writes is removed too: the database was only made a moment ago."""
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
        # a stuck download must stop by itself: when the panel stops it (SIGKILL at the time limit), the undo gets no chance to run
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


WP_ANY = re.compile(r"""define\(\s*(['"])(\w+)\1\s*,\s*(['"])(.*?)\3\s*\)""")


def wp_get(text, key):
    m = wp_define(key).search(text)
    return m.group(3) if m else None


def wp_set(text, key, val):
    """Set a constant in wp-config.php; one that does not exist yet is written on the first line, before WordPress is loaded."""
    line = "define( '{}', '{}' )".format(key, val.replace("\\", "\\\\").replace("'", "\\'"))
    text, n = wp_define(key).subn(lambda _: line, text)
    return text if n else re.sub(r"\A(\s*<\?php\b)", lambda m: f"{m.group(1)}\n{line};", text)


def wp_db(text, kv):
    """Point wp-config.php to another database; None when the file does not use plain define(). A port other than 3306 (MySQL) must be part of DB_HOST."""
    if any(wp_get(text, k) is None for k in ("DB_NAME", "DB_USER", "DB_PASSWORD", "DB_HOST")):
        return None
    host = kv["DB_HOST"] + ("" if kv["DB_PORT"] == "3306" else ":" + kv["DB_PORT"])
    for k, v in (("DB_NAME", kv["DB_DATABASE"]), ("DB_USER", kv["DB_USERNAME"]), ("DB_PASSWORD", kv["DB_PASSWORD"]), ("DB_HOST", host)):
        text = wp_set(text, k, v)
    return text


# ---------------------------------------------------------------- cloning

# Not copied: git history, dependencies that are installed again, logs, .env backups, and whatever contains paths or credentials of the SOURCE: the config cache
# of Laravel (while it exists, .env is ignored, so the copy would work on the database of the source), the same thing of Symfony (.env.local.php), and the marker
# of the Vite dev server.
SKIP = (".git", "node_modules", "storage/logs/*", ".env.bak.*", ".env*.php", "*.log", "/bootstrap/cache/*.php", "/public/hot")
SAMPLES = (".env.example", ".env.dist", ".env.sample")  # what a project ships as an example; the first one that exists counts


# Other connections in .env (logs, archive, tenant). Only the main database gets a copy.
OTHER_DB = re.compile(
    r"^[ \t]*(?:export[ \t]+)?((?!DB_DATABASE[ \t]*=|\w*REDIS)(?:\w+_(?:DATABASE|DATABASE_URL|DB_NAME|DB_URL)|(?:DB_DATABASE|DATABASE_URL)_\w+))[ \t]*=[ \t]*[\"']?[^\s#\"']", re.MULTILINE
)


DB_URLS = re.compile(r"^([ \t]*(?:export[ \t]+)?(?:DB_URL|DATABASE_URL)[ \t]*=.*)$", re.MULTILINE)
DB_URL_OFF = "# turned off while cloning: it pointed at the database of the source"
DB_KEYS = ("DB_HOST", "DB_PORT", "DB_DATABASE", "DB_USERNAME", "DB_PASSWORD")
DB_LINK = re.compile(r"(?:\w+_)?(?:DB_DATABASE|DB_NAME|DB_URL|DATABASE_URL)|database\.\w+\.database")


def read_env(p):
    """An .env file can hold bytes that are not UTF-8; they go through unchanged."""
    return p.read_text(encoding="utf-8", errors="surrogateescape")


def env_get(text, key):
    m = re.findall(rf"^[ \t]*(?:export[ \t]+)?{key}[ \t]*=[ \t]*(.*?)[ \t]*$", text, re.MULTILINE)
    return m[-1].strip("\"'") if m else ""


def relink(d, out):
    """Absolute symlinks into the source project (e.g. public/storage from `artisan storage:link`) are pointed to the copy."""
    for base, dirs, files in os.walk(out):
        for name in dirs + files:
            p = os.path.join(base, name)
            if os.path.islink(p):
                to = os.readlink(p)
                if to == str(d) or to.startswith(f"{d}/"):
                    os.unlink(p)
                    os.symlink(str(out) + to[len(str(d)) :], p)


def copy_db(srcdb, dst, eng):
    """Copy the content of the source database to the new database through a dump. The intermediate dump is always removed."""
    f = dump_path(need(lab("db", "dump", srcdb, "--engine", eng), "dump database sumber"))
    if f is None:
        die("dump database sumber tidak ditemukan")
    nf = f.with_name(f.name.replace(f"{srcdb}-{eng}-", f"{dst}-{eng}-", 1))  # restore only accepts a dump named after the target database
    try:
        os.rename(f, nf)
        # its schedules (EVENT) send email and bill customers just like the site does, and they would start the moment they are loaded
        out = need(lab("db", "restore", dst, "--engine", eng, "--file", str(nf), "--events-off"), "pulihkan ke database baru")
    finally:
        nf.unlink(missing_ok=True)
    for ln in out.splitlines():
        if ln.startswith("OK: jadwal "):
            print(ln, flush=True)


def clone_db(srcdb, eng, dst, with_db, made):
    """The new database, filled when that was asked for and possible. Returns its DB_* values and whether it is filled."""
    print("== database baru untuk kloning ==", flush=True)
    new = db_name(dst)
    cred = make_db(new, eng, made)
    filled = with_db and DBNAME_RE.fullmatch(srcdb) is not None and lab("db", "users", srcdb, "--engine", eng).returncode == 0
    if filled:
        copy_db(srcdb, new, eng)
    elif with_db:
        print("catatan: database sumber bukan database proyek MacPanel; hanya database kosong dibuat")
    kv = {"DB_DATABASE": new, "DB_USERNAME": cred["DB_USERNAME"], "DB_PASSWORD": cred["DB_PASSWORD"], "DB_HOST": "127.0.0.1", "DB_PORT": str(cred.get("DB_PORT") or DBPORT.get(eng, 5432))}
    return kv, filled


def moved(text, d, out, src, dst):
    """Values that point to the address or the folder of the source move with the copy."""
    text = re.sub(rf"(?<![\w-]){re.escape(src)}\.{re.escape(tld())}(?![\w-]|\.\w)", f"{dst}.{tld()}", text)
    return re.sub(rf"{re.escape(str(d))}(?=[/\"'\s]|$)", lambda _: str(out), text)


def listed(keys):
    """The panel masks words of 40 characters and more in the output of a job, so a very long name is shortened."""
    return ", ".join(k if len(k) < 40 else f"{k[:20]}…{k[-16:]}" for k in keys)


def still_on(file, keys, say):
    say(f"PERINGATAN: kunci ini tidak dikenali kegunaannya dan masih aktif di {file}: {listed(keys)}. Periksa sebelum salinannya dipakai.")


def quieted(text, f, out, say):
    """The text of an .env file of the copy without the keys of outside services. Only their names are said."""
    r, file = servicekeys.empty(text, (f.parent / "artisan").is_file()), f.relative_to(out)
    if r.gone:
        say(f"OK: kunci layanan luar dikosongkan di {file}: {listed(r.gone)}")
    if r.muted:
        say(f"OK: pengiriman email dimatikan di {file}: {listed(r.muted)}")
    if r.left:
        still_on(file, r.left, say)
    return r.text


def own_prefix(text, dst):
    """Without a prefix of its own in Redis, the queue and the cache mix with the source: its worker would run the jobs of the copy, with keys that work."""
    if re.search(r"^[ \t]*[A-Z_]+[ \t]*=[ \t]*[\"']?redis[\"']?[ \t]*$", text, re.MULTILINE):
        return {"REDIS_PREFIX": f"{db_name(dst)}_", "CACHE_PREFIX": f"{db_name(dst)}_cache_"}
    return {}


def clone_env(envf, d, out, src, dst, with_db, made, say=print):
    """.env of the copy: its own database, no keys of outside services, and values that point to the address or folder of the source move with it. Returns a
    note about the database."""
    text = moved(read_env(envf), d, out, src, dst)
    kv = {"APP_URL": f"https://{dst}.{tld()}"} if "APP_URL=" in text else {}
    conn, srcdb = env_get(text, "DB_CONNECTION") or "mysql", env_get(text, "DB_DATABASE")
    note = "Salinan tidak memakai database server."
    if not srcdb and conn != "sqlite" and re.search(r"^[ \t]*[^#\n]*(?:\bDB_NAME|\bDB_URL|DATABASE_URL|database\.default)[\w. ]*=", text, re.MULTILINE):
        note = "PERINGATAN: pengaturan database di .env ini tidak dikenali, jadi salinan masih memakai database SUMBER. Ubah dulu sebelum dipakai."
    elif conn == "sqlite":
        note = "Database SQLite ikut tersalin sebagai berkas terpisah." if (out / "database").is_dir() else note
    elif srcdb:
        eng = "pgsql" if conn in ("pgsql", "postgres", "postgresql") else ("mysql" if env_get(text, "DB_PORT") == str(DBPORT["mysql"]) else "mariadb")
        kv |= clone_db(srcdb, eng, dst, with_db, made)[0]
        note = "Database kloning terpisah dari sumber (.env sudah diarahkan ke database baru)."
        # a connection URL overrides DB_* in Laravel, so it must be turned off
        text = DB_URLS.sub(DB_URL_OFF, text)
        others = ", ".join(dict.fromkeys(OTHER_DB.findall(text)))
        if others:
            note = f"PERINGATAN: database utama sudah dipisah, tetapi {others} di .env masih menunjuk ke database SUMBER. Ubah dulu sebelum dipakai."
    kv |= own_prefix(text, dst)
    write_secret(envf, quieted(set_env_kv(text, kv), envf, out, say))
    return note


def env_files(out):
    """The other .env files of the copy, such as .env.production, .env.local and docker/app.env. The ones in vendor come with a package and hold examples."""
    found = []
    for base, dirs, files in os.walk(out):
        dirs[:] = [x for x in dirs if x != "vendor"]
        found += [Path(base) / f for f in files if f.startswith(".env") or f.endswith(".env")]
    return sorted(f for f in found if f != out / ".env" and f.is_file())


def clone_env_rest(d, out, src, dst, say):
    """Some frameworks read these instead of .env, or on top of it, so they get the same treatment. A database other than the one that was copied is only
    named. Returns whether there were any."""
    was, now = (read_env(p / ".env") if (p / ".env").is_file() else "" for p in (d, out))
    main, own, linked, files = env_get(was, "DB_DATABASE"), {k: env_get(now, k) for k in DB_KEYS}, [], env_files(out)
    for f in files:
        old = read_env(f)
        text = moved(old, d, out, src, dst)
        if main and main != own["DB_DATABASE"] and env_get(text, "DB_DATABASE") == main:
            present = {name for name, *_ in servicekeys.entries(text)}
            text = set_env_kv(DB_URLS.sub(DB_URL_OFF, text), {k: v for k, v in own.items() if k in present})
        if f.name not in SAMPLES:
            text = set_env_kv(text, own_prefix(text, dst))
        links = [value for name, value, *_ in servicekeys.entries(text) if value and DB_LINK.fullmatch(name)]
        if f.name not in SAMPLES and env_get(text, "DB_CONNECTION") != "sqlite" and any(v != own["DB_DATABASE"] for v in links):
            linked.append(str(f.relative_to(out)))
        text = quieted(text, f, out, say)
        if text != old:
            write_secret(f, text)
    if linked:
        say(f"PERINGATAN: pengaturan database di {', '.join(linked)} tidak diubah dan bisa masih menunjuk ke database SUMBER. Ubah dulu sebelum dipakai.")
    return bool(files)


def is_wordpress(*folders):
    return any((p / x).exists() for p in folders for x in ("wp-config.php", "wp-includes", "wp/wp-includes"))


def clone_wp(wc, src, dst, with_db, made, say=print):
    """wp-config.php of the copy: its own database and address. WP_HOME/WP_SITEURL override the address of the source that is stored in the database. Returns a
    note about the database, and whether it holds the contents of the source."""
    text = read_env(wc)
    srcdb, host = wp_get(text, "DB_NAME"), wp_get(text, "DB_HOST")
    if srcdb is None or host is None:
        die("wp-config.php situs sumber tidak memakai define() biasa untuk database; salinannya akan memakai database yang sama dengan sumber")
    eng = "mysql" if host.endswith(f":{DBPORT['mysql']}") else "mariadb"
    kv, filled = clone_db(srcdb, eng, dst, with_db, made)
    text = wp_db(text, kv)
    if text is None:
        die("wp-config.php situs sumber tidak dikenali")
    keys = [m.group(2) for m in WP_ANY.finditer(text) if servicekeys.kind(m.group(2), m.group(4))]
    if keys:
        still_on(wc.name, keys, say)
    for key in ("WP_HOME", "WP_SITEURL"):
        text = wp_set(text, key, f"https://{dst}.{tld()}")
    for key in ("WP_CACHE_KEY_SALT", "WP_REDIS_PREFIX"):  # object cache in Redis: with the source's prefix (or none), the copy reads and overwrites that cache
        text = wp_set(text, key, f"{db_name(dst)}_")
    write_secret(wc, text)
    return "Database kloning terpisah dari sumber (wp-config.php sudah diarahkan ke database baru)." + (
        f" Tautan di dalam isi tulisan masih memakai alamat {src}.{tld()}." if filled else " Database itu kosong: buka situsnya untuk memulai wizard WordPress."
    ), filled


def site_clone(a):
    src, dst = a.src, a.dst
    previewrec.refuse(src)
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
        note, told, new_root = "", [], out / root.relative_to(d)
        say, has_env, wp_data = told.append, (out / ".env").is_file(), is_wordpress(out, new_root)
        if has_env:
            note = clone_env(out / ".env", d, out, src, dst, a.with_db, dbs, say)
        has_env = clone_env_rest(d, out, src, dst, say) or has_env
        if (out / "wp-config.php").is_file():
            note, wp_data = clone_wp(out / "wp-config.php", src, dst, a.with_db, dbs, say)
        elif v and not has_env and not wp_data:
            say("PERINGATAN: salinan ini tidak punya .env, jadi tidak ada kunci yang dikosongkan. Kunci email, pembayaran, dan layanan lain yang tertulis di kode masih aktif.")
        if wp_data:
            say(
                "PERINGATAN: plugin email dan pembayaran WordPress masih aktif di salinan ini, karena kuncinya ada di database, dan jadwalnya bisa berjalan walau situsnya tidak"
                " Anda buka. Jeda situs ini sekarang, ganti nama folder wp-content/plugins supaya semua plugin mati, lalu aktifkan lagi. Langkah lengkapnya ada di panduan Website."
            )
        if not note and v:
            note = "Tidak ada .env atau wp-config.php: bila kredensial database tertulis di kode, salinan masih memakai database sumber."
        args = ["site", "add", dst, str(new_root)] + (["--php", v] if v else []) + (["--apache"] if is_apache else [])
        if not is_apache and re.search(r"location ~ \\\.php\$ \{(?!\s*return 404)", conf):
            args.append("--wordpress")  # the source site runs all .php files, not only index.php
        need(lab(*args), "tambah situs")
        try:
            if waf.follow_public(src, dst):
                say(f"OK: alamat publik {dst} meminta kata sandi")
        except (waf.Problem, OSError) as e:
            die(f"kata sandi alamat publik situs sumber tidak bisa disalin: {e}")
        waf.follow_forms(src, dst)
        if isolaterec.owner(d):  # what somebody may have left in that folder came along
            need(lab("isolate", "on", dst), "isolasi situs")
    guard = [what for pat, what in ((r"^\s*auth_basic\s+(?!off)", "kata sandi dasar"), (r"^\s*deny\s+all;", "batas IP")) if re.search(pat, conf, re.MULTILINE)]
    if guard:
        print(f"catatan: {' dan '.join(guard)} situs sumber TIDAK ikut disalin; atur lagi di tab Akses situs {dst}")
    for ln in sorted(told, key=lambda x: x.startswith("PERINGATAN")):  # the panel shows the last few of these lines on top
        print(ln)
    print(f"OK: {src} dikloning ke {dst} ({out}). Buka https://{dst}.{tld()}. {note}".rstrip())
