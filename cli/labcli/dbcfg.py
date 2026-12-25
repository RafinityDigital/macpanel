"""lab dbcfg: pengaturan server MariaDB/MySQL/Redis (berkas milik panel, bukan my.cnf asli)."""

import json
import os
import re
import shutil
import socket
import subprocess
import time
from pathlib import Path

from labcli import dbver, launchd
from labcli.core import BREW, ENV, HOME, die, sh

MY_SIZE = re.compile(r"\d{1,5}[MG]")


MYSQL_KEYS = {
    "max_connections": (lambda s: re.fullmatch(r"\d{2,4}", s) and 10 <= int(s) <= 2000, "10-2000"),
    "innodb_buffer_pool_size": (lambda s: MY_SIZE.fullmatch(s) and 64 <= (int(s[:-1]) * (1024 if s[-1] == "G" else 1)) <= 8192, "64M-8G, mis. 512M"),
    "max_allowed_packet": (lambda s: MY_SIZE.fullmatch(s) and 1 <= (int(s[:-1]) * (1024 if s[-1] == "G" else 1)) <= 1024, "1M-1G, mis. 64M"),
    "slow_query_log": (lambda s: s in ("0", "1"), "0 / 1"),
    "long_query_time": (lambda s: re.fullmatch(r"\d{1,2}(\.\d)?", s) and float(s) <= 60, "detik, 0-60"),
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


MAX_BAK = 5  # cadangan konfigurasi yang disimpan per berkas


def _kv_file(path, keys):
    cur = {}
    if path.exists():
        for l in path.read_text().splitlines():
            m = re.match(r"^([a-z_-]+)\s+(.*?)\s*$", l) if path == REDIS_INC else re.match(r"^([a-z_]+)\s*=\s*(.*?)\s*$", l)
            if m and m.group(1) in keys:
                cur[m.group(1)] = m.group(2).strip('"')
    if "save" in cur:  # di berkas berupa sintaks Redis; pilihan yang dikenal form dan `set` hanya off dan default
        cur["save"] = "default" if cur["save"] else "off"
    return cur


def _write(p, text):
    """Tulis lewat berkas sementara lalu ganti nama: disk penuh tidak boleh memotong konfigurasi yang sedang dipakai."""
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


def switched_off(eng):
    """Layanannya di-Stop: pengaturan disimpan tanpa menyalakannya."""
    from labcli import services

    return services.switched_off(services.BY_ID[eng])


def restart_db(eng, svc):
    """Mulai ulang layanan sesuai jenisnya (MariaDB dan MySQL hasil `lab db switch` = launchd; lainnya brew services)."""
    if eng == "mariadb":
        return restart_launchd(MARIADB_LABEL)
    if eng == "mysql" and dbver.service_kind("mysql") == "launchd":
        return restart_launchd(dbver.LAUNCHD_LABEL["mysql"])
    return sh([BREW, "services", "restart", svc])


def my_live(eng, k):
    root = {}
    f = HOME / ".config/macminiops/db.env"
    if not f.exists():
        die(f"kredensial root database belum ada ({f}); pasang mesinnya di halaman Database, atau jalankan lab setup db mariadb|mysql|pgsql")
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
    """Hentikan dengan SIGTERM (bootout, bukan kickstart -k yang SIGKILL: berbahaya untuk database), tunggu benar-benar mati, lalu muat lagi."""
    plist = str(HOME / "Library/LaunchAgents" / f"{label}.plist")
    dom = f"gui/{os.getuid()}"
    lc = lambda *a: sh(["/bin/launchctl", *a])
    lc("bootout", f"{dom}/{label}")
    launchd.wait_gone(lc, f"{dom}/{label}", tries=wait * 2, interval=0.5)
    return launchd.bootstrap(lc, dom, plist)


def redis_live(k):
    """Nilai yang sedang dipakai Redis, None bila tidak terbaca. Snapshot mati dijawab Redis dengan nilai kosong, bukan tanpa jawaban."""
    from labcli import redis

    r = sh([redis.RCLI, "-h", "127.0.0.1", "CONFIG", "GET", k], env=redis._env())
    l = r.stdout.splitlines()
    if r.returncode or len(l) < 2 or l[0] != k:
        return None
    return (l[1] or "off") if k == "save" else l[1]


def _restart(eng, svc):
    """Pesan galat, kosong bila perintahnya diterima."""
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


def dbcfg(a):
    eng = a.engine
    keys, path = {"mysql": (MYSQL_KEYS, MYSQL_FILE), "mariadb": (MYSQL_KEYS, MARIADB_FILE)}.get(eng, (REDIS_KEYS, REDIS_INC))
    live = (lambda k: my_live(eng, k)) if eng in DBPORT else redis_live
    if a.act == "get":
        cur = _kv_file(path, keys)
        print(json.dumps(dict(engine=eng, keys=[dict(key=k, value=cur.get(k, ""), live=live(k) or "", hint=h) for k, (_, h) in keys.items()])))
        return
    if a.act == "slow":
        if eng not in DBPORT:
            die("slow log hanya untuk MariaDB/MySQL")
        p = Path(MARIADB_SLOW if eng == "mariadb" else MYSQL_SLOW)
        print("\n".join(p.read_text(errors="replace").splitlines()[-200:]) if p.exists() else "(log kosong; aktifkan slow_query_log)")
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
    cur = _kv_file(path, keys)
    cur.update(pairs)
    undo = {}  # berkas -> isi lama (None = belum ada). Dikembalikan SEMUA: `include` ke berkas yang sudah dihapus membuat Redis menolak naik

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

    if eng in DBPORT:
        slow = MARIADB_SLOW if eng == "mariadb" else MYSQL_SLOW
        body = "# Dikelola MacPanel (`lab dbcfg`). Jangan edit manual.\n[mysqld]\n" + "".join(f"{k} = {v}\n" for k, v in cur.items())
        if cur.get("slow_query_log") == "1":
            body += f"slow_query_log_file = {slow}\n"
        svc, port = ("mariadb", 3306) if eng == "mariadb" else (dbver.formula("mysql"), 3307)
        # my.cnf MariaDB hanya dibaca lewat --defaults-file; pastikan folder include-nya dimuat
        main, line = (MARIADB_DIR / "my.cnf", f"!includedir {MARIADB_DIR}/my.cnf.d") if eng == "mariadb" else (None, "")
    else:
        body = "# Dikelola MacPanel (`lab dbcfg`). Jangan edit manual.\n"
        for k, v in cur.items():
            if k == "save":
                body += 'save ""\n' if v == "off" else "save 3600 1 300 100 60 10000\n"
            else:
                body += f"{k} {v}\n"
        svc, port = "redis", 6379
        main, line = REDIS_CONF, f"include {REDIS_INC}"
    if main and not main.exists():
        die(f"{main} tidak ada; pasang {eng} dulu")
    off = switched_off(eng)
    try:
        put(path, body)  # berkasnya dulu, baru baris yang menunjuknya: berhenti di antaranya tidak boleh meninggalkan include ke berkas yang tidak ada
        if main and line not in main.read_text():
            put(main, main.read_text().rstrip("\n") + "\n\n" + ("# MacPanel\n" if eng == "redis" else "") + line + "\n")
    except OSError as e:
        restore()
        die(f"pengaturan {eng} tidak bisa ditulis: {e.strerror or e}. Tidak ada yang diubah")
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
        msg += f". PERHATIAN: layanannya masih mati{f' ({again})' if again else ''}. Lihat lognya: lab service logs {eng}, lalu lab service start {eng}"
    die(msg)
