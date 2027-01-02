"""The settings of a test copy: its own database, no keys of outside services, no secrets of its parent.

Works on the files that hold settings (.env and its relatives, wp-config.php), and is applied again after every checkout: a project can keep them in git, and
then git brings back the ones of the parent. Applying it twice changes nothing. Only names leave this module, never a value.
"""

import json
import os
import re
import subprocess
from pathlib import Path
from typing import NamedTuple
from urllib.parse import unquote, urlsplit

from labcli import dbcore, detect, install, previewbox, servicekeys
from labcli.core import active_tlds, tld
from labcli.dbcfg import DBPORT
from labcli.dbcore import DBNAME_RE

LOCAL = ("127.0.0.1", "localhost", "::1", "")
PORTS = {**DBPORT, "pgsql": 5432}

# The parts of a database setting: DB_HOST, DATABASE_USER, POSTGRES_PASSWORD, PGDATABASE. A name with anything in between (DB_LOG_DATABASE, DB_READ_HOST)
# belongs to another connection.
PART = {
    "host": "HOST HOSTNAME SERVER",
    "port": "PORT",
    "name": "DATABASE NAME DBNAME DB",
    "user": "USERNAME USER",
    "password": "PASSWORD PASS PASSWD PWD",
    "socket": "SOCKET UNIX_SOCKET",
    "url": "URL URI DSN",
}
PREFIX = r"(?:DB|DATABASE|MYSQL|MARIADB|POSTGRES|POSTGRESQL|PGSQL|PG)"
MAIN = re.compile(rf"{PREFIX}_?({'|'.join(w for words in PART.values() for w in words.split())})")
OTHER = re.compile(rf"(?:^|_){PREFIX}_\w*(?:{'|'.join(w for words in PART.values() for w in words.split())})$|\w_DATABASE$|^(?:DB_DATABASE|DB_NAME|DB_URL|DATABASE_URL|DATABASE_NAME)_\w+$")
NAMES_ONE = re.compile(r"(?:DATABASE|DBNAME|NAME|_DB|URL|URI|DSN)(?:_\w+)?$")
ROLE = {w: role for role, words in PART.items() for w in words.split()}
SCHEMES = {"mysql": "", "mysql2": "", "mariadb": "mariadb", "pgsql": "pgsql", "postgres": "pgsql", "postgresql": "pgsql", "sqlite": "sqlite", "sqlite3": "sqlite", "file": "sqlite"}
# How a Go app writes the address of its database: user:password@tcp(host:port)/name?options for MySQL, and host=... dbname=... for PostgreSQL.
GO_MYSQL = re.compile(r"(?P<user>[^:@/\s]*)(?::(?P<password>\S*))?@(?:\w+\((?P<host>[^():]*|\[[^\]]*\])(?::(?P<port>\d+))?\))?/(?P<name>[^?/\s]+)(?P<rest>\?\S*)?")
PAIR = re.compile(r"(\w+)=('[^']*'|\S*)")
PAIRS = re.compile(r"(?=.*\bdbname=)\s*(?:\w+=(?:'[^']*'|\S*)(?:\s+|$))+")
REDIS = re.compile(r"(?:^|_)REDIS_(?:\w*_)?(?:HOST|URL|URI|PASSWORD|USERNAME|SOCKET|PATH)$")

# Laravel: what has a safe choice gets it. ALWAYS is written when it is missing too, because the default of newer versions keeps work in the database that
# nobody would ever do.
ALWAYS = {"APP_ENV": "staging", "QUEUE_CONNECTION": "sync", "MAIL_MAILER": "log"}
PRESENT = {"MAIL_DRIVER": "log", "CACHE_STORE": "file", "CACHE_DRIVER": "file", "SESSION_DRIVER": "file", "BROADCAST_CONNECTION": "log", "BROADCAST_DRIVER": "log", "SESSION_DOMAIN": "null"}
DISKS = ("FILESYSTEM_DISK", "FILESYSTEM_DRIVER")
WEAK = 8  # a password shorter than this also turns up in ordinary text, so the name of the database has to be next to it


class Refused(Exception):
    """This site cannot have a copy. code: one of the reasons that `macpanel preview check` gives."""

    def __init__(self, code, text):
        super().__init__(text)
        self.code = code


class Source(NamedTuple):
    engine: str  # mariadb, mysql, pgsql, sqlite, or "" for no database that is known
    name: str  # of the database, or the path of the SQLite file inside the project
    password: str = ""
    remote: bool = False


NONE = Source("", "")


def role(name):
    """What a setting says about the main database: a key of PART, "other" for another connection, "" for something else."""
    n = servicekeys.words(name)
    m = MAIN.fullmatch(n)
    if m:
        return ROLE[m.group(1)]
    return "other" if OTHER.search(n) and "REDIS" not in n else ""


def location(value):
    """(engine or None, host, port, name, password) of a connection address."""
    if "://" not in value and (m := GO_MYSQL.fullmatch(value)):
        return "", m["host"] or "", int(m["port"]) if m["port"] else None, m["name"], m["password"] or ""
    if "://" not in value and PAIRS.fullmatch(value):
        kv = {k: x.strip("'") for k, x in PAIR.findall(value)}
        return "pgsql", kv.get("host", ""), int(kv["port"]) if kv.get("port", "").isdigit() else None, kv["dbname"], kv.get("password", "")
    try:
        u = urlsplit(value)
        scheme, port = u.scheme.lower().split("+")[0], u.port
    except ValueError:
        return None
    if scheme not in SCHEMES:
        return None
    path = unquote(u.path) if SCHEMES[scheme] == "sqlite" else unquote(u.path).strip("/")
    return SCHEMES[scheme], (u.hostname or ""), port, (value.split(":", 1)[1].split("?")[0] if scheme == "file" else path), unquote(u.password or "")


def _elsewhere(host, port):
    """On another machine, or on this one but behind a port that is not one of the engines of MacPanel (a server in Docker, for example)."""
    return (host not in LOCAL and not host.startswith("/")) or (bool(port) and str(port) not in map(str, PORTS.values()))


def _family(port):
    return "mysql" if str(port or "") == str(PORTS["mysql"]) else "mariadb"


def values(text):
    """{name: value} of the last active line of each name, which is the one that counts."""
    return {name: value for name, value, *_ in servicekeys.entries(text)}


def _sqlite(d, path):
    """The database file as a path in the project. One outside it cannot be opened in the box."""
    p = Path(path or "database/database.sqlite")
    if path.startswith("//"):  # sqlite:////absolute and sqlite:///relative, as SQLAlchemy writes them
        p = Path(path[1:])
    elif p.is_absolute() and d.resolve() not in p.resolve().parents and not p.exists():
        p = d / path.lstrip("/")
    p = p if p.is_absolute() else d / p
    try:
        return Source("sqlite", str(p.resolve().relative_to(d.resolve())))
    except ValueError:
        raise Refused("unknown", "berkas SQLite situs ini ada di luar folder proyeknya")


def from_env(d, text):
    """The database that the settings in .env point to."""
    v = values(text)
    found, seen = {}, set()  # seen: every database that a setting names
    for name, value in v.items():
        kind = role(name)
        if not kind or not value or servicekeys.REF.match(value) or servicekeys.PLAIN.match(value):
            continue
        if kind != "other":
            found.setdefault(kind, value)
        if (kind in ("name", "url") or (kind == "other" and NAMES_ONE.search(servicekeys.words(name)))) and ("/" not in value or "://" in value):
            u = location(value)
            seen |= {u[3] if u and u[0] != "sqlite" else value} if u or "://" not in value else set()
    conn = (v.get("DB_CONNECTION") or v.get("DATABASE_ENGINE") or "").lower()
    source = NONE
    if found.get("url"):
        u = location(found["url"])
        if u is None:
            raise Refused("unknown", "alamat database di .env tidak dikenali")
        eng, host, port, name, pw = u
        if eng == "sqlite":
            return _sqlite(d, name)
        source = Source(eng or _family(port), name, pw, _elsewhere(host, port))
    elif conn in ("sqlite", "sqlite3"):
        return _sqlite(d, found.get("name", ""))
    elif found.get("name"):
        host, port = found.get("host", ""), found.get("port", "")
        pg = conn in ("pgsql", "postgres", "postgresql") or (not conn and (port == "5432" or any(re.match(r"PG|POSTGRES", x) for x in v)))
        source = Source("pgsql" if pg else _family(port), found["name"], found.get("password", ""), _elsewhere(host, port))
    if len(seen | ({source.name} if source.name else set())) > 1:
        raise Refused("many_db", "situs ini memakai lebih dari satu database")
    return source


def from_wp(text):
    """The database of wp-config.php; None when it is not written there with plain define()."""
    name, host = install.wp_get(text, "DB_NAME"), install.wp_get(text, "DB_HOST")
    if name is None or host is None or install.wp_db(text, _wp_kv("x", "x", "x", 3306)) is None:
        return None
    others = {m.group(4) for m in install.WP_ANY.finditer(text) if role(m.group(2)) == "other" and re.search(r"NAME$|DATABASE$", m.group(2)) and m.group(4) != name}
    if others:
        raise Refused("many_db", "situs ini memakai lebih dari satu database")
    host, _, port = host.partition(":")
    return Source("mysql" if port == str(PORTS["mysql"]) else "mariadb", name, install.wp_get(text, "DB_PASSWORD") or "", _elsewhere(host, port if port.isdigit() else ""))


def _wp_kv(name, user, password, port):
    return {"DB_HOST": "127.0.0.1", "DB_PORT": str(port), "DB_DATABASE": name, "DB_USERNAME": user, "DB_PASSWORD": password}


def find(d):
    """The database of the project in this folder."""
    wc, env = d / "wp-config.php", d / ".env"
    if wc.is_file():
        s = from_wp(install.read_env(wc))
        if s:
            return s
        if not env.is_file():
            raise Refused("unknown", "wp-config.php situs ini tidak menulis databasenya dengan define() biasa")
    return from_env(d, install.read_env(env)) if env.is_file() else NONE


def user_of(d):
    """The user with which the project opens its database, "" when that is not known."""
    if user := install.wp_get(detect.read(d, "wp-config.php"), "DB_USER"):
        return user
    named = {role(k): x for k, x in values(detect.read(d, ".env")).items() if x}
    user = named.get("user", "")
    if url := named.get("url", ""):
        if m := GO_MYSQL.fullmatch(url) if "://" not in url else None:
            return m["user"]
        if "://" in url:
            return unquote(urlsplit(url).username or "") or user
        return dict(PAIR.findall(url)).get("user", "").strip("'") or user
    return user


# ---------------------------------------------------------------- writing


def address(value, kv):
    """The same address with another database (kv: user, password, port, name); its form and its options stay."""
    if "://" not in value and (m := GO_MYSQL.fullmatch(value)):
        return f"{kv['user']}:{kv['password']}@tcp(127.0.0.1:{kv['port']})/{kv['name']}{m['rest'] or ''}"
    if "://" not in value and PAIRS.fullmatch(value):
        new = {"host": "127.0.0.1", "port": kv["port"], "user": kv["user"], "password": kv["password"], "dbname": kv["name"]}
        return " ".join(f"{k}={x}" for k, x in ({k: x for k, x in PAIR.findall(value)} | new).items())
    u = urlsplit(value)
    return f"{u.scheme}://{kv['user']}:{kv['password']}@127.0.0.1:{kv['port']}/{kv['name']}" + (f"?{u.query}" if u.query else "")


def _database(text, kv, sqlite, was):
    """The settings of the main database point to the one of the copy; those of any other connection are empty. Without a database everything that opens one is.
    was: the name of the database of the parent. A second address of the same database (DIRECT_URL next to DATABASE_URL) moves along."""
    new, gone = {}, []
    for name, value, *_ in servicekeys.entries(text):
        kind = role(name)
        if not kind or not value or (sqlite and kind != "other"):
            continue
        if kind == "other" and kv and (u := location(value)) and u[3] in (was, kv["name"]):
            kind = "url"
        if kind == "other" or not kv:
            if kind in ("port", "user") and not kv:
                continue
            new[name] = ""
            gone += [name] if kind in ("other", "url", "password") else []
        elif kind == "url":
            new[name] = address(value, kv) if location(value) else ""
        elif not servicekeys.REF.match(value):
            new[name] = "" if kind == "socket" else str({"host": "127.0.0.1", **kv}[kind])
    return install.set_env_kv(text, new), gone


def env_text(text, c, laravel, main):
    """One .env file of the copy. c: dict(src, out, parent, name, was, kv or None, sqlite, blank). main: the file that the app reads."""
    text = install.moved(text, c["src"], c["out"], c["parent"], c["name"])
    here = f"https://{c['name']}.{tld()}"
    text, gone = _database(text, c["kv"], c["sqlite"], c["was"])
    r = servicekeys.empty(text, laravel, strict=True, local=[f".{t}" for t in active_tlds()])
    text, gone = r.text, [*gone, *r.gone]
    have, new = values(text), {}
    for name, value in have.items():
        if REDIS.search(servicekeys.words(name)) and value and not servicekeys.PLAIN.match(value):
            new[name] = ""
            gone.append(name)
        elif name in c["blank"] and value:
            new[name] = ""
            gone.append(name)
    if have.get("APP_URL"):
        new["APP_URL"] = here
    if laravel:
        new |= {k: x for k, x in PRESENT.items() if have.get(k) and not (k == "SESSION_DOMAIN" and have[k].lower() == "null")}
        new |= {k: "local" for k in DISKS if have.get(k) and have[k] not in ("local", "public")}
        new |= {k: x for k, x in ALWAYS.items() if main or k in have}
        if main and c["kv"]:
            kv = c["kv"]
            full = {"DB_CONNECTION": "pgsql" if kv["engine"] == "pgsql" else "mysql", "DB_HOST": "127.0.0.1", "DB_PORT": str(kv["port"])}
            new |= full | {"DB_DATABASE": kv["name"], "DB_USERNAME": kv["user"], "DB_PASSWORD": kv["password"]}
            if have.get("DB_CONNECTION") == "mariadb":  # the driver of its own that newer versions have
                new["DB_CONNECTION"] = "mariadb"
    return install.set_env_kv(text, new), gone


def _constant(text, key, literal):
    """Set a constant that is not text (true). One that is missing goes on the first line: PHP keeps the first definition."""
    line = f"define( '{key}', {literal} )"
    text, n = re.subn(rf"""define\(\s*(['"]){key}\1\s*,[^;]*?\)(?=\s*;)""", lambda _: line, text)
    return text if n else re.sub(r"\A(\s*<\?php\b)", lambda m: f"{m.group(1)}\n{line};", text)


def wp_text(text, c):
    """wp-config.php of the copy. The keys of plugins are in the database; those only the closed box holds back."""
    kv, gone = c["kv"], []
    if kv:
        text = install.wp_db(text, _wp_kv(kv["name"], kv["user"], kv["password"], kv["port"])) or text
    for m in list(install.WP_ANY.finditer(text)):
        name, value = m.group(2), m.group(4)
        if value and (role(name) == "other" or servicekeys.kind(name, value)):
            text = install.wp_set(text, name, "")
            gone.append(name)
    for key in ("WP_HOME", "WP_SITEURL"):
        text = install.wp_set(text, key, f"https://{c['name']}.{tld()}")
    for key in ("WP_CACHE_KEY_SALT", "WP_REDIS_PREFIX"):
        text = install.wp_set(text, key, f"{install.db_name(c['name'])}_")
    text = install.wp_set(text, "WP_ENVIRONMENT_TYPE", "staging")
    for key in ("DISABLE_WP_CRON", "WP_REDIS_DISABLED", "AUTOMATIC_UPDATER_DISABLED"):
        text = _constant(text, key, "true")
    return text, gone


def apply(c):
    """Rewrite every file with settings in the folder of the copy. Returns the names of the keys that are empty now."""
    out, laravel, gone = c["out"], (c["out"] / "artisan").is_file(), []
    main = out / ".env"
    for f in [*([main] if main.is_file() else []), *install.env_files(out)]:
        old = install.read_env(f)
        text, names = env_text(old, c, laravel and f.parent == out, f == main)
        gone += names if f.name not in install.SAMPLES else []
        if text != old or f.is_symlink():  # written anew instead of through a link, which can lead to the file of the parent
            install.write_secret(f, text)
    wc = out / "wp-config.php"
    if wc.is_file() and from_wp(install.read_env(wc)):
        old = install.read_env(wc)
        text, names = wp_text(old, c)
        gone += names
        if text != old or wc.is_symlink():
            install.write_secret(wc, text)
    return sorted(set(gone))


# ---------------------------------------------------------------- the password of the parent

NOT_READ = (".git", "node_modules", "vendor", ".venv", "wp-includes", "wp-admin")


def still_holds(out, source):
    """A file of the copy that still holds the database password of its parent, as a path in the project, or "". Code with a password written in it would work on
    the database of the parent: its port is open in the box, because the one of the copy is behind it too."""
    if not source.password:
        return ""

    def files_with(text):
        cmd = ["/usr/bin/grep", "-rlIF", "-f", "/dev/stdin", *(f"--exclude-dir={x}" for x in NOT_READ), "."]  # not an argument: others can read those
        return set(subprocess.run(cmd, cwd=out, input=text + "\n", text=True, capture_output=True, env={"LC_ALL": "C", "PATH": "/usr/bin:/bin"}).stdout.splitlines())

    hits = files_with(source.password)
    if len(source.password) < WEAK:
        hits &= files_with(source.name)
    return min(hits, default="").removeprefix("./")


def worker_env(env, c):
    """The environment of the app of a site, treated like its .env."""
    names = [k for k in env if k not in ("PATH", "HOME", "PORT", "HOST")]
    text = "".join(f"{k}={env[k]}\n" for k in names if "\n" not in env[k])
    return {k: v for k, v in values(env_text(text, c, False, False)[0]).items()}


def cred(name, engine):
    """What the settings of the copy need to know about its database."""
    kv = dbcore.project_cred(name, engine)
    return {"engine": engine, "name": name, "user": kv["DB_USERNAME"], "password": kv["DB_PASSWORD"], "port": previewbox.port_of(engine)}


def safe(name):
    return DBNAME_RE.fullmatch(name) is not None


def package(d):
    try:
        return json.loads((d / "package.json").read_text())
    except (OSError, ValueError):
        return {}


def venv_moved(src, out):
    """A Python environment holds the path of its folder in its scripts. Pointed to the copy, it works without being installed again."""
    v = out / ".venv"
    if v.is_symlink() or not v.is_dir():
        return
    old, new = os.fsencode(f"{src}/.venv"), os.fsencode(f"{v}")
    for f in [v / "pyvenv.cfg", *(v / "bin").glob("*"), *v.glob("lib/python*/site-packages/*.pth"), *v.glob("lib/python*/site-packages/*/direct_url.json")]:
        if f.is_file() and not f.is_symlink() and f.stat().st_size < 1 << 20:
            data = f.read_bytes()
            now = data.replace(old, new).replace(os.fsencode(f"{src}/"), os.fsencode(f"{out}/")) if b"\0" not in data else data
            if now != data:
                f.write_bytes(now)
