"""macpanel dbcfg: server settings of MariaDB/MySQL/Redis (in files of the panel, not in the original my.cnf)."""

import json
import os
import re
import shutil
import socket
import subprocess
import time
from pathlib import Path

from labcli import dbslowlog, dbver, launchd
from labcli.core import BREW, ENV, HOME, die, sh

MY_SIZE = re.compile(r"\d{1,5}[MG]")
LIMIT = "0.5"  # seconds. What long_query_time becomes when slow queries are recorded and nobody chose a limit


MYSQL_KEYS = {
    "max_connections": (lambda s: re.fullmatch(r"\d{2,4}", s) and 10 <= int(s) <= 2000, "10-2000"),
    "innodb_buffer_pool_size": (lambda s: MY_SIZE.fullmatch(s) and 64 <= (int(s[:-1]) * (1024 if s[-1] == "G" else 1)) <= 8192, "64M-8G, mis. 512M"),
    "max_allowed_packet": (lambda s: MY_SIZE.fullmatch(s) and 1 <= (int(s[:-1]) * (1024 if s[-1] == "G" else 1)) <= 1024, "1M-1G, mis. 64M"),
    "slow_query_log": (lambda s: s in ("0", "1"), "0 / 1"),
    # Not 0: that writes down every query, and nobody notices until the disk is full.
    "long_query_time": (lambda s: re.fullmatch(r"[0-9]{1,2}(\.[0-9])?", s) and 0.1 <= float(s) <= 60, "detik, 0.1-60"),
}


DBPORT = {"mariadb": 3306, "mysql": 3307}


MYSQL_FILE = Path("/opt/homebrew/etc/my.cnf.d/20-macpanel.cnf")


MYSQL_SLOW = "/opt/homebrew/var/mysql/macpanel-slow.log"


MARIADB_DIR = Path("/opt/homebrew/etc/mariadb")


MARIADB_FILE = MARIADB_DIR / "my.cnf.d/20-macpanel.cnf"


MARIADB_SLOW = "/opt/homebrew/var/mariadb/macpanel-slow.log"


MARIADB_LABEL = "com.macminiops.mariadb"


REDIS_KEYS = {
    "maxmemory": (lambda s: s == "0" or re.fullmatch(r"\d{1,5}(mb|gb)", s), "0 (tanpa batas) atau mis. 256mb, 2gb"),
    "maxmemory-policy": (lambda s: s in ("noeviction", "allkeys-lru", "volatile-lru", "allkeys-lfu", "volatile-lfu", "allkeys-random", "volatile-ttl"), "noeviction, allkeys-lru, volatile-lru, ..."),
    "appendonly": (lambda s: s in ("yes", "no"), "yes atau no"),
    "save": (lambda s: s in ("off", "default"), "off atau default (3600 1 300 100 60 10000)"),
}


REDIS_CONF = Path("/opt/homebrew/etc/redis.conf")


REDIS_INC = Path("/opt/homebrew/etc/redis.d/macpanel.conf")


MAX_BAK = 5  # configuration backups that are kept per file


def _kv_file(path, keys):
    cur = {}
    if path.exists():
        for l in path.read_text().splitlines():
            m = re.match(r"^([a-z_-]+)\s+(.*?)\s*$", l) if path == REDIS_INC else re.match(r"^([a-z_]+)\s*=\s*(.*?)\s*$", l)
            if m and m.group(1) in keys:
                cur[m.group(1)] = m.group(2).strip('"')
    if "save" in cur:  # in the file it is Redis syntax; the only choices that the form and `set` know are off and default
        cur["save"] = "default" if cur["save"] else "off"
    return cur


def _write(p, text):
    """Write through a temporary file and rename it: a full disk must not truncate the configuration that is in use."""
    tmp = p.with_name(f".{p.name}.tmp")
    try:
        tmp.write_text(text)
        os.chmod(tmp, p.stat().st_mode & 0o777 if p.exists() else 0o644)
        os.replace(tmp, p)
    finally:
        tmp.unlink(missing_ok=True)


def _backup(p):
    shutil.copy2(p, f"{p}.bak.{time.strftime('%Y%m%d-%H%M%S')}")
    for old in sorted(p.parent.glob(f"{p.name}.bak.*"))[:-MAX_BAK]:
        old.unlink(missing_ok=True)


def limit(eng):
    """The limit in seconds that is used when the recording is turned on: the saved one, otherwise LIMIT."""
    v = _kv_file(MARIADB_FILE if eng == "mariadb" else MYSQL_FILE, MYSQL_KEYS).get("long_query_time", "")
    return v if MYSQL_KEYS["long_query_time"][0](v) else LIMIT


def _private(path):
    """Make a slow query log before the server does. It holds values from the databases, and the server itself would let the group read it."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    os.close(os.open(p, os.O_WRONLY | os.O_CREAT | os.O_NONBLOCK, 0o600))
    os.chmod(p, 0o600)


def switched_off(eng):
    """The service was stopped with Stop: the settings are saved without starting it."""
    from labcli import services

    return services.switched_off(services.BY_ID[eng])


def restart_db(eng, svc):
    """Restart a service according to its kind (MariaDB, and MySQL after `macpanel db switch` = launchd; the others = brew services)."""
    if eng == "mariadb":
        return restart_launchd(MARIADB_LABEL)
    if eng == "mysql" and dbver.service_kind("mysql") == "launchd":
        return restart_launchd(dbver.LAUNCHD_LABEL["mysql"])
    return sh([BREW, "services", "restart", svc])


def my_live(eng, k):
    root = {}
    f = HOME / ".config/macminiops/db.env"
    if not f.exists():
        die(f"kredensial root database belum ada ({f}); pasang mesinnya di halaman Database, atau jalankan macpanel setup db mariadb|mysql|pgsql")
    for ln in f.read_text().splitlines():
        if "=" in ln and not ln.startswith("#"):
            a, b = ln.split("=", 1)
            root[a.strip()] = b.strip().strip("'\"")
    if eng == "mariadb":
        cli, key = dbver.bindir("mariadb") + "mariadb", "MARIADB_ROOT_PASSWORD"
    else:
        cli, key = dbver.bindir("mysql") + "mysql", "MYSQL_ROOT_PASSWORD"
    e = dict(ENV, MYSQL_PWD=root.get(key, ""))
    r = subprocess.run([cli, "-h127.0.0.1", f"-P{DBPORT[eng]}", "-uroot", "-N", "-e", f"SELECT @@{k}"], env=e, text=True, capture_output=True)
    return r.stdout.strip() if r.returncode == 0 else None


def restart_launchd(label, wait=90):
    """Stop with SIGTERM (bootout, not kickstart -k, which is a SIGKILL: dangerous for a database), wait until it is really down, then load it again."""
    plist = str(HOME / "Library/LaunchAgents" / f"{label}.plist")
    dom = f"gui/{os.getuid()}"
    lc = lambda *a: sh(["/bin/launchctl", *a])
    lc("bootout", f"{dom}/{label}")
    launchd.wait_gone(lc, f"{dom}/{label}", tries=wait * 2, interval=0.5)
    return launchd.bootstrap(lc, dom, plist)


def redis_live(k):
    """The value Redis uses now, None when it cannot be read. When snapshots are off, Redis answers with an empty value, not with no answer."""
    from labcli import redis

    r = sh([redis.RCLI, "-h", "127.0.0.1", "CONFIG", "GET", k], env=redis._env())
    l = r.stdout.splitlines()
    if r.returncode or len(l) < 2 or l[0] != k:
        return None
    return (l[1] or "off") if k == "save" else l[1]


def _restart(eng, svc):
    """The error message, empty when the command was accepted."""
    try:
        r = restart_db(eng, svc)
    except (OSError, subprocess.SubprocessError) as e:
        return str(e)[-200:]
    return (r.stderr or r.stdout or "").strip()[-200:] or f"kode {r.returncode}" if r.returncode else ""


def _answers(port, tries=40):
    for _ in range(tries):
        time.sleep(0.5)
        try:
            socket.create_connection(("127.0.0.1", port), 1).close()
            return True
        except OSError:
            pass
    return False


def write_settings(eng, path, cur):
    """Write the panel's settings file of an engine, and the line that loads it. Returns the function that puts everything back."""
    undo = {}  # file -> old content (None = did not exist). ALL are put back: an `include` of a file that was deleted makes Redis refuse to start

    def put(p, text):
        old = p.read_text() if p.exists() else None
        if old is not None:
            _backup(p)
        p.parent.mkdir(parents=True, exist_ok=True)
        _write(p, text)
        undo[p] = old

    def restore():
        for p, text in reversed(undo.items()):
            if text is None:
                p.unlink(missing_ok=True)
            else:
                _write(p, text)

    slow = ""
    if eng in DBPORT:
        body = "# Managed by MacPanel (`macpanel dbcfg`). Do not edit.\n[mysqld]\n" + "".join(f"{k} = {v}\n" for k, v in cur.items())
        if cur.get("slow_query_log") == "1":
            slow = MARIADB_SLOW if eng == "mariadb" else MYSQL_SLOW
            body += f"slow_query_log_file = {slow}\n"
        # my.cnf of MariaDB is only read through --defaults-file; make sure that its include folder is loaded
        main, line = (MARIADB_DIR / "my.cnf", f"!includedir {MARIADB_DIR}/my.cnf.d") if eng == "mariadb" else (None, "")
    else:
        body = "# Managed by MacPanel (`macpanel dbcfg`). Do not edit.\n"
        for k, v in cur.items():
            if k == "save":
                body += 'save ""\n' if v == "off" else "save 3600 1 300 100 60 10000\n"
            else:
                body += f"{k} {v}\n"
        main, line = REDIS_CONF, f"include {REDIS_INC}"
    if main and not main.exists():
        die(f"{main} tidak ada; pasang {eng} dulu")
    try:
        put(path, body)  # the file first, then the line that points to it: stopping in between must not leave an include of a file that does not exist
        if main and line not in main.read_text():
            put(main, main.read_text().rstrip("\n") + "\n\n" + ("# MacPanel\n" if eng == "redis" else "") + line + "\n")
        if slow:
            _private(slow)
    except OSError as e:
        restore()
        die(f"pengaturan {eng} tidak bisa ditulis: {e.strerror or e}. Tidak ada yang diubah")
    return restore


def dbcfg(a):
    eng = a.engine
    keys, path = {"mysql": (MYSQL_KEYS, MYSQL_FILE), "mariadb": (MYSQL_KEYS, MARIADB_FILE)}.get(eng, (REDIS_KEYS, REDIS_INC))
    live = (lambda k: my_live(eng, k)) if eng in DBPORT else redis_live
    if a.act == "get":
        cur = _kv_file(path, keys)
        out = {k: dict(key=k, value=cur.get(k, ""), live=live(k) or "", hint=h) for k, (_, h) in keys.items()}
        if eng in DBPORT:
            out["long_query_time"]["default"] = limit(eng)
        if eng == "mysql":  # the log of MariaDB is on the Slow queries card
            log = out["slow_query_log"]
            log["file"] = (live("slow_query_log_file") if log["live"] == "1" else "") or MYSQL_SLOW
            if log["file"] == MYSQL_SLOW:  # another file was chosen in the my.cnf of the owner, so it is theirs to delete
                log["size"] = dbslowlog.size(MYSQL_SLOW)
        print(json.dumps(dict(engine=eng, keys=list(out.values()))))
        return
    pairs = {}
    for kv in a.pairs:
        if "=" not in kv:
            die(f"format kunci=nilai: {kv!r}")
        k, val = kv.split("=", 1)
        if k not in keys:
            die(f"kunci tidak didukung: {k!r} (boleh: {', '.join(keys)})")
        if not keys[k][0](val):
            die(f"nilai {k} tidak valid ({keys[k][1]})")
        pairs[k] = val
    if not pairs:
        die("tidak ada nilai")
    if eng == "mariadb" and "slow_query_log" in pairs:  # one place for one setting; that one also works without a restart
        die("pencatatan query lambat MariaDB dinyalakan dan dimatikan dengan `macpanel db slow mariadb on` atau `off`")
    if pairs.get("slow_query_log") == "1":
        pairs.setdefault("long_query_time", limit(eng))
    cur = _kv_file(path, keys)
    cur.update(pairs)
    svc, port = {"mysql": dbver.formula("mysql")}.get(eng, eng), DBPORT.get(eng, 6379)
    off = switched_off(eng)
    restore = write_settings(eng, path, cur)
    if off:
        print("OK: " + ", ".join(f"{k}={v}" for k, v in pairs.items()) + f" disimpan. {eng} sedang dimatikan, jadi baru berlaku saat dinyalakan")
        return
    err = _restart(eng, svc)
    if not err and _answers(port) and all(live(k) is not None for k in pairs):
        print("OK: " + ", ".join(f"{k}={pairs[k]} (aktif: {live(k)})" for k in pairs))
        return
    restore()
    again = _restart(eng, svc)
    msg = f"{eng} tidak naik dengan pengaturan baru; dikembalikan" + (f" ({err})" if err else "")
    if again or not _answers(port):
        msg += f". PERHATIAN: layanannya masih mati{f' ({again})' if again else ''}. Lihat lognya: macpanel service logs {eng}, lalu macpanel service start {eng}"
    die(msg)
