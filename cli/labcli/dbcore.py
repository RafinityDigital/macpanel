"""Shared part of the database commands: engines, connections, credential files of the projects."""

import os
import re
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

from labcli import dbver
from labcli.core import HOME, PROG, die

CRED = HOME / ".config/macminiops"


PROJ = CRED / "projects"


MY = dbver.bindir("mysql")


MA = dbver.bindir("mariadb")


# MySQL family: two separate engines. MariaDB uses the default port 3306; MySQL 3307 (see my.cnf.d/10-local.cnf).
ENG = {
    "mariadb": dict(bin=MA, cli="mariadb", dump="mariadb-dump", port=3306, key="MARIADB_ROOT_PASSWORD", label=dbver.label("mariadb")),
    "mysql": dict(bin=MY, cli="mysql", dump="mysqldump", port=3307, key="MYSQL_ROOT_PASSWORD", label=dbver.label("mysql")),
}


ENGINES = list(ENG) + ["pgsql"]


def is_my(e):
    return e in ENG


PG = dbver.bindir("pgsql")


DBNAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}\Z")  # \Z, not $: $ also matches before a newline at the end


RESERVED = {"mysql", "sys", "information_schema", "performance_schema", "postgres", "template0", "template1", "root", "dev", "admin"}


class NoEngine(SystemExit):
    """The database engine is not installed. Same as die() (message to stderr, exit code 1), but it can be told apart: the list of all engines skips it."""

    def __init__(self, msg):
        print(f"{PROG}:", msg, file=sys.stderr)
        super().__init__(1)


def load_root():
    env = {}
    f = CRED / "db.env"
    if not f.exists():
        raise NoEngine(f"kredensial root database belum ada ({f}); pasang mesinnya di halaman Database, atau jalankan macpanel setup db mariadb|mysql|pgsql")
    for ln in f.read_text().splitlines():
        if "=" in ln and not ln.startswith("#"):
            k, v = ln.split("=", 1)
            env[k.strip()] = v.strip().strip("'\"")
    return env


PLAIN = re.compile(r"[A-Za-z0-9._+=:,@%^-]*\Z")


def env_value(v):
    """How `v` is written in db.env, so that a shell that sources the file (cli/backup.sh) and our own readers (load_root) both get `v` back. None when neither kind
    of quotes does that."""
    if PLAIN.match(v):
        return v
    # Our readers take quotes off both ends, and for them a line ends at more characters than a newline.
    if v.strip("'\"") != v or any(unicodedata.category(c) in ("Cc", "Cs", "Zl", "Zp") for c in v):
        return None
    return next((f"{q}{v}{q}" for q, special in (("'", "'"), ('"', '"$`\\')) if not set(special) & set(v)), None)


def lit(eng, v):
    """SQL literal in quotes. A password that someone chose in the past can contain a quote or a backslash."""
    return "'" + (v.replace("\\", "\\\\") if is_my(eng) else v).replace("'", "''") + "'"


def check_name(n):
    if not DBNAME_RE.match(n):
        die("nama harus huruf kecil/angka/_ , diawali huruf, maks 32 karakter")
    if n in RESERVED:
        die(f"nama '{n}' dicadangkan")


def my_run(sql=None, args=(), stdin=None, binary="cli", eng="mysql"):
    root, g = load_root(), ENG[eng]
    if g["key"] not in root:
        raise NoEngine(f"kata sandi root {g['label']} tidak ada di db.env")
    e = dict(os.environ, MYSQL_PWD=root[g["key"]])
    cmd = [g["bin"] + g["dump" if binary == "dump" else "cli"], "-h127.0.0.1", f"-P{g['port']}", "-uroot", *args]
    return subprocess.run(cmd, env=e, input=sql, text=True, capture_output=True, stdin=stdin)


def pg_run(sql=None, args=(), db="postgres", binary="psql"):
    root = load_root()
    if "POSTGRES_PASSWORD" not in root:
        raise NoEngine("kata sandi root PostgreSQL tidak ada di db.env")
    e = dict(os.environ, PGPASSWORD=root["POSTGRES_PASSWORD"])
    cmd = [PG + binary, "-h127.0.0.1", "-Udev", "-v", "ON_ERROR_STOP=1", *args] if binary == "psql" else [PG + binary, "-h127.0.0.1", "-Udev", *args]
    if binary == "psql":
        cmd += ["-d", db]
    return subprocess.run(cmd, env=e, input=sql, text=True, capture_output=True)


def exists(engine, n):
    if is_my(engine):
        r = my_run("SELECT COUNT(*) FROM information_schema.schemata WHERE schema_name='%s'" % n, ["-N"], eng=engine)
    else:
        r = pg_run("SELECT COUNT(*) FROM pg_database WHERE datname='%s'" % n, ["-At"])
    if r.returncode:
        die(r.stderr.strip()[:200])
    return r.stdout.strip() == "1"


def user_exists(eng, u):
    r = my_run(f"SELECT COUNT(*) FROM mysql.user WHERE user='{u}'", ["-N"], eng=eng) if is_my(eng) else pg_run(f"SELECT COUNT(*) FROM pg_roles WHERE rolname='{u}'", ["-At"])
    if r.returncode:
        die("gagal membaca user: " + r.stderr.strip()[:200])
    return r.stdout.strip() != "0"


def write_private(p, text):
    """Write a secret file (0600 from the start) through a temporary file and rename it: a disk that fills up halfway must not truncate the old file."""
    tmp = p.with_name(p.name + ".tmp")
    try:
        tmp.unlink(missing_ok=True)
        os.close(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        tmp.write_text(text, encoding="utf-8", errors="surrogateescape")
        os.replace(tmp, p)
    finally:
        tmp.unlink(missing_ok=True)


ENV_KEY = re.compile(r"\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")


def write_env_file(path, kv, keep=0):
    """Replace or add keys in a .env file (mode 0600); other lines are not touched.
    keep > 0: the old content is first copied to <file>.bak.<time> (at most `keep` copies), like the .env editor of the panel."""
    p = Path(path).expanduser()
    p = p.resolve() if p.is_symlink() else p
    old = p.read_text(encoding="utf-8", errors="surrogateescape") if p.exists() else ""
    lines = [l for l in old.splitlines() if not ((m := ENV_KEY.match(l)) and m.group(1) in kv)]
    new = "\n".join(lines + [f"{k}={v}" for k, v in kv.items()]) + "\n"
    p.parent.mkdir(parents=True, exist_ok=True)
    if keep and old and old != new:
        write_private(p.with_name(f"{p.name}.bak.{time.strftime('%Y%m%d-%H%M%S')}"), old)
        for b in sorted(p.parent.glob(f"{p.name}.bak.*"))[:-keep]:
            b.unlink(missing_ok=True)
    write_private(p, new)


def project_cred(n, eng):
    p = PROJ / f"{n}.{eng}.env"
    if not p.exists():
        die(f"kredensial proyek {n} ({eng}) tidak ada; database harus dibuat dengan `macpanel db create`")
    kv = {}
    for ln in p.read_text().splitlines():
        if "=" in ln and not ln.startswith("#"):
            k, v = ln.split("=", 1)
            kv[k.strip()] = v.strip().strip("'\"")
    if not kv.get("DB_USERNAME") or not kv.get("DB_PASSWORD"):
        die("kredensial proyek tidak lengkap")
    return kv


def db_user(n, eng):
    """The user that owns the project database. Usually it has the same name; a restored database can use another one (restoredb.pick_user)."""
    try:
        for ln in (PROJ / f"{n}.{eng}.env").read_text().splitlines():
            k, _, v = ln.partition("=")
            v = v.strip().strip("'\"")
            if k.strip() == "DB_USERNAME" and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,62}", v):
                return v
    except OSError:
        pass
    return n
