"""Migrasi database antar versi mayor: instance sumber -> instance tujuan (dump, restore, verifikasi).

Modul ini TIDAK memutus apa pun di instance live. Ia bekerja pada dua `Inst` (sumber dan tujuan) yang ditentukan pemanggil:
  - uji coba (rehearse) dan tes: keduanya instance sementara di port acak, datadir sementara;
  - `lab db switch`: sumber = instance live (hanya dibaca), tujuan = instance baru di port sementara.
Rahasia (kata sandi) hanya lewat variabel lingkungan atau berkas 0600 dan tidak pernah dicetak.
"""

import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from labcli import dbver

SYS_MY = {"information_schema", "mysql", "performance_schema", "sys"}
SYS_USERS = {"root", "mysql.sys", "mysql.session", "mysql.infoschema", "mariadb.sys", "PUBLIC"}
IDENT = re.compile(r"^[A-Za-z0-9_$.@+-]{1,64}$")
MAX_BYTES = 8 << 30


# Locale eksplisit: proses tanpa terminal (launchd, cron, panel) sering punya locale kosong dan PostgreSQL menolak start.
LOCALE = {"LC_ALL": "en_US.UTF-8", "LANG": "en_US.UTF-8"}


class SwitchError(Exception):
    pass


@dataclass
class Inst:
    eng: str  # mariadb | mysql | pgsql
    ver: str
    datadir: str
    port: int
    rootpw: str
    run: str = ""  # folder soket/pid sementara
    started: bool = False
    log: str = ""
    extra: dict = field(default_factory=dict)

    @property
    def bin(self):
        return dbver.bindir(self.eng, self.ver)

    @property
    def sock(self):
        return f"{self.run}/s.sock"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def sh(cmd, env=None, inp=None, check=True, timeout=900):
    e = dict(os.environ)
    e.update(LOCALE)
    e.update(env or {})
    r = subprocess.run(cmd, env=e, input=inp, text=True, capture_output=True, timeout=timeout)
    if check and r.returncode:
        raise SwitchError(f"{Path(cmd[0]).name} gagal (kode {r.returncode}): {(r.stderr or r.stdout).strip()[-300:]}")
    return r


def my_env(i):
    return {"MYSQL_PWD": i.rootpw}


def my_cli(i, sql, extra=(), check=True):
    c = i.bin + ("mariadb" if i.eng == "mariadb" else "mysql")
    return sh([c, "-h127.0.0.1", f"-P{i.port}", "-uroot", "-N", "-B", "--raw", *extra, "-e", sql], my_env(i), check=check)


def pg_env(i):
    return {"PGPASSWORD": i.rootpw}


def pg_cli(i, sql, db="postgres", check=True, extra=()):
    # via stdin (bukan -c): beberapa perintah tidak dibungkus satu transaksi, jadi CREATE DATABASE boleh ikut
    return sh([i.bin + "psql", "-h127.0.0.1", f"-p{i.port}", "-Udev", "-d", db, "-At", "-X", "-v", "ON_ERROR_STOP=1", *extra], pg_env(i), inp=sql, check=check)


# ---------------------------------------------------------------- siklus hidup instance sementara


def new_temp(eng, ver, rootpw=None):
    base = tempfile.mkdtemp(prefix="mpsw-")
    os.chmod(base, 0o700)
    return Inst(eng, ver, f"{base}/data", free_port(), rootpw or secrets.token_urlsafe(18), run=base, log=f"{base}/server.log")


def init_start(i):
    """Buat datadir baru dan jalankan di i.port (hanya 127.0.0.1). Kata sandi root diset ke i.rootpw."""
    if i.eng == "pgsql":
        pw = Path(i.run) / "pw"
        pw.write_text(i.rootpw)
        os.chmod(pw, 0o600)
        sh([i.bin + "initdb", "-D", i.datadir, "-U", "dev", "-E", "UTF8", "--locale=en_US.UTF-8", "--auth-host=scram-sha-256", "--auth-local=trust", f"--pwfile={pw}"])
        pw.unlink()
        i.started = True  # sebelum menyalakan: pg_ctl yang kehabisan waktu bisa meninggalkan server yang tetap jalan
        sh([i.bin + "pg_ctl", "-D", i.datadir, "-l", i.log, "-w", "-t", "60", "-o", f"-p {i.port} -c listen_addresses=127.0.0.1 -c unix_socket_directories={i.run}", "start"])
        return
    if i.eng == "mysql":
        sh([i.bin + "mysqld", "--no-defaults", "--initialize-insecure", f"--datadir={i.datadir}", f"--basedir={i.bin.rsplit('/bin/', 1)[0]}"])
        srv = [i.bin + "mysqld", "--no-defaults", f"--datadir={i.datadir}", f"--basedir={i.bin.rsplit('/bin/', 1)[0]}", "--mysqlx=OFF"]
    else:
        sh([i.bin + "mariadb-install-db", "--no-defaults", f"--datadir={i.datadir}", f"--basedir={i.bin.rsplit('/bin/', 1)[0]}", "--auth-root-authentication-method=normal", "--skip-test-db"])
        srv = [i.bin + "mariadbd", "--no-defaults", f"--datadir={i.datadir}", f"--basedir={i.bin.rsplit('/bin/', 1)[0]}"]
    srv += [f"--port={i.port}", "--bind-address=127.0.0.1", f"--socket={i.sock}", f"--pid-file={i.run}/p.pid", "--skip-name-resolve"]
    logf = open(i.log, "ab")
    i.extra["proc"] = subprocess.Popen(srv, stdout=logf, stderr=logf, stdin=subprocess.DEVNULL, start_new_session=True)
    i.started = True
    cli = i.bin + ("mariadb" if i.eng == "mariadb" else "mysql")
    for _ in range(120):
        r = subprocess.run([cli, "--no-defaults", f"--socket={i.sock}", "-uroot", "-N", "-e", "SELECT 1"], capture_output=True, text=True)
        if r.returncode == 0:
            break
        if i.extra["proc"].poll() is not None:
            raise SwitchError("server tujuan berhenti saat dinyalakan: " + Path(i.log).read_text()[-300:])
        time.sleep(1)
    else:
        raise SwitchError("server tujuan tidak siap dalam 120 detik")
    setup = (
        f"CREATE USER IF NOT EXISTS 'root'@'127.0.0.1' IDENTIFIED BY '{i.rootpw}'; "
        f"ALTER USER 'root'@'127.0.0.1' IDENTIFIED BY '{i.rootpw}'; "  # mariadb-install-db sudah membuatnya tanpa sandi
        f"GRANT ALL ON *.* TO 'root'@'127.0.0.1' WITH GRANT OPTION; "
        f"ALTER USER 'root'@'localhost' IDENTIFIED BY '{i.rootpw}'; FLUSH PRIVILEGES;"
    )
    sh([cli, "--no-defaults", f"--socket={i.sock}", "-uroot", "-e", setup])


def stop(i):
    if not i.started:
        return
    try:
        if i.eng == "pgsql":
            sh([i.bin + "pg_ctl", "-D", i.datadir, "-m", "fast", "-w", "-t", "60", "stop"], check=False)
        else:
            p = i.extra.get("proc")
            if p and p.poll() is None:
                p.terminate()
                try:
                    p.wait(60)
                except subprocess.TimeoutExpired:
                    p.kill()
    finally:
        i.started = False


def destroy_temp(i):
    stop(i)
    if i.run.startswith(tempfile.gettempdir()) and Path(i.run).name.startswith("mpsw-"):
        shutil.rmtree(i.run, ignore_errors=True)


# ---------------------------------------------------------------- inventaris dan verifikasi


def user_dbs(i):
    if i.eng == "pgsql":
        r = pg_cli(i, "SELECT datname FROM pg_database WHERE NOT datistemplate AND datname <> 'postgres' ORDER BY 1")
    else:
        r = my_cli(i, "SELECT schema_name FROM information_schema.schemata ORDER BY 1")
    names = [x for x in r.stdout.split("\n") if x.strip()]
    names = [n for n in names if i.eng == "pgsql" or n not in SYS_MY]
    for n in names:
        if not IDENT.match(n):
            raise SwitchError("nama database tidak biasa; migrasi otomatis ditolak")
    return names


def table_rows(i, db):
    """{tabel: jumlah baris} eksak untuk satu database."""
    out = {}
    if i.eng == "pgsql":
        q = (
            "SELECT table_schema||'.'||table_name, (xpath('/row/c/text()', query_to_xml(format('select count(*) as c from %I.%I', table_schema, table_name), false, true, '')))[1]::text "
            "FROM information_schema.tables WHERE table_type='BASE TABLE' AND table_schema NOT IN ('pg_catalog','information_schema') ORDER BY 1"
        )
        for ln in pg_cli(i, q, db=db, extra=("-F", "\t")).stdout.splitlines():
            if "\t" in ln:
                k, v = ln.split("\t")
                out[k] = int(v)
        return out
    names = my_cli(i, f"SELECT table_name FROM information_schema.tables WHERE table_schema='{db}' AND table_type='BASE TABLE' ORDER BY 1").stdout.split("\n")
    for t in (x for x in names if x.strip()):
        if not IDENT.match(t):
            raise SwitchError("nama tabel tidak biasa; migrasi otomatis ditolak")
        out[t] = int(my_cli(i, f"SELECT COUNT(*) FROM `{db}`.`{t}`").stdout.strip())
    return out


def project_users(i):
    if i.eng == "pgsql":
        r = pg_cli(i, "SELECT rolname FROM pg_roles WHERE rolname !~ '^pg_' AND rolname <> 'dev' ORDER BY 1")
        return sorted(x for x in r.stdout.split("\n") if x.strip())
    r = my_cli(i, "SELECT CONCAT(user,'@',host) FROM mysql.user ORDER BY 1")
    return sorted(x for x in r.stdout.split("\n") if x.strip() and x.split("@")[0] not in SYS_USERS)


def fingerprint(i):
    dbs = user_dbs(i)
    return {"databases": {d: table_rows(i, d) for d in dbs}, "users": project_users(i)}


def diff(a, b):
    """Daftar perbedaan manusiawi antara dua fingerprint (kosong = identik)."""
    out = []
    for d in sorted(set(a["databases"]) | set(b["databases"])):
        x, y = a["databases"].get(d), b["databases"].get(d)
        if x is None or y is None:
            out.append(f"database {d}: hanya ada di {'sumber' if y is None else 'tujuan'}")
            continue
        for t in sorted(set(x) | set(y)):
            if x.get(t) != y.get(t):
                out.append(f"{d}.{t}: sumber={x.get(t)} tujuan={y.get(t)}")
    if a["users"] != b["users"]:
        out.append(f"pengguna berbeda: sumber={a['users']} tujuan={b['users']}")
    return out


def data_bytes(path):
    n = 0
    for root, _, files in os.walk(path):
        for f in files:
            try:
                n += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return n


# ---------------------------------------------------------------- migrasi


def migrate(src, dst, workdir):
    """Salin semua database dan pengguna dari src ke dst (dst sudah jalan dan kosong). Mengembalikan fingerprint sumber."""
    work = Path(workdir)
    work.mkdir(parents=True, exist_ok=True)
    os.chmod(work, 0o700)
    if src.eng != dst.eng:
        raise SwitchError("mesin sumber dan tujuan harus sama")
    if user_dbs(dst) or project_users(dst):
        raise SwitchError("instance tujuan tidak kosong; dibatalkan")
    before = fingerprint(src)
    if src.eng == "pgsql":
        _migrate_pg(src, dst, work, before)
    else:
        _migrate_my(src, dst, work, before)
    return before


def _private(path):
    os.chmod(path, 0o600)


def _migrate_pg(src, dst, work, before):
    roles = work / "roles.sql"
    r = sh([dst.bin + "pg_dumpall", "-h127.0.0.1", f"-p{src.port}", "-Udev", "--roles-only"], pg_env(src))
    keep = []
    for ln in r.stdout.splitlines():
        if re.match(r"^(CREATE|ALTER) ROLE dev\b", ln):  # peran bootstrap sudah ada di tujuan
            continue
        keep.append(ln)
    roles.write_text("\n".join(keep) + "\n")
    _private(roles)
    sh([dst.bin + "psql", "-h127.0.0.1", f"-p{dst.port}", "-Udev", "-d", "postgres", "-X", "-q", "-f", str(roles)], pg_env(dst), check=False)
    for d in before["databases"]:
        f = work / f"{d}.dump"
        sh([dst.bin + "pg_dump", "-h127.0.0.1", f"-p{src.port}", "-Udev", "-Fc", "-f", str(f), d], pg_env(src))
        _private(f)
        sh([dst.bin + "pg_restore", "-h127.0.0.1", f"-p{dst.port}", "-Udev", "--create", "--dbname=postgres", "--exit-on-error", str(f)], pg_env(dst))


def _my_users_sql(src):
    cmds = []
    r = my_cli(src, "SELECT user, host FROM mysql.user ORDER BY 1,2")
    for ln in r.stdout.splitlines():
        u, _, h = ln.partition("\t")
        if u in SYS_USERS or not u:
            continue
        if not IDENT.match(u) or not re.match(r"^[A-Za-z0-9_.%:-]{1,60}$", h):
            raise SwitchError("nama pengguna tidak biasa; migrasi otomatis ditolak")
        q = f"'{u}'@'{h}'"
        if src.eng == "mysql":
            # Hash MySQL (caching_sha2_password) berupa data biner: SHOW CREATE USER merusaknya. Pindahkan sebagai HEX.
            row = my_cli(src, f"SELECT plugin, HEX(authentication_string) FROM mysql.user WHERE user='{u}' AND host='{h}'").stdout.strip().split("\t")
            if len(row) != 2 or not re.fullmatch(r"[a-z0-9_]{1,40}", row[0]) or not re.fullmatch(r"[0-9A-F]*", row[1]):
                raise SwitchError(f"hash pengguna {u}@{h} tidak terbaca; migrasi otomatis ditolak")
            auth = f"IDENTIFIED WITH {row[0]} AS 0x{row[1]}" if row[1] else f"IDENTIFIED WITH {row[0]}"
            cmds.append(f"CREATE USER {q} {auth};")
        else:
            cmds.append(my_cli(src, f"SHOW CREATE USER {q}").stdout.strip() + ";")
        for g in my_cli(src, f"SHOW GRANTS FOR {q}").stdout.splitlines():
            cmds.append(g.strip().rstrip(";") + ";")
    return "\n".join(cmds) + "\n"


def _migrate_my(src, dst, work, before):
    dbs = list(before["databases"])
    dumpbin = src.bin + ("mariadb-dump" if src.eng == "mariadb" else "mysqldump")
    cli = dst.bin + ("mariadb" if dst.eng == "mariadb" else "mysql")
    users = work / "users.sql"
    users.write_text(_my_users_sql(src))
    _private(users)
    if dbs:
        f = work / "all-databases.sql"
        flags = ["--single-transaction", "--routines", "--events", "--triggers", "--databases", *dbs]
        if src.eng == "mysql":
            flags += ["--no-tablespaces", "--set-gtid-purged=OFF"]
        r = sh([dumpbin, "-h127.0.0.1", f"-P{src.port}", "-uroot", *flags], my_env(src))
        f.write_text(r.stdout)
        _private(f)
        sh([cli, "-h127.0.0.1", f"-P{dst.port}", "-uroot"], my_env(dst), inp=f.read_text())
    sh([cli, "-h127.0.0.1", f"-P{dst.port}", "-uroot"], my_env(dst), inp=users.read_text() + "FLUSH PRIVILEGES;\n")


def rehearse(src, workdir, ver):
    """Latihan penuh pada data sumber: instance tujuan sementara, migrasi, bandingkan, bersihkan. Tidak mengubah apa pun yang live."""
    dst = new_temp(src.eng, ver)
    try:
        init_start(dst)
        before = migrate(src, dst, workdir)
        after = fingerprint(dst)
        problems = diff(before, after)
        return {
            "ok": not problems,
            "problems": problems,
            "databases": len(before["databases"]),
            "tables": sum(len(t) for t in before["databases"].values()),
            "rows": sum(sum(t.values()) for t in before["databases"].values()),
            "users": len(before["users"]),
        }
    finally:
        destroy_temp(dst)


def summary_json(d):
    return json.dumps(d, ensure_ascii=False)


# ---------------------------------------------------------------- instance live (hanya dibaca) dan latihan

LIVE_PORT = {"pgsql": 5432, "mariadb": 3306, "mysql": 3307}
ROOT_KEY = {"pgsql": "POSTGRES_PASSWORD", "mariadb": "MARIADB_ROOT_PASSWORD", "mysql": "MYSQL_ROOT_PASSWORD"}


def live_inst(eng, env_path=None):
    """Instance yang sedang melayani (versi aktif dari dbver). Kata sandi dibaca dari db.env, tidak dicetak."""
    p = Path(env_path) if env_path else Path.home() / ".config/macminiops/db.env"
    root = {}
    try:
        for ln in p.read_text().splitlines():
            if "=" in ln and not ln.startswith("#"):
                k, v = ln.split("=", 1)
                root[k.strip()] = v.strip().strip("'\"")
    except OSError as e:
        raise SwitchError("db.env tidak terbaca") from e
    pw = root.get(ROOT_KEY[eng])
    if not pw:
        raise SwitchError(f"kata sandi root {dbver.LABEL[eng]} tidak ada di db.env")
    v = dbver.active(eng)
    return Inst(eng, v, dbver.datadir(eng, v), LIVE_PORT[eng], pw, started=False)


def vkey(v):
    return tuple(int(x) for x in v.split("."))


def preflight(eng, target, free_bytes=None, data_bytes_=None, exists=None):
    """Periksa hal yang bisa diperiksa tanpa mengubah apa pun. Mengembalikan daftar masalah (kosong = lolos)."""
    problems = []
    if eng not in dbver.DEFAULTS:
        return ["mesin tidak dikenal"]
    if not dbver.VER_RE.match(target or ""):
        return ["format versi tidak valid"]
    cur = dbver.active(eng)
    if target == cur:
        problems.append(f"{dbver.LABEL[eng]} {cur} sudah versi aktif")
    elif vkey(target) < vkey(cur):
        problems.append(f"menurunkan versi ({cur} -> {target}) tidak didukung: dump versi baru sering gagal dimuat di versi lama")
    probe = {"pgsql": "initdb", "mysql": "mysqld", "mariadb": "mariadbd"}[eng]
    has = exists if exists is not None else (lambda p: Path(p).exists())
    if not has(dbver.bindir(eng, target) + probe):
        problems.append(f"formula {dbver.formula(eng, target)} belum terpasang (brew install {dbver.formula(eng, target)})")
    size = data_bytes_ if data_bytes_ is not None else data_bytes(dbver.datadir(eng, cur))
    free = free_bytes if free_bytes is not None else shutil.disk_usage("/opt/homebrew/var").free
    if size > MAX_BYTES:
        problems.append("data lebih dari 8 GB: migrasi otomatis tidak didukung")
    if free < size * 3 + (1 << 30):
        problems.append(f"ruang disk kurang: butuh sekitar {(size * 3 + (1 << 30)) >> 20} MB, tersedia {free >> 20} MB")
    return problems


def cmd_rehearse(a):
    """lab db rehearse <mesin> <versi>: latihan penuh pada data live (hanya dibaca). Dump dihapus setelahnya."""
    import sys

    from labcli.core import ROOT

    eng, target = a.engine, a.version
    problems = preflight(eng, target)
    if problems:
        for p in problems:
            print("TOLAK:", p)
        sys.exit(1)
    src = live_inst(eng)
    work = Path(tempfile.mkdtemp(prefix="rehearse-", dir=str(_private_dir(ROOT / "backup"))))
    t0 = time.time()
    try:
        r = rehearse(src, work, target)
    except SwitchError as e:
        print("GAGAL:", e)
        sys.exit(1)
    finally:
        shutil.rmtree(work, ignore_errors=True)  # dump berisi data dan hash sandi: jangan ditinggal
    r["engine"], r["from"], r["to"], r["seconds"] = eng, src.ver, target, round(time.time() - t0, 1)
    if a.json:
        print(summary_json(r))
    else:
        print(f"{dbver.LABEL[eng]} {src.ver} -> {target}: {'LOLOS' if r['ok'] else 'TIDAK COCOK'}")
        print(f"  {r['databases']} database, {r['tables']} tabel, {r['rows']} baris, {r['users']} pengguna, {r['seconds']} detik")
        for p in r["problems"]:
            print("  selisih:", p)
        print("  data live tidak diubah; dump latihan sudah dihapus")
    sys.exit(0 if r["ok"] else 1)


def _private_dir(p):
    p = Path(p)
    p.mkdir(parents=True, exist_ok=True)
    os.chmod(p, 0o700)
    return p


# ---------------------------------------------------------------- daftar versi, pemasangan, alur terpandu

VER_PATTERN = {"pgsql": r"^postgresql@([0-9]{1,2})$", "mysql": r"^mysql@([0-9]{1,2}\.[0-9]{1,2})$", "mariadb": r"^mariadb@([0-9]{1,2}\.[0-9]{1,2})$"}
BREW = "/opt/homebrew/bin/brew"


def available_versions(eng, brew_search=None, installed=None):
    """Versi mesin yang dikenal Homebrew + yang terpasang. brew_search() -> daftar nama formula (bisa dilempar saat offline)."""
    cur = dbver.active(eng)
    pat = re.compile(VER_PATTERN[eng])
    names, note = set(), ""
    try:
        out = (
            brew_search
            or (
                lambda: (
                    subprocess.run([BREW, "search", "--formulae", f"/^{dbver.FORMULA[eng]}@/"], capture_output=True, text=True, timeout=60, env=dict(os.environ, HOMEBREW_NO_AUTO_UPDATE="1")).stdout
                )
            )
        )()
        names = {ln.strip() for ln in out.splitlines() if ln.strip()}
    except Exception:  # offline atau brew bermasalah: tetap tampilkan yang terpasang
        note = "daftar Homebrew tidak terbaca; hanya versi terpasang yang ditampilkan"
    have = installed if installed is not None else {p.name for p in Path(dbver.BREW_OPT).glob(f"{dbver.FORMULA[eng]}@*")}
    vers = {}
    for n in names | set(have) | {dbver.formula(eng, cur)}:
        m = pat.match(n)
        if m:
            vers[m.group(1)] = n in have
    rows = []
    for v in sorted(vers, key=vkey):
        rows.append({"version": v, "installed": vers[v], "active": v == cur, "newer": vkey(v) > vkey(cur), "formula": dbver.formula(eng, v)})
    return {"engine": eng, "label": dbver.LABEL[eng], "active": cur, "versions": rows, "note": note}


def cmd_versions(a):
    d = available_versions(a.engine)
    print(summary_json(d))


def install_formula(eng, ver, log=print, runner=None, retries=3, sleep=time.sleep):
    """brew install --skip-post-install (tidak menyentuh var/mysql). PostgreSQL: lalu symlink post_install dan buang cluster kosong."""
    from labcli.dbcutdrv import fresh_pg_cluster

    run = runner or (lambda cmd: subprocess.run(cmd, capture_output=True, text=True, env=dict(os.environ, HOMEBREW_NO_AUTO_UPDATE="1", HOMEBREW_NO_INSTALL_CLEANUP="1")))
    f = dbver.formula(eng, ver)
    if not dbver.VER_RE.match(ver):
        raise SwitchError("format versi tidak valid")
    if Path(dbver.BREW_OPT, f).exists():
        log(f"{f} sudah terpasang")
    else:
        for i in range(1, retries + 1):
            log(f"memasang {f} (percobaan {i}/{retries})...")
            r = run([BREW, "install", "--skip-post-install", f])
            if r.returncode == 0:
                break
            sleep(5)
        else:
            raise SwitchError(f"brew install {f} gagal; tidak ada yang diubah")
    if eng == "pgsql" and not Path(f"/opt/homebrew/share/{f}").exists():
        run([BREW, "postinstall", f])  # membuat symlink share/lib yang dibutuhkan biner keg-only
        d = Path(dbver.datadir("pgsql", ver))
        if d.exists() and fresh_pg_cluster(d):  # post_install ikut membuat cluster kosong: buang hanya bila benar-benar kosong
            shutil.rmtree(d)
            log("cluster kosong bawaan post_install dibuang")


def cmd_install(a):
    try:
        install_formula(a.engine, a.version)
    except SwitchError as e:
        print("GAGAL:", e)
        raise SystemExit(1) from e
    print("OK")


def cmd_upgrade(a):
    """lab db upgrade <mesin> <versi> [--rehearse-only] --yes: pasang -> latih -> (ganti). Satu alur terpandu untuk panel."""
    import sys

    from labcli import dbcut, dbcutdrv
    from labcli.core import ROOT

    eng, target = a.engine, a.version
    if not dbver.VER_RE.match(target or "") or eng not in dbver.DEFAULTS:
        print("TOLAK: mesin atau versi tidak valid")
        sys.exit(1)
    cur = dbver.active(eng)
    if target == cur or vkey(target) < vkey(cur):
        # exists=True: di sini hanya soal urutan versi; ketersediaan formula ditangani tahap pemasangan
        for p in preflight(eng, target, free_bytes=1 << 50, data_bytes_=0, exists=lambda p: True) or ["versi tidak valid"]:
            print("TOLAK:", p)
        sys.exit(1)
    if not a.yes:
        print(f"Rencana: pasang {dbver.formula(eng, target)} bila perlu, latihan pada data live (hanya membaca), {'berhenti di situ' if a.rehearse_only else 'lalu ganti versi'}. Tambahkan --yes.")
        sys.exit(2)
    try:
        lock = dbcutdrv.take_lock()
    except SwitchError as e:
        print("TOLAK:", e)
        sys.exit(1)
    work = None
    try:
        print(f"[tahap 1/3] memasang {dbver.formula(eng, target)}", flush=True)
        install_formula(eng, target, log=lambda m: print("  " + m, flush=True))
        problems = preflight(eng, target)
        if problems:
            raise SwitchError("; ".join(problems))
        print("[tahap 2/3] latihan pada data live (hanya membaca; dump dihapus setelahnya)", flush=True)
        src = live_inst(eng)
        wk = Path(tempfile.mkdtemp(prefix="rehearse-", dir=str(_private_dir(ROOT / "backup"))))
        try:
            r = rehearse(src, wk, target)
        finally:
            shutil.rmtree(wk, ignore_errors=True)
        print(f"  hasil latihan: {'LOLOS' if r['ok'] else 'TIDAK COCOK'} ({r['databases']} database, {r['tables']} tabel, {r['rows']} baris, {r['users']} pengguna)", flush=True)
        if not r["ok"]:
            for p in r["problems"][:5]:
                print("  selisih:", p)
            raise SwitchError("latihan tidak cocok; versi tidak diganti")
        if a.rehearse_only:
            print(f"SELESAI: latihan lolos. {dbver.formula(eng, target)} terpasang; versi aktif tetap {cur}.", flush=True)
            return
        print("[tahap 3/3] mengganti versi (bekukan tulis, salin, verifikasi, tukar layanan; gagal = kembali otomatis)", flush=True)
        work = _private_dir(ROOT / "backup") / f"db-switch-{time.strftime('%Y%m%d-%H%M%S')}"
        res = dbcut.switch(dbcutdrv.make(eng, target), target, work, log=lambda m: print("  " + m, flush=True))
        print(
            f"SELESAI: {dbver.label(eng, target)} melayani di port yang sama ({res['databases']} database, {res['tables']} tabel, {res['seconds']} detik). Data {dbver.label(eng, cur)} masih ada. Dump: {work}",
            flush=True,
        )
    except SwitchError as e:
        print("GAGAL:", e, flush=True)
        if work:
            print(f"  dump dan log kerja: {work}", flush=True)
        sys.exit(1)
    finally:
        lock.unlink(missing_ok=True)
