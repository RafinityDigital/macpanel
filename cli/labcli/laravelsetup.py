"""macpanel laravel status|setup: take a freshly cloned or copied Laravel project to the point where it opens.

Every step looks before it acts, so running it again does no harm: an existing .env is not overwritten, a filled-in APP_KEY is not replaced, and
DB_* values the owner filled in are left alone.
"""

import json
import re
import subprocess
import time

from labcli import dbaccess, isolaterun, previewrec
from labcli.core import ENV, die, lab, tld
from labcli.dbcfg import DBPORT
from labcli.deploy import node_pm, only_one, pkg_script, project, run_step
from labcli.install import SAMPLES, db_name, dump_path, make_db, set_env_kv, write_secret
from labcli.phpenv import php_binary
from labcli.public import dump
from labcli.undo import on_failure

DB_KEYS = ("DB_CONNECTION", "DB_HOST", "DB_PORT", "DB_DATABASE", "DB_USERNAME", "DB_PASSWORD")
ENGINES = ("mariadb", "mysql", "pgsql")
LOCAL = ("127.0.0.1", "localhost", "::1")


def read(p):
    try:
        return p.read_text(errors="replace")
    except OSError:
        return ""


def value(text, key):
    """The value Laravel uses: the last active line, without quotes or a trailing comment."""
    m = re.findall(rf"^[ \t]*(?:export[ \t]+)?{key}[ \t]*=[ \t]*(.*?)[ \t]*$", text, re.MULTILINE)
    v = m[-1] if m else ""
    if v[:1] in ("'", '"'):
        return v[1:].split(v[0], 1)[0]
    return re.split(r"(?:^|\s)#", v, maxsplit=1)[0].strip()


def sample(d):
    """The project's own .env example; a link that leads outside the folder is ignored so no other file on this Mac gets copied."""
    return next((d / f for f in SAMPLES if (d / f).is_file() and d in (d / f).resolve().parents), None)


def engine(text):
    """Engine for DB_CONNECTION; "" when it is not one the panel manages."""
    conn = value(text, "DB_CONNECTION") or "mysql"
    if conn == "mysql":
        return "mysql" if value(text, "DB_PORT") == str(DBPORT["mysql"]) else "mariadb"
    return conn if conn in ENGINES or conn == "sqlite" else ""


def database(d, text, example):
    """dict(state, engine, name). done: the database exists. todo: not filled in, we may create one. own: filled in by the owner, not touched."""
    eng, name = engine(text), value(text, "DB_DATABASE")
    row = lambda state: dict(state=state, engine=eng, name=name)
    if value(text, "DB_URL") or value(text, "DATABASE_URL") or not eng:
        return row("own")
    if eng == "sqlite":
        name = name or "database/database.sqlite"
        return row("done" if (d / name).exists() else "todo")
    if (value(text, "DB_HOST") or "127.0.0.1") not in LOCAL:
        return row("own")
    untouched = all(value(text, k) == value(example, k) for k in DB_KEYS)
    if not name or (untouched and not value(text, "DB_PASSWORD")):
        return row("todo")
    if re.fullmatch(r"[a-z][a-z0-9_]{0,31}", name) and lab("db", "users", name, "--engine", eng).returncode == 0:
        return row("done")
    return row("todo" if untouched else "own")


def elsewhere(text):
    """The database in .env is on another server. It may be production, so setting up a copy of the project must not change its tables."""
    url = value(text, "DB_URL") or value(text, "DATABASE_URL")
    if url:
        m = re.match(r"[a-z0-9+.-]+://(?:[^/]*@)?\[?([^/:\]?#]*)", url, re.IGNORECASE)
        host = m.group(1) if m else "?"
    else:
        host = "" if engine(text) == "sqlite" else value(text, "DB_HOST")
    return bool(host) and host.lower() not in LOCAL and not host.startswith("/")


def migrations(d, v):
    """done when every migration has run. An error (no migrations table yet, database unreachable) counts as not done."""
    try:
        argv, env = isolaterun.guarded(d, [php_binary(v), "artisan", "migrate:status", "--no-interaction", "--no-ansi"], ENV)
        r = subprocess.run(argv, cwd=str(d), env=env, text=True, capture_output=True, timeout=30, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return "todo"
    return "todo" if r.returncode or re.search(r"\bPending\b|^\|\s*No\b", r.stdout, re.MULTILINE) else "done"


def laravel(site):
    previewrec.refuse(site)
    d, v = project(site)
    if not v or not (d / "artisan").is_file():
        die("situs ini bukan proyek Laravel yang dilayani PHP")
    return d, v


def state(d, v):
    """[(step, dict(state=...))] in the order they run. wait: waits for an earlier step."""
    text, ex = read(d / ".env"), sample(d)
    has_env, vendor = (d / ".env").exists(), (d / "vendor/autoload.php").exists()
    db = database(d, text or read(ex) if ex or text else "", read(ex) if ex else "") if has_env or ex else dict(state="wait", engine="", name="")
    if not has_env and db["state"] == "done" and db["engine"] != "sqlite":
        db["state"] = "todo"  # the name in the example happens to match a database that already exists
    key = "done" if value(text, "APP_KEY") else "todo"
    ready = has_env and vendor and key == "done" and db["state"] != "todo"
    return [
        ("env", dict(state="done" if has_env else "todo" if ex else "missing", file=ex.name if ex else "")),
        ("database", db),
        ("composer", dict(state="done" if vendor else "todo")),
        ("key", dict(state=key)),
        ("migrate", dict(state="own" if has_env and elsewhere(text) else migrations(d, v) if ready else "wait")),
        ("storage", dict(state="done" if storage_linked(d) else "todo")),
    ]


def storage_linked(d):
    """A link to storage/app/public is fine even if that folder does not exist yet: Laravel creates it on the first upload."""
    p = d / "public/storage"
    return p.exists() or (p.is_symlink() and d in p.resolve().parents)


def needs_build(d):
    """Laravel with Vite shows an error page until its assets have been built once."""
    return bool(node_pm(d) and pkg_script(d, "build") and not (d / "public/build/manifest.json").exists())


def status(a):
    d, v = laravel(a.site)
    rows = state(d, v)
    print(dump(dict(site=a.site, php=v, steps=[dict(id=i, **r) for i, r in rows], ready=all(r["state"] in ("done", "own") for _, r in rows), build=needs_build(d))))


# ---------------------------------------------------------------- run


def write_env(site, d):
    ex = sample(d)
    if ex is None:
        die("tidak ada .env maupun .env.example di proyek ini. Buat dulu berkasnya di tab .env, lalu ulangi")
    write_secret(d / ".env", set_env_kv(read(ex), {"APP_URL": f"https://{site}.{tld()}"}))
    print(f"-- .env dibuat dari {ex.name}")


def new_db(site, eng, only=None):
    """(name, credentials, created?). A database with the same name is only used while it is empty: one with data may belong to another project. Its password goes into
    .env, so who may not manage that database (only, see dbaccess.py) does not get it either way."""
    n = db_name(site)
    if lab("db", "users", n, "--engine", eng).returncode:
        return n, make_db(n, eng, []), True
    dbaccess.need(only, eng, n)
    try:
        size = json.loads(lab("db", "sizes").stdout)[eng].get(n, 0)
    except (ValueError, KeyError):
        size = 1
    r = lab("db", "creds", n, "--engine", eng)
    if size or r.returncode:
        die(f"database '{n}' sudah ada di {eng} dan bukan database kosong, jadi tidak dipakai. Isi sendiri DB_* di tab .env, lalu ulangi")
    return n, json.loads(r.stdout), False


def drop_new(n, eng):
    """Take away a database that was made a moment ago, together with the dump that dropping it always leaves."""
    f = dump_path(lab("db", "drop", n, "--engine", eng, inp=n + "\n").stdout)
    if f and f.name.startswith(f"{n}-{eng}-"):
        f.unlink(missing_ok=True)


def make_database(site, d, want, made_env, only):
    text = read(d / ".env")
    eng = want or engine(text)
    if eng == "sqlite":
        f = d / (value(text, "DB_DATABASE") or "database/database.sqlite")
        if d not in f.resolve().parents:
            die("berkas SQLite di .env ada di luar folder proyek; buat sendiri dulu")
        f.parent.mkdir(parents=True, exist_ok=True)
        f.touch(0o600)
        print("-- berkas SQLite dibuat")
        return
    n, cred, fresh = new_db(site, eng, only)

    # without its lines in .env, the new database would only get in the way of the next attempt
    with on_failure(lambda: drop_new(n, eng) if fresh else None, "dibatalkan: database yang baru dibuat dihapus lagi"):
        kv = {k: str(cred.get(k) or "") for k in ("DB_USERNAME", "DB_PASSWORD")}
        kv |= {"DB_CONNECTION": "pgsql" if eng == "pgsql" else "mysql", "DB_HOST": "127.0.0.1", "DB_PORT": str(cred.get("DB_PORT") or DBPORT.get(eng, 5432)), "DB_DATABASE": n}
        if not made_env:
            write_secret(d / f".env.bak.{time.strftime('%Y%m%d-%H%M%S')}", text)
        write_secret(d / ".env", set_env_kv(text, kv))
    print(f"-- database {n} ({eng}) {'dibuat' if fresh else 'yang masih kosong dipakai'} dan ditulis ke .env")


def make_key(d, v):
    text = read(d / ".env")
    if not re.search(r"^APP_KEY=", text, re.MULTILINE):  # artisan only fills in an existing line, and exits 0 when it finds none
        write_secret(d / ".env", text.rstrip("\n") + "\nAPP_KEY=\n")
    return run_step("artisan_key", d, v) and bool(value(read(d / ".env"), "APP_KEY"))


def setup(a):
    site = a.site
    d, v = laravel(site)
    with only_one(site):
        made_env = False
        for step in ("env", "database", "composer", "key", "migrate", "storage"):
            row = dict(state(d, v))[step]
            if step == "migrate" and row["state"] != "own":
                row = dict(state="todo")  # always run: artisan itself knows what is left
            if row["state"] in ("done", "own"):
                print(f"== {step}: {'sudah' if row['state'] == 'done' else 'diatur sendiri, tidak diubah'} ==", flush=True)
                continue
            if step in ("env", "database"):
                print(f"== {step} ==", flush=True)
            if step == "env":
                write_env(site, d)
                made_env = True
            elif step == "database":
                make_database(site, d, a.db, made_env, a.only_db)
            elif not (make_key(d, v) if step == "key" else run_step({"composer": "composer_install", "migrate": "artisan_migrate", "storage": "artisan_storage_link"}[step], d, v)):
                die(f"berhenti di langkah '{step}'. Yang sudah selesai tidak diulang: perbaiki sebabnya, lalu jalankan lagi")
    print("OK: proyek Laravel siap. Berikutnya: jalankan install dan build di tab Deploy supaya tampilannya muncul" if needs_build(d) else f"OK: proyek Laravel siap. Buka https://{site}.{tld()}")


def run(a):
    if a.act == "status":
        return status(a)
    return setup(a)
