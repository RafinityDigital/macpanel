"""lab setup: lengkapi pemasangan dari nol. Dipanggil install.sh dan aman diulang.

  lab setup check            periksa tiap bagian yang dibutuhkan panel; keluar 1 bila panel tidak bisa dipakai
  lab setup agents           jadwal backup dan rotasi log (install.sh lama tidak pernah memasangnya)
  lab setup upgrade          perubahan rilis di luar biner panel: batas tunggu nginx situs panel, jadwal lewat panel, pengejar backup terlewat
  lab setup certs            buat ulang sertifikat situs yang berkasnya hilang (mis. situs dari backup)
  lab setup workers          pasang lagi worker dan cron yang disimpan `lab uninstall --level 2`
  lab setup db MESIN         pasang satu database, buat kata sandi root, jalankan di loopback
  lab setup stack            PHP, database, Redis, Composer, Node/Python/Go; tanpa --yes hanya rencana

Data yang sudah ada tidak pernah ditimpa. Tidak memakai sudo; langkah yang butuh sudo hanya dicetak.
MACPANEL_BREW_PREFIX hanya untuk tes: mengganti /opt/homebrew dan mendahulukan perintah tiruan di <prefix>/bin.
"""

import json
import os
import plistlib
import re
import secrets
import shutil
import socket
import time
from pathlib import Path

from labcli import backup, backupcatch, dbver, launchd, pkglock
from labcli import dbswitch as sw
from labcli.core import BREW, HOME, LABBIN, MISE, OPS, ROOT, SITES, UID, sh, stream, tld
from labcli.dbcore import CRED, write_env_file

FAKE = os.environ.get("MACPANEL_BREW_PREFIX")
PREFIX = Path(FAKE or "/opt/homebrew")
LAUNCH = HOME / "Library/LaunchAgents"
LOGS = HOME / "Library/Logs"
SAVED = OPS / "saved-agents"  # ditulis `lab uninstall --level 2`
PANEL_LABEL = "com.macminiops.panel"
LOGROTATE_LABEL = "com.macminiops.logrotate"
PG_GUARD_LABEL = "com.macminiops.pg-guard"
PANEL_URL = "http://127.0.0.1:9100/healthz"
KEY_SERVICE = "panel-totp-key"
CORE_FORMULAE = ("nginx", "mkcert", "dnsmasq", "sqlite")
LANG = "id"


class SetupError(Exception):
    pass


def t(id_, en):
    return en if LANG == "en" else id_


def reason(e):
    """Alasan galat dalam bahasa keluaran. Modul bersama (dbswitch, dbcore, domain) menulisnya dalam bahasa Indonesia."""
    if LANG != "en":
        return str(e)
    from labcli.shared_en import translate

    return translate(str(e)) or str(e)


def tool(name, default):
    """Perintah sistem dengan jalur tetap; di tes, tiruan di <prefix>/bin didahulukan supaya sistem asli tidak tersentuh."""
    p = PREFIX / "bin" / name
    return str(p) if FAKE and p.exists() else default


def lc(*a):
    return sh([tool("launchctl", "/bin/launchctl"), *a])


# ---------------------------------------------------------------- LaunchAgent


def agent_env():
    e = {"HOME": str(HOME), "PATH": "/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"}
    if ROOT != HOME / "MacPanel":
        e["MACPANEL_HOME"] = str(ROOT)  # launchd tidak membaca profil shell: akar di luar bawaan harus disebut di plist
    return e


def script_agent(label, script, log, **schedule):
    return {
        "Label": label,
        "ProgramArguments": ["/bin/bash", str(OPS / "scripts" / script)],
        "EnvironmentVariables": agent_env(),
        "StandardOutPath": str(LOGS / log),
        "StandardErrorPath": str(LOGS / log),
        **schedule,
    }


def disabled(label):
    return any(f'"{label}"' in ln and "=> disabled" in ln for ln in lc("print-disabled", f"gui/{UID}").stdout.splitlines())


def _broken(path):
    """True bila plist tidak terbaca atau skrip yang dituju sudah tidak ada."""
    args = launchd.read_plist(path).get("ProgramArguments")
    return not args or not Path(args[-1] if args[0] == "/bin/bash" else args[0]).exists()


def ensure_agent(label, data):
    """Pasang dan muat LaunchAgent. Plist yang masih sah (jadwal Anda) dibiarkan; label yang Anda matikan tetap mati."""
    p = LAUNCH / f"{label}.plist"
    LAUNCH.mkdir(parents=True, exist_ok=True)
    LOGS.mkdir(parents=True, exist_ok=True)
    if not p.exists() or _broken(p):
        if p.exists():
            shutil.copy2(p, f"{p}.bak-{time.strftime('%Y%m%d-%H%M%S')}")
        p.write_bytes(plistlib.dumps(data))
        p.chmod(0o644)
        lc("bootout", f"gui/{UID}/{label}")
        launchd.wait_gone(lc, f"gui/{UID}/{label}")
    if disabled(label):
        print("  " + t(f"{label}: terpasang, dibiarkan mati (Anda mematikannya)", f"{label}: installed, left off (you turned it off)"))
        return
    if lc("print", f"gui/{UID}/{label}").returncode:
        r = launchd.bootstrap(lc, f"gui/{UID}", p)
        if r.returncode:
            raise SetupError(f"{label}: launchctl bootstrap: {(r.stderr or r.stdout).strip()[-200:]}")
    print(f"  {label}: OK")


def agents():
    ensure_agent(backup.BK_LABEL, backup.bk_default_plist())
    ensure_agent(backupcatch.LABEL, backupcatch.agent_plist())
    ensure_agent(LOGROTATE_LABEL, script_agent(LOGROTATE_LABEL, "logrotate.sh", "macminiops-logrotate.log", Nice=10, StartCalendarInterval={"Hour": 3, "Minute": 10}))


def nginx_reload_or_undo(undo):
    """`nginx -t` lalu reload. Ditolak: undo() dipanggil dan SetupError. nginx yang sedang mati membaca konfigurasi baru saat ia naik."""
    ng = str(PREFIX / "bin/nginx")
    r = sh([ng, "-t"])
    if r.returncode:
        undo()
        raise SetupError(t("nginx menolak perubahan, berkas lama dipulihkan: ", "nginx rejected the change, the old file was restored: ") + (r.stderr or r.stdout).strip()[-200:])
    sh([ng, "-s", "reload"])


def panel_snippet():
    """panel_proxy.conf yang terpasang mengikuti rilis ini. Aturannya sama dengan `place` di install.sh: hanya salinan persis rilis lama yang diganti, jadi yang
    pernah Anda ubah sendiri tidak disentuh."""
    rel = "nginx/snippets/panel_proxy.conf"
    repo, snip = OPS / "panel", OPS / rel
    new = (repo / rel).read_text()
    if not snip.exists():
        snip.write_text(new)
        return
    have = snip.read_text()
    if have == new:
        return
    git = ["git", "-C", str(repo)]
    if not any(sh([*git, "show", f"{c}:{rel}"]).stdout == have for c in sh([*git, "log", "--format=%H", "--", rel]).stdout.split()):
        print("  " + t(f"situs panel: {snip} Anda ubah sendiri; tidak disentuh", f"panel site: you changed {snip}; left alone"))
        return
    shutil.copy2(snip, OPS / f"nginx/panel_proxy.conf.bak-{time.strftime('%Y%m%d-%H%M%S')}")

    def put(body):
        tmp = snip.with_name(".panel_proxy.conf.tmp")
        tmp.write_text(body)
        os.replace(tmp, snip)

    put(new)
    nginx_reload_or_undo(lambda: put(have))
    print("  " + t("situs panel: aturan nginx disamakan dengan rilis ini", "panel site: nginx rules now match this release"))


def panel_site():
    """Situs panel memakai panel_proxy.conf (batas tunggu 1 jam) alih-alih proxy.conf (300 detik, tetap untuk situs lain)."""
    conf, snip = OPS / "nginx/sites/panel.conf", OPS / "nginx/snippets/panel_proxy.conf"
    if not conf.exists():
        return
    panel_snippet()
    text = conf.read_text()
    old, new = f"include {OPS}/nginx/snippets/proxy.conf;", f"include {snip};"
    if new in text:
        print("  " + t("situs panel: sudah memakai batas tunggu panjang", "panel site: already uses the long timeout"))
        return
    if old not in text:
        print("  " + t(f"situs panel: {conf} Anda ubah sendiri; tidak disentuh", f"panel site: you changed {conf}; left alone"))
        return
    shutil.copy2(conf, OPS / f"nginx/panel.conf.bak-{time.strftime('%Y%m%d-%H%M%S')}")  # di luar sites/: tidak dimuat nginx

    def put(body):
        tmp = conf.with_name(".panel.conf.tmp")
        tmp.write_text(body)
        os.replace(tmp, conf)

    put(text.replace(old, new))
    nginx_reload_or_undo(lambda: put(text))
    print("  " + t("situs panel: batas tunggu nginx menjadi 1 jam", "panel site: nginx now waits up to 1 hour"))


def jobs_via_panel():
    """Jadwal yang dipasang versi lama menjalankan bash atau python langsung, dan ditolak macOS di disk eksternal. Jam dan keadaan mati dipertahankan."""
    from labcli import autoupdate, backuploc

    for job, path in (("backup", backup.BK_PLIST), ("backup-mount", backuploc.MOUNT_PLIST), ("backup-catchup", backupcatch.PLIST), ("auto-update", autoupdate.AGENTS / f"{autoupdate.LABEL}.plist")):
        pl = launchd.read_plist(path)
        old = pl.get("ProgramArguments") or []
        new = launchd.via_panel(job, old)
        if new == old or not any(str(x).endswith(("/backup.sh", "/lab")) for x in old):
            continue
        shutil.copy2(path, f"{path}.bak-{time.strftime('%Y%m%d-%H%M%S')}")
        pl["ProgramArguments"] = new
        path.write_bytes(plistlib.dumps(pl))
        label = pl["Label"]
        if not disabled(label):
            r = launchd.reload_job(lc, f"gui/{UID}", label, path)
            if r.returncode:
                raise SetupError(f"launchctl {label}: " + (r.stderr or r.stdout).strip()[-200:])
        print("  " + t(f"{label}: kini dijalankan lewat panel, supaya bisa membaca disk eksternal", f"{label}: now runs through the panel, so it can read external disks"))


PANEL_JOB_WAIT = 60  # kali 2 detik


def refresh_panel_jobs():
    """Muat ulang jadwal yang dijalankan biner panel. macOS mengikat LaunchAgent pada tanda tangan biner saat dimuat: sesudah biner diganti, jalan berikutnya
    dimatikan sekali ("Launch Constraint Violation"), jadi backup malam sesudah rilis terlewat tanpa kabar. Yang sedang berjalan ditunggu, tidak diputus."""
    panel, failed = str(launchd.panel_bin()), []

    def state(label):
        r = lc("print", f"gui/{UID}/{label}")
        return None if r.returncode else bool(re.search(r"^\tstate = running", r.stdout, re.M))

    for path in sorted(LAUNCH.glob("*.plist")):
        pl = launchd.read_plist(path)
        label = pl.get("Label")
        if not label or (pl.get("ProgramArguments") or [])[:2] != [panel, "job"]:
            continue
        running = state(label)
        for _ in range(PANEL_JOB_WAIT):
            if not running:
                break
            launchd._pause(None, 2)
            running = state(label)
        if running is None:  # sengaja dimatikan
            continue
        if running:
            print(
                "  "
                + t(f"{label}: sedang berjalan, jadi tidak dimuat ulang. Sesudah selesai: lab setup upgrade", f"{label}: still running, so it was not reloaded. Once it finishes: lab setup upgrade")
            )
            continue
        r = launchd.reload_job(lc, f"gui/{UID}", label, path)
        if r.returncode:
            failed.append(f"{label}: " + (r.stderr or r.stdout).strip()[-200:])
    if failed:
        raise SetupError("launchctl " + "; ".join(failed))


def upgrade():
    """Perubahan rilis yang tidak ikut `go build`. Dipanggil scripts/deploy.sh dan install.sh; mengulang tidak mengubah apa pun."""
    panel_site()
    jobs_via_panel()
    if backup.BK_PLIST.exists():  # tanpa jadwal backup tidak ada yang dikejar
        ensure_agent(backupcatch.LABEL, backupcatch.agent_plist())
    refresh_panel_jobs()


def workers():
    """Kembalikan worker/cron yang definisinya disimpan uninstall tingkat 2. Yang sudah ada di LaunchAgents tidak ditimpa."""
    done = 0
    for src in sorted(SAVED.glob("com.lab.*.plist")) if SAVED.is_dir() else []:
        d = launchd.read_plist(src)
        label, folder = d.get("Label"), d.get("WorkingDirectory", str(HOME))
        if not label:
            print("  " + t(f"dilewati (rusak): {src.name}", f"skipped (unreadable): {src.name}"))
            continue
        dst = LAUNCH / src.name
        if src.stem != label or dst.exists():
            print("  " + t(f"dilewati (sudah ada atau versi lama): {src.name}", f"skipped (already present or an older copy): {src.name}"))
            continue
        if not Path(folder).is_dir():
            print("  " + t(f"dilewati, folder situsnya belum ada: {label} ({folder})", f"skipped, its site folder is missing: {label} ({folder})"))
            continue
        LAUNCH.mkdir(parents=True, exist_ok=True)
        (LOGS / "lab").mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        dst.chmod(0o644)
        r = launchd.bootstrap(lc, f"gui/{UID}", dst)
        if r.returncode:
            dst.unlink()
            raise SetupError(f"{label}: launchctl bootstrap: {(r.stderr or r.stdout).strip()[-200:]}")
        src.unlink()
        done += 1
        print(f"  {label}: OK")
    print(t(f"{done} worker/cron dipasang lagi", f"{done} workers/cron jobs reinstalled"))


# ---------------------------------------------------------------- sertifikat situs


def certs():
    """Buat sertifikat mkcert untuk conf situs yang menunjuk berkas .pem yang tidak ada. Tanpa ini nginx menolak SEMUA situs."""
    made = 0
    for conf in sorted(SITES.glob("*.conf")) if SITES.is_dir() else []:
        text = conf.read_text(errors="replace")
        pem, key = (re.search(rf"^\s*{k}\s+([^;]+);", text, re.M) for k in ("ssl_certificate", "ssl_certificate_key"))
        names = re.search(r"^\s*server_name\s+([^;]+);", text, re.M)
        if not (pem and key and names):
            continue
        pem, key = Path(pem.group(1).strip()), Path(key.group(1).strip())
        if pem.exists() and key.exists():
            continue
        hosts = [n for n in names.group(1).split() if re.fullmatch(r"(\*\.)?[a-z0-9.-]+", n)]
        if pem.parent != PREFIX / "etc/nginx/certs" or not hosts:
            print("  " + t(f"dilewati, bukan sertifikat panel: {conf.name} ({pem})", f"skipped, not a panel certificate: {conf.name} ({pem})"))
            continue
        pem.parent.mkdir(parents=True, exist_ok=True)
        r = sh([str(PREFIX / "bin/mkcert"), "-cert-file", str(pem), "-key-file", str(key), *hosts])
        if r.returncode:
            raise SetupError(f"mkcert {hosts[0]}: {(r.stderr or r.stdout).strip()[-200:]}")
        key.chmod(0o600)
        made += 1
        print("  " + t(f"sertifikat dibuat: {', '.join(hosts)}", f"certificate created: {', '.join(hosts)}"))
    return made


# ---------------------------------------------------------------- database

MARIADB_CNF = """# MariaDB (dikelola MacPanel). Dibaca lewat --defaults-file; TIDAK memakai etc/my.cnf.d (itu milik MySQL).
[client]
socket = /tmp/mysql.sock

[mysqld]
datadir = {data}
socket = /tmp/mysql.sock
port = 3306
bind-address = 127.0.0.1
skip-name-resolve
character-set-server = utf8mb4
collation-server = utf8mb4_unicode_ci
max_connections = 100

!includedir {etc}/mariadb/my.cnf.d
"""
MYSQL_CNF = """# Dikelola MacPanel: MySQL di port 3307 (3306 milik MariaDB), hanya loopback.
[mysqld]
bind-address = 127.0.0.1
port = 3307
socket = /tmp/mysql-3307.sock
mysqlx = OFF
"""


def root_keys():
    try:
        lines = (CRED / "db.env").read_text().splitlines()
    except OSError:
        return {}
    return {k.strip(): v.strip().strip("'\"") for k, _, v in (ln.partition("=") for ln in lines if "=" in ln and not ln.startswith("#"))}


def data_dir(eng, ver):
    """Folder data yang dipakai versi ini. Setelah `lab db switch`, MySQL dan MariaDB memakai folder berakhiran versi."""
    switched = Path(f"{dbver.VAR}/{dbver.FORMULA[eng]}-{ver}")
    return switched if eng != "pgsql" and switched.exists() else Path(dbver.datadir(eng, ver))


def write_db_config(eng, data):
    etc = PREFIX / "etc"
    if eng == "mariadb":
        (etc / "mariadb/my.cnf.d").mkdir(parents=True, exist_ok=True)
        cnf = etc / "mariadb/my.cnf"
        if not cnf.exists():
            cnf.write_text(MARIADB_CNF.format(data=data, etc=etc))
    elif eng == "mysql":
        (etc / "my.cnf.d").mkdir(parents=True, exist_ok=True)
        own, cnf, inc = etc / "my.cnf.d/10-local.cnf", etc / "my.cnf", f"!includedir {etc}/my.cnf.d"
        if not own.exists():
            own.write_text(MYSQL_CNF)
        text = cnf.read_text() if cnf.exists() else ""
        if inc not in text:  # tanpa baris ini MySQL naik di 3306 dan bertabrakan dengan MariaDB
            if text:
                shutil.copy2(cnf, f"{cnf}.bak-{time.strftime('%Y%m%d-%H%M%S')}")
            cnf.write_text(text.rstrip("\n") + f"\n\n{inc}\n")


def init_data(eng, ver, data, pw):
    """Inisialisasi di folder sementara di sebelah tujuan lalu ganti nama: kegagalan tidak meninggalkan folder data setengah jadi."""
    if not re.fullmatch(r"[A-Za-z0-9._+=:,@%^-]{8,100}", pw):
        raise SetupError(t("kata sandi root di db.env memuat karakter yang tidak didukung", "the root password in db.env contains unsupported characters"))
    inst = sw.new_temp(eng, ver, rootpw=pw)
    tmp = data.with_name(f"{data.name}.setup-{time.strftime('%Y%m%d-%H%M%S')}")
    inst.datadir = str(tmp)
    try:
        data.parent.mkdir(parents=True, exist_ok=True)
        sw.init_start(inst)
        sw.stop(inst)
        write_env_file(CRED / "db.env", {sw.ROOT_KEY[eng]: pw})
        if data.exists():
            data.rmdir()  # hanya berhasil bila kosong
        tmp.rename(data)
    finally:
        sw.destroy_temp(inst)
        if tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)


def start_db(eng, ver, data):
    if eng == "mariadb":
        base = f"{dbver.BREW_OPT}/{dbver.formula(eng, ver)}"
        label = dbver.LAUNCHD_LABEL["mariadb"]
        log = str(LOGS / "mariadb.log")
        lc("enable", f"gui/{UID}/{label}")  # perintah ini menyalakan database; tanda Stop yang tertinggal membuat ensure_agent membiarkannya mati
        ensure_agent(
            label,
            {
                "Label": label,
                "ProgramArguments": [f"{base}/bin/mariadbd", f"--defaults-file={PREFIX}/etc/mariadb/my.cnf", f"--basedir={base}"],
                "RunAtLoad": True,
                "KeepAlive": True,
                "ThrottleInterval": 30,
                "Umask": 63,
                "WorkingDirectory": str(data),
                "StandardOutPath": log,
                "StandardErrorPath": log,
            },
        )
        return
    if eng == "mysql" and dbver.service_kind("mysql") == "launchd":
        from labcli.dbcutdrv import mysql_plist

        label = dbver.LAUNCHD_LABEL["mysql"]
        lc("enable", f"gui/{UID}/{label}")
        ensure_agent(label, plistlib.loads(mysql_plist(label, dbver.formula(eng, ver), data, LOGS / "mysql.log")))
        return
    r = sh([BREW, "services", "start", dbver.formula(eng, ver)])
    if r.returncode:
        raise SetupError((r.stderr or r.stdout).strip()[-300:])
    if eng == "pgsql":  # postmaster.pid basi setelah mati listrik membuat PostgreSQL menolak naik
        d = script_agent(PG_GUARD_LABEL, "pg-stale-pid-guard.sh", "macminiops-pg-guard.log", RunAtLoad=True, StartInterval=60)
        d["EnvironmentVariables"].update(PGDATA=str(data), PG_LABEL=f"sh.brew.{dbver.formula(eng, ver)}")
        ensure_agent(PG_GUARD_LABEL, d)


def answers(eng):
    try:
        i = sw.live_inst(eng)
        return (sw.pg_cli(i, "SELECT 1", check=False) if eng == "pgsql" else sw.my_cli(i, "SELECT 1", check=False)).returncode == 0
    except (sw.SwitchError, OSError):
        return False


def port_open(port):
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def setup_db(eng, tries=60, sleep=time.sleep):
    from labcli.dbcutdrv import aside, fresh_pg_cluster

    ver, name = dbver.active(eng), dbver.label(eng)
    if answers(eng):
        print(t(f"OK: {name} sudah berjalan", f"OK: {name} is already running"))
        return
    sw.install_formula(eng, ver, log=lambda m: print("  " + m, flush=True))
    data, pw = data_dir(eng, ver), root_keys().get(sw.ROOT_KEY[eng])
    if eng == "pgsql" and not pw and fresh_pg_cluster(data):
        aside(data, time.strftime("%Y%m%d-%H%M%S"), "fresh")  # cluster kosong bawaan Homebrew: tanpa kata sandi
    used = data.is_dir() and any(data.iterdir())
    if used and not pw:
        raise SetupError(
            t(
                f"data {name} sudah ada di {data}, tetapi kata sandi root-nya tidak ada di db.env. Data tidak disentuh. Pulihkan db.env dari backup, atau pindahkan folder itu bila memang tidak dipakai",
                f"{name} data already exists in {data} but its root password is not in db.env. The data was not touched. Restore db.env from a backup, or move that folder away if you do not need it",
            )
        )
    port = sw.LIVE_PORT[eng]
    if not used and port_open(port):
        raise SetupError(t(f"port {port} sudah dipakai program lain; tidak ada yang diubah", f"port {port} is already used by another program; nothing was changed"))
    write_db_config(eng, data)
    if not used:
        print("  " + t(f"menyiapkan data baru di {data}", f"creating a new data folder in {data}"), flush=True)
        init_data(eng, ver, data, pw or secrets.token_urlsafe(18))
    start_db(eng, ver, data)
    for _ in range(tries):
        if answers(eng):
            print(t(f"OK: {name} berjalan di 127.0.0.1:{port}; kata sandi root ada di {CRED / 'db.env'}", f"OK: {name} is running on 127.0.0.1:{port}; its root password is in {CRED / 'db.env'}"))
            return
        sleep(1)
    raise SetupError(
        t(
            f"{name} tidak menjawab di port {port}; lihat lognya: lab service logs {'postgresql' if eng == 'pgsql' else eng}",
            f"{name} does not answer on port {port}; read its log: lab service logs {'postgresql' if eng == 'pgsql' else eng}",
        )
    )


# ---------------------------------------------------------------- tumpukan yang umum dipakai


def stack_steps(php=("8.4", "8.5"), db="mariadb", redis=True, runtimes=True):
    """[(keterangan, argv)]. Tiap langkah memakai perintah yang sama dengan tombol di panel."""
    S = [(f"PHP {v}", [LABBIN, "php", "install", v]) for v in php]
    if php:
        S.append(("Composer", [LABBIN, "composer", "install"]))
    if db != "none":
        S.append((dbver.label(db), [LABBIN, "setup", "db", db, "--lang", LANG]))
    if redis:
        S += [("Redis", [BREW, "install", "redis"]), (t("jalankan Redis", "start Redis"), [LABBIN, "service", "start", "redis"])]
    if runtimes:
        if not Path(MISE).exists():
            S.append(("mise", [BREW, "install", "mise"]))
        S += [(f"{n} ({v})", [LABBIN, "runtime", "use", n, v]) for n, v in (("node", "lts"), ("python", "3.13"), ("go", "latest"), ("pnpm", "latest"))]
    return S


def run_steps(steps):
    """Jalankan semua; satu kegagalan tidak menghentikan yang lain. Mengembalikan keterangan langkah yang gagal."""
    bad = []
    for i, (what, argv) in enumerate(steps, 1):
        print(f"[{i}/{len(steps)}] {what}", flush=True)
        if stream(argv):
            bad.append(what)
            print("  " + t(f"GAGAL: {what}", f"FAILED: {what}"), flush=True)
    return bad


def stack(a):
    php = [v for v in a.php.split(",") if v and v != "none"]
    if any(not re.fullmatch(r"\d{1,2}\.\d{1,2}", v) for v in php):
        raise SetupError(t("--php: daftar versi dipisah koma, mis. 8.4,8.5, atau none", "--php: comma-separated versions such as 8.4,8.5, or none"))
    steps = stack_steps(php, a.db, not a.no_redis, not a.no_runtimes)
    if not a.yes:
        print(t("Yang akan dipasang:", "Would install:"))
        for what, _ in steps:
            print(f"  - {what}")
        print(t("Belum ada yang dipasang. Tambahkan --yes untuk menjalankan.", "Nothing was installed. Add --yes to run it."))
        return 0
    bad = run_steps(steps)
    if bad:
        print(
            t("Gagal: ", "Failed: ") + ", ".join(bad) + t(". Jalankan perintah yang sama lagi; yang sudah terpasang dilewati.", ". Run the same command again; what is already installed is skipped.")
        )
        return 1
    return 0


# ---------------------------------------------------------------- pemeriksaan akhir


def http_code(*args):
    r = sh([tool("curl", "/usr/bin/curl"), "-s", "-o", "/dev/null", "-m", "5", "-w", "%{http_code}", *args])
    return r.stdout.strip()


def caroot():
    try:
        out = sh([str(PREFIX / "bin/mkcert"), "-CAROOT"]).stdout.strip()
    except OSError:
        return None
    return Path(out) / "rootCA.pem" if out else None


def users():
    try:
        r = sh([str(OPS / "panel/panel"), "user", "list"])
    except OSError:
        return []
    return [ln.split()[0] for ln in r.stdout.splitlines() if ln.strip()] if r.returncode == 0 else []


def checks(wait=0, sleep=time.sleep):
    """[(id, tingkat, lolos, keterangan, langkah berikutnya)]. Tingkat `must`: tanpa ini panel tidak bisa dibuka. `todo`: urusan Anda atau pelengkap."""
    from labcli import backupdest, dnscheck

    out = []
    add = lambda id_, level, ok, what, fix="": out.append((id_, level, bool(ok), what, "" if ok else fix))
    zone, panel = tld(), OPS / "panel/panel"
    host = f"panel.{zone}"
    again = t("jalankan install.sh lagi", "run install.sh again")
    missing = [f for f in CORE_FORMULAE if not (PREFIX / "opt" / f).exists()]
    add("packages", "must", not missing, t("paket Homebrew inti", "core Homebrew packages"), "brew install " + " ".join(missing))
    add("binary", "must", os.access(panel, os.X_OK), t("program panel", "panel binary"), again)
    add("ui", "must", (OPS / "panel/ui/dist/index.html").exists(), t("tampilan panel (ui/dist)", "panel interface (ui/dist)"), again)
    key = sh([tool("security", "/usr/bin/security"), "find-generic-password", "-a", "panel", "-s", KEY_SERVICE]).returncode == 0
    lang = t("", " --lang en")  # `panel` answers in Indonesian unless told otherwise, also when it shows the 2FA key that appears only once
    add("key", "must", key, t("kunci enkripsi 2FA di Keychain", "2FA encryption key in the Keychain"), f"{panel} init-key{lang}")
    loaded = lc("print", f"gui/{UID}/{PANEL_LABEL}").returncode == 0
    add("agent", "must", loaded, "LaunchAgent panel", f"launchctl bootstrap gui/$(id -u) {LAUNCH / (PANEL_LABEL + '.plist')}")
    code = http_code(PANEL_URL)
    for _ in range(wait if loaded else 0):
        if code == "200":
            break
        sleep(1)
        code = http_code(PANEL_URL)
    add("answers", "must", code == "200", t("panel menjawab di 127.0.0.1:9100", "panel answers on 127.0.0.1:9100"), t("lihat", "read") + f" {LOGS / 'panel.log'}")
    try:
        r = sh([str(PREFIX / "bin/nginx"), "-t"])
        good, why = r.returncode == 0, next((ln for ln in r.stderr.splitlines() if "[emerg]" in ln), "")[-200:]
    except OSError:
        good, why = False, "nginx?"
    add("nginx_conf", "must", good, t("konfigurasi nginx", "nginx configuration"), why or "nginx -t")
    ca = caroot()
    trust = ["--cacert", str(ca)] if ca and ca.exists() else []
    code = http_code("--noproxy", "*", *trust, "--resolve", f"{host}:443:127.0.0.1", f"https://{host}/healthz")
    add("https", "must", code == "200", f"https://{host} " + t("lewat nginx", "through nginx"), t("jalankan: ", "run: ") + "brew services restart nginx; lab nginx test")
    add("admin", "todo", users(), t("akun admin", "admin account"), f"{panel} user add <{t('nama', 'name')}>{lang}")
    trusted = ca and ca.exists() and sh([tool("security", "/usr/bin/security"), "verify-cert", "-c", str(ca)]).returncode == 0
    add("ca", "todo", trusted, t("sertifikat lokal dipercaya Mac ini", "this Mac trusts the local certificates"), "mkcert -install")
    ip = dnscheck.system_lookup(host)
    add("dns", "todo", ip and (ip.startswith("127.") or ip in dnscheck.own_ips()), t(f"nama {host} terjawab di Mac ini", f"{host} resolves on this Mac"), dns_command(zone))
    for label, what in ((backup.BK_LABEL, t("jadwal backup", "backup schedule")), (LOGROTATE_LABEL, t("rotasi log", "log rotation"))):
        add(label.rsplit(".", 1)[1], "todo", (LAUNCH / f"{label}.plist").exists() and (disabled(label) or lc("print", f"gui/{UID}/{label}").returncode == 0), what, "lab setup agents")
    dest = backupdest.read_dest()
    add("backup_disk", "todo", dest["BACKUP_DIR"] or dest["OFFSITE_DIR"], t("backup ke disk lain", "backup to another disk"), 'lab backup loc set --loc "/Volumes/<disk>"')
    add("backup_secrets", "todo", dest["AGE_RECIPIENT"], t("rahasia ikut backup, terenkripsi", "secrets are in the backup, encrypted"), "lab backup dest set --age-recipient age1...")
    state = dnscheck.tailscale(zone)[0]
    add("tailscale", "todo", state == "running", t("Tailscale (akses dari perangkat lain)", "Tailscale (access from other devices)"), "tailscale up" if state == "stopped" else "lab tailscale install")
    return out


def dns_command(zone):
    from labcli.domain import RESOLVER_DIR

    if (RESOLVER_DIR / zone).exists():
        return "lab sys dns"  # resolver sudah ada tetapi tidak menjawab: diagnosisnya di sana
    return f"sudo brew services start dnsmasq; sudo mkdir -p /etc/resolver; echo 'nameserver 127.0.0.1' | sudo tee /etc/resolver/{zone}"


def check(a):
    rows = checks(a.wait)
    broken = [r for r in rows if r[1] == "must" and not r[2]]
    if a.json:
        print(json.dumps(dict(ok=not broken, checks=[dict(id=i, level=lv, ok=ok, what=w, next=fix) for i, lv, ok, w, fix in rows])))
        return 1 if broken else 0
    for _, level, ok, what, fix in rows:
        mark = "OK" if ok else t("GAGAL", "FAIL") if level == "must" else t("ANDA", "TODO")
        print(f"  {mark:6}{what}" + (f"\n        -> {fix}" if fix else ""))
    if broken:
        print("\n" + t("Panel BELUM bisa dipakai: ", "The panel is NOT usable yet: ") + ", ".join(r[3] for r in broken))
        return 1
    print("\n" + t("Panel berjalan.", "The panel is running.") + (t(" Baris ANDA perlu Anda kerjakan sendiri.", " TODO lines are for you to do.") if any(not r[2] for r in rows) else ""))
    return 0


def setup_cmd(a):
    global LANG
    LANG = a.lang
    try:
        if a.act == "check":
            return check(a)
        if a.act == "stack":
            return stack(a)
        if a.act == "db":
            with pkglock.hold(f"setup db {a.engine}"):  # memasang formula: satu kunci dengan `lab update` dan pembaruan otomatis
                return setup_db(a.engine)
        {"agents": agents, "certs": certs, "workers": workers, "upgrade": upgrade}[a.act]()
    except (SetupError, sw.SwitchError, OSError) as e:
        import sys

        print("lab:", reason(e), file=sys.stderr)
        return 1
    return 0
