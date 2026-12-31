"""macpanel setup: complete an installation from scratch. Called by install.sh and safe to repeat.

  macpanel setup check            check every part that the panel needs; exits 1 when the panel cannot be used
  macpanel setup agents           backup and log rotation schedules (an old install.sh never installed them)
  macpanel setup upgrade          release changes outside the panel binary: nginx timeout of the panel site, schedules through the panel, missed backup catch-up,
                                  the menu bar app where it is installed
  macpanel setup certs            recreate site certificates whose files are missing (e.g. sites from a backup)
  macpanel setup workers          put back the workers and cron that `macpanel uninstall --level 2` saved
  macpanel setup old-name         name the workers and cron that still call `lab`, which ended in 1.13.0; read-only
  macpanel setup plan PART        before installing one part: download size, disk space, port, and what is in the way; read-only
  macpanel setup db ENGINE        install one database, create its root password, run it on loopback
  macpanel setup redis            install Redis and run it on loopback
  macpanel setup mise             install mise, the version manager for Node, Go, Python and pnpm
  macpanel setup stack            PHP, database, Redis, Composer, Node/Python/Go; without --yes only a plan

Existing data is never overwritten. Does not use sudo; the steps that need sudo are only printed.
MACPANEL_BREW_PREFIX is only for tests: it replaces /opt/homebrew and puts the fake commands in <prefix>/bin first.
"""

import contextlib
import json
import os
import plistlib
import re
import secrets
import shlex
import shutil
import socket
import subprocess
import sys
import time
from collections import deque
from pathlib import Path

from labcli import backup, backupcatch, dbver, isolaterec, launchd, menubar, oldname, phpdefault, pkglock, preflight, previewrec, public, undo, waf, worker
from labcli import dbswitch as sw
from labcli.core import BREW, ENV, HOME, LABBIN, OPS, PHP_BASE, PROG, PROTECTED, ROOT, SITES, UID, link_command, phps, sh, stream, tld
from labcli.core import formula as php_formula
from labcli.dbcore import CRED, write_env_file
from labcli.preflight import port_open
from labcli.redis import PORT as REDIS_PORT

FAKE = os.environ.get("MACPANEL_BREW_PREFIX")
PREFIX = Path(FAKE or "/opt/homebrew")
LAUNCH = HOME / "Library/LaunchAgents"
LOGS = HOME / "Library/Logs"
SAVED = OPS / "saved-agents"  # written by `macpanel uninstall --level 2`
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


NO_NET = re.compile(r"Could not resolve host|curl: \((?:5|6|7|28|35|52|56)\)|Network is (?:down|unreachable)")
BREW_WORDS = re.compile(r"\. (?:Pesan brew|Message from brew): .*", re.S)


def reason(e):
    """The reason for an error in the output language. The shared modules (dbswitch, dbcore, domain) write it in Indonesian."""
    text = str(e)
    if LANG == "en":
        from labcli.shared_en import translate

        text = translate(text) or text
    if NO_NET.search(text):  # raw curl output does not say what to do about it; it stays in the log above
        text = (
            BREW_WORDS.sub("", text).rstrip(". \n")
            + ". "
            + t("Server unduhan Homebrew tidak terjangkau: periksa koneksi internet Mac ini", "The Homebrew download server cannot be reached: check this Mac's internet connection")
        )
    return text


def tool(name, default):
    """A system command with a fixed path; in tests, the fake in <prefix>/bin goes first so that the real system is not touched."""
    p = PREFIX / "bin" / name
    return str(p) if FAKE and p.exists() else default


def lc(*a):
    return sh([tool("launchctl", "/bin/launchctl"), *a])


# ---------------------------------------------------------------- LaunchAgent


def agent_env():
    e = {"HOME": str(HOME), "PATH": "/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"}
    if ROOT != HOME / "MacPanel":
        e["MACPANEL_HOME"] = str(ROOT)  # launchd does not read the shell profile: a root folder other than the default must be named in the plist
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
    """True when the plist cannot be read or the script it points to no longer exists."""
    args = launchd.read_plist(path).get("ProgramArguments")
    return not args or not Path(args[-1] if args[0] == "/bin/bash" else args[0]).exists()


def ensure_agent(label, data):
    """Install and load a LaunchAgent. A plist that is still valid (your schedule) is left alone; a label that you turned off stays off."""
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
    """`nginx -t`, then a reload. Refused: undo() is called, then SetupError. An nginx that is down reads the new configuration when it comes up."""
    ng = str(PREFIX / "bin/nginx")
    r = sh([ng, "-t"])
    if r.returncode:
        undo()
        raise SetupError(t("nginx menolak perubahan, berkas lama dipulihkan: ", "nginx rejected the change, the old file was restored: ") + (r.stderr or r.stdout).strip()[-200:])
    sh([ng, "-s", "reload"])


def panel_snippet():
    """The installed panel_proxy.conf follows this release. The rule is the same as `place` in install.sh: only an exact copy from an old release is replaced,
    so one that you changed yourself is not touched."""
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
    """The panel site uses panel_proxy.conf (a timeout of 1 hour) instead of proxy.conf (300 seconds, unchanged for the other sites)."""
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
    shutil.copy2(conf, OPS / f"nginx/panel.conf.bak-{time.strftime('%Y%m%d-%H%M%S')}")  # outside sites/: nginx does not load it

    def put(body):
        tmp = conf.with_name(".panel.conf.tmp")
        tmp.write_text(body)
        os.replace(tmp, conf)

    put(text.replace(old, new))
    nginx_reload_or_undo(lambda: put(text))
    print("  " + t("situs panel: batas tunggu nginx menjadi 1 jam", "panel site: nginx now waits up to 1 hour"))


def jobs_via_panel():
    """Schedules installed by an old version run bash or python directly, which macOS refuses on an external disk. The time and the off state are kept."""
    from labcli import autoupdate, backuploc

    for job, path in (("backup", backup.BK_PLIST), ("backup-mount", backuploc.MOUNT_PLIST), ("backup-catchup", backupcatch.PLIST), ("auto-update", autoupdate.AGENTS / f"{autoupdate.LABEL}.plist")):
        pl = launchd.read_plist(path)
        old = pl.get("ProgramArguments") or []
        new = launchd.via_panel(job, old)
        if new == old or not any(str(x).endswith(("/backup.sh", "/lab", "/macpanel")) for x in old):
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


PANEL_JOB_WAIT = 60  # times 2 seconds


def refresh_panel_jobs():
    """Reload the schedules that the panel binary runs. macOS ties a LaunchAgent to the signature of the binary at load time: after the binary is replaced, the
    next run is killed once ("Launch Constraint Violation"), so the nightly backup after a release was missed without notice. A run in progress is waited
    for, not cut off."""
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
        if running is None:  # turned off on purpose
            continue
        if running:
            print(
                "  "
                + t(
                    f"{label}: sedang berjalan, jadi tidak dimuat ulang. Sesudah selesai: macpanel setup upgrade",
                    f"{label}: still running, so it was not reloaded. Once it finishes: macpanel setup upgrade",
                )
            )
            continue
        r = launchd.reload_job(lc, f"gui/{UID}", label, path)
        if r.returncode:
            failed.append(f"{label}: " + (r.stderr or r.stdout).strip()[-200:])
    if failed:
        raise SetupError("launchctl " + "; ".join(failed))


def shell_link():
    """`macpanel` next to our own `lab`, for who updates with `make deploy`; install.sh makes both. A command of somebody else by that name is not hidden."""
    old, new = PREFIX / "bin/lab", PREFIX / "bin/macpanel"
    if oldname.is_ours(old) and os.path.exists(LABBIN) and os.path.samefile(LABBIN, old) and not os.path.lexists(new) and not shutil.which("macpanel"):
        new.symlink_to(LABBIN)
        print(f"  {new} -> {LABBIN}")


def old_name():
    """One sentence for each task of the user that still calls `lab`. Those fail since 1.13.0, and only their owner knows what the rest of them does."""
    for kind in ("worker", "job"):
        for name, at in worker.old_name(kind).items():
            if at == [0]:
                where, how = t("perintahnya", "its command"), f'macpanel {kind} edit {name} --cmd "..."'
            else:
                where = t("baris ", "line ") + ", ".join(map(str, at))
                how = t("halaman Worker dan cron di panel, tombol Ubah", "the page Workers and cron of the panel, button Edit")
            yield t(
                f"{kind} '{name}' gagal: masih memanggil lab ({where}), nama yang berhenti di 1.13.0. Ganti lab dengan macpanel: {how}",
                f"{kind} '{name}' fails: it still calls lab ({where}), a name that ended in 1.13.0. Change lab to macpanel: {how}",
            )


def new_name():
    """`lab` became `macpanel` in 1.10.0. An agent of ours that still starts under the old name keeps working, so nothing here stops the upgrade."""
    with contextlib.suppress(OSError):  # the panel and the schedules use their own path
        shell_link()
    with contextlib.suppress(OSError):  # the old ones work the same
        phpdefault.refresh_shims()
    done, failed = oldname.Agents(lc, disabled, t).all(LAUNCH)
    if done:
        print("  " + t(f"kini dijalankan dengan nama macpanel: {', '.join(done)}", f"now started as macpanel: {', '.join(done)}"))
    for label, why in failed:
        print(
            "PERINGATAN: "
            + t(
                f"{label} masih memakai nama lama dan tetap berjalan seperti sebelumnya (ulangi: macpanel setup upgrade): {reason(why)}",
                f"{label} still uses the old name and keeps running as before (try again: macpanel setup upgrade): {reason(why)}",
            )
        )
    for line in old_name():
        print("PERINGATAN: " + line)


def upgrade():
    """Release changes that do not come with `go build`. Called by scripts/deploy.sh and install.sh; running it again changes nothing."""
    link_command()
    panel_site()
    jobs_via_panel()
    if backup.BK_PLIST.exists():  # without a backup schedule there is nothing to catch up on
        ensure_agent(backupcatch.LABEL, backupcatch.agent_plist())
    refresh_panel_jobs()
    new_name()
    why = menubar.refresh()
    if why:
        print(
            "PERINGATAN: "
            + t(f"aplikasi menu bar tetap versi lama (ulangi: macpanel app install menubar): {why}", f"the menu bar app stays at its old version (try again: macpanel app install menubar): {why}")
        )
    why = waf.install()
    if why:
        print("PERINGATAN: " + t(f"statistik dan WAF situs belum bisa dipasang: {why}", f"site statistics and WAF could not be set up: {why}"))
    why = public.renew()
    if why:
        print(
            "PERINGATAN: "
            + t(f"alamat publik yang terbuka belum diperbarui (ulangi: macpanel nginx reload): {why}", f"the open public addresses were not updated (try again: macpanel nginx reload): {why}")
        )
    if previewrec.file().exists():
        stream([LABBIN, "preview", "_renew"])  # a command of its own: preview.py needs this module
    if isolaterec.file().exists():
        stream([LABBIN, "isolate", "_renew"])
    if previewrec.file().exists() or isolaterec.file().exists():
        stream([LABBIN, "nginx", "reload"])  # nginxlinks.py: also for copies that an older version made
    done = worker.record_all()
    if done:
        print("  " + t(f"riwayat dicatat untuk cron: {', '.join(done)}", f"history is now kept for cron jobs: {', '.join(done)}"))


def workers():
    """Put back the workers/cron whose definitions a level 2 uninstall saved. Those already in LaunchAgents are not overwritten."""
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


# ---------------------------------------------------------------- site certificates


def certs():
    """Create mkcert certificates for site configs that point to a .pem file that does not exist. Without this nginx refuses ALL sites."""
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

MARIADB_CNF = """# MariaDB (managed by MacPanel). Read through --defaults-file; does NOT use etc/my.cnf.d (that belongs to MySQL).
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
MYSQL_CNF = """# Managed by MacPanel: MySQL on port 3307 (3306 belongs to MariaDB), loopback only.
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
    """The data folder that this version uses. After `macpanel db switch`, MySQL and MariaDB use a folder with a version suffix."""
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
        if inc not in text:  # without this line MySQL comes up on 3306 and clashes with MariaDB
            if text:
                shutil.copy2(cnf, f"{cnf}.bak-{time.strftime('%Y%m%d-%H%M%S')}")
            cnf.write_text(text.rstrip("\n") + f"\n\n{inc}\n")


def init_data(eng, ver, data, pw):
    """Initialize in a temporary folder next to the destination, then rename: a failure leaves no half-finished data folder behind."""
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
            data.rmdir()  # only succeeds when it is empty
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
        lc("enable", f"gui/{UID}/{label}")  # this command starts the database; a Stop mark left behind would make ensure_agent keep it off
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
    r = sh([tool("brew", BREW), "services", "start", dbver.formula(eng, ver)])
    if r.returncode:
        raise SetupError((r.stderr or r.stdout).strip()[-300:])
    if eng == "pgsql":  # a stale postmaster.pid after a power cut makes PostgreSQL refuse to start
        d = script_agent(PG_GUARD_LABEL, "pg-stale-pid-guard.sh", "macminiops-pg-guard.log", RunAtLoad=True, StartInterval=60)
        d["EnvironmentVariables"].update(PGDATA=str(data), PG_LABEL=f"sh.brew.{dbver.formula(eng, ver)}")
        ensure_agent(PG_GUARD_LABEL, d)


def answers(eng):
    try:
        i = sw.live_inst(eng)
        return (sw.pg_cli(i, "SELECT 1", check=False) if eng == "pgsql" else sw.my_cli(i, "SELECT 1", check=False)).returncode == 0
    except (sw.SwitchError, OSError):
        return False


def used_data(eng):
    """(data folder, already in use, its root password). The empty PostgreSQL cluster that Homebrew creates does not count as in use."""
    from labcli.dbcutdrv import fresh_pg_cluster

    data, pw = data_dir(eng, dbver.active(eng)), root_keys().get(sw.ROOT_KEY[eng])
    fresh = eng == "pgsql" and not pw and fresh_pg_cluster(data)
    return data, data.is_dir() and any(data.iterdir()) and not fresh, pw


def sweep(eng, ver, data):
    """`<data>.setup-<time>` folders left by an attempt that was cut off (power loss, SIGKILL): stop its temporary server, then remove the folder."""
    for d in sorted(data.parent.glob(f"{data.name}.setup-*")) if data.parent.is_dir() else []:
        if re.fullmatch(r"\.setup-\d{8}-\d{6}", d.name.removeprefix(data.name)) and sw.stop_orphan(eng, ver, d):
            shutil.rmtree(d, ignore_errors=True)


def setup_db(eng, tries=60, sleep=time.sleep):
    from labcli.dbcutdrv import aside

    ver, name = dbver.active(eng), dbver.label(eng)
    if answers(eng):
        print(t(f"OK: {name} sudah berjalan", f"OK: {name} is already running"))
        return
    refuse(eng)
    step(1, 3, t(f"mengunduh dan memasang paket {dbver.formula(eng, ver)}", f"downloading and installing {dbver.formula(eng, ver)}"))
    sw.install_formula(eng, ver, log=lambda m: print("  " + reason(m), flush=True), runner=brew_live)
    refuse(eng)  # the download can be long: the port may be taken by now, and the new package may have brought its own data folder
    data, used, pw = used_data(eng)
    port = sw.LIVE_PORT[eng]
    if used:
        step(2, 3, t(f"memakai data yang sudah ada di {data}", f"using the existing data in {data}"))
        write_db_config(eng, data)
    else:
        step(2, 3, t(f"menyiapkan data baru dan kata sandi root di {data}", f"creating new data and a root password in {data}"))
        if data.is_dir() and any(data.iterdir()):
            aside(data, time.strftime("%Y%m%d-%H%M%S"), "fresh")  # the empty cluster from Homebrew has no password
        write_db_config(eng, data)
        sweep(eng, ver, data)
        init_data(eng, ver, data, pw or secrets.token_urlsafe(18))
    step(3, 3, t(f"menyalakan {name} dan menunggu jawabannya di port {port}", f"starting {name} and waiting for it to answer on port {port}"))
    start_db(eng, ver, data)
    for _ in range(tries):
        if answers(eng):
            print(t(f"OK: {name} berjalan di 127.0.0.1:{port}; kata sandi root ada di {CRED / 'db.env'}", f"OK: {name} is running on 127.0.0.1:{port}; its root password is in {CRED / 'db.env'}"))
            return
        sleep(1)
    raise SetupError(
        t(
            f"{name} tidak menjawab di port {port}; lihat lognya: macpanel service logs {'postgresql' if eng == 'pgsql' else eng}",
            f"{name} does not answer on port {port}; read its log: macpanel service logs {'postgresql' if eng == 'pgsql' else eng}",
        )
    )


# ---------------------------------------------------------------- one part: a database, Redis, or mise

AT = ""  # the step now running, named in its error: the same command continues from there


def step(i, n, what):
    global AT
    AT = t(f"langkah {i} dari {n} ({what})", f"step {i} of {n} ({what})")
    print(f"[{i}/{n}] {what}", flush=True)


def halted(why):
    if not AT:
        return why
    why = why.rstrip(". \n")
    return t(f"berhenti di {AT}: {why}. Jalankan lagi untuk melanjutkan; yang sudah selesai dilewati", f"stopped at {AT}: {why}. Run it again to continue; finished steps are skipped")


def part(name):
    """(label, Homebrew formula, port) of one part that can be installed on its own."""
    if name in sw.LIVE_PORT:
        return dbver.label(name), dbver.formula(name), sw.LIVE_PORT[name]
    return ("Redis", "redis", REDIS_PORT) if name == "redis" else ("mise", "mise", None)


def have(formula):
    return (PREFIX / "opt" / formula).exists()


def redis_answers(port=REDIS_PORT):
    """What listens on that port really is Redis: it answers PING, asks for a password, or is still loading its data."""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1) as s:
            s.sendall(b"PING\r\n")
            return s.recv(64).startswith((b"+PONG", b"-NOAUTH", b"-LOADING"))
    except OSError:
        return False


def ready(name):
    if name in sw.LIVE_PORT:
        return answers(name)
    return have("redis") and redis_answers() if name == "redis" else (PREFIX / "bin/mise").exists()


def port_text(port, who):
    if who["name"]:
        by = f"{who['name']} ({'' if who['name'].lower() == who['cmd'].lower() else who['cmd'] + ', '}PID {who['pid']})"
        return t(
            f"port {port} sedang dipakai {by}. Tutup program itu atau pindahkan ke port lain, lalu coba lagi",
            f"port {port} is in use by {by}. Quit that program or move it to another port, then try again",
        )
    return t(
        f"port {port} sedang dipakai program milik pengguna lain. Untuk melihat namanya: sudo lsof -nP -iTCP:{port} -sTCP:LISTEN",
        f"port {port} is in use by a program of another user. To see its name: sudo lsof -nP -iTCP:{port} -sTCP:LISTEN",
    )


def blocks(name):
    """[(code, reason)] that would certainly make this install fail. Checked BEFORE anything is downloaded."""
    label, formula, port = part(name)
    data, used, pw = used_data(name) if name in sw.LIVE_PORT else (None, False, None)
    out = []
    # Our own server that is still starting, or refuses the password in db.env, is not "another program": the start step waits for it and points to its log.
    if port and (who := preflight.port_user(port, run=sh, is_open=port_open)) and not (used and pw and f"/{formula}/" in who["path"]):
        out.append(("port", port_text(port, who)))
    if name in sw.LIVE_PORT:
        if used and not pw:
            why = t(
                f"data {label} sudah ada di {data}, tetapi kata sandi root-nya tidak ada di db.env. Data tidak disentuh. Pulihkan db.env dari backup, atau pindahkan folder itu bila memang tidak dipakai",
                f"{label} data already exists in {data} but its root password is not in db.env. The data was not touched. Restore db.env from a backup, or move that folder away if you do not need it",
            )
            out.append(("data", why))
    return out


def refuse(name):
    for _, why in blocks(name):
        raise SetupError(why)


def brew_why(lines):
    """The one line of brew output that says why it failed: no connection, else its last `Error:`, else its last line."""
    lines = [ln.strip() for ln in lines if ln.strip()]
    for found in ([ln for ln in lines if NO_NET.search(ln)], [ln for ln in lines if ln.startswith("Error:")], lines):
        if found:
            return found[-1][:300]
    return ""


def brew_live(cmd):
    """Stream brew output to the log, because a download can take minutes. The result carries only the line that explains a failure."""
    cmd = [tool("brew", cmd[0]), *cmd[1:]]
    tail = deque(maxlen=200)
    with subprocess.Popen(cmd, env=dict(ENV, HOMEBREW_NO_INSTALL_CLEANUP="1"), text=True, errors="replace", stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as p:
        try:
            for ln in p.stdout:
                print("  " + ln.rstrip(), flush=True)
                tail.append(ln)
        except BaseException:  # asked to stop: stop brew too; Homebrew resumes a partial download on the next attempt
            p.terminate()
            raise
    return subprocess.CompletedProcess(cmd, p.returncode, brew_why(tail), "")


def brew_install(formula, retries=3, sleep=time.sleep):
    if have(formula):
        print("  " + t(f"{formula} sudah terpasang", f"{formula} is already installed"))
        return
    for i in range(1, retries + 1):
        r = brew_live([BREW, "install", formula])
        if not r.returncode:
            return
        if i < retries:
            sleep(5)
    why = r.stdout
    text = t(f"brew install {formula} gagal; tidak ada yang diubah", f"brew install {formula} failed; nothing was changed")
    raise SetupError(text + (t(f". Pesan brew: {why}", f". Message from brew: {why}") if why else ""))


def setup_redis(tries=30, sleep=time.sleep):
    if ready("redis"):
        print(t("OK: Redis sudah berjalan", "OK: Redis is already running"))
        return
    refuse("redis")
    step(1, 2, t("mengunduh dan memasang paket redis", "downloading and installing redis"))
    brew_install("redis", sleep=sleep)
    step(2, 2, t(f"menyalakan Redis dan menunggu jawabannya di port {REDIS_PORT}", f"starting Redis and waiting for it to answer on port {REDIS_PORT}"))
    r = sh([tool("brew", BREW), "services", "start", "redis"])
    if r.returncode:
        raise SetupError((r.stderr or r.stdout).strip()[-300:])
    for _ in range(tries):
        if redis_answers():
            print(t(f"OK: Redis berjalan di 127.0.0.1:{REDIS_PORT}", f"OK: Redis is running on 127.0.0.1:{REDIS_PORT}"))
            return
        sleep(1)
    raise SetupError(
        t(f"Redis tidak menjawab di port {REDIS_PORT}; lihat lognya: macpanel service logs redis", f"Redis does not answer on port {REDIS_PORT}; read its log: macpanel service logs redis")
    )


def setup_mise(sleep=time.sleep):
    if ready("mise"):
        print(t("OK: mise sudah terpasang", "OK: mise is already installed"))
        return
    step(1, 1, t("mengunduh dan memasang paket mise", "downloading and installing mise"))
    brew_install("mise", sleep=sleep)
    if not ready("mise"):
        raise SetupError(t("paket mise terpasang tetapi perintahnya tidak tertaut; jalankan brew link mise", "mise is installed but its command is not linked; run brew link mise"))
    print(t("OK: mise terpasang. Versi Node, Go, Python, dan pnpm dipasang dari halaman Runtime.", "OK: mise is installed. Install Node, Go, Python and pnpm versions from the Runtimes page."))


def plan_of(name):
    """What to know before installing one part. A size that cannot be read is None; empty `blocks` means it can be installed."""
    label, formula, port = part(name)
    done, here = ready(name), have(formula)
    need = dict(download=0, packages=0, disk=0) if done or here else preflight.brew_need(formula, run=sh, brew=tool("brew", BREW))
    free = shutil.disk_usage(PREFIX if PREFIX.exists() else "/").free
    stop = [] if done else blocks(name)
    if need["disk"] and need["disk"] > free:
        want, left = f"{need['disk'] / 1e9:.1f} GB", f"{free / 1e9:.1f} GB"
        stop.append(("space", t(f"ruang disk tidak cukup: butuh sekitar {want}, sisa {left}", f"not enough disk space: about {want} is needed, {left} is free")))
    if not done and (what := pkglock.held()):
        stop.append(
            (
                "busy",
                t(f"pekerjaan paket lain sedang berjalan ({what}). Tunggu sampai selesai, lalu periksa lagi", f"another package job is running ({what}). Wait until it finishes, then check again"),
            )
        )
    data = ("kept" if used_data(name)[1] else "new") if name in sw.LIVE_PORT else None
    online = done or here or http_code("https://ghcr.io/v2/") not in ("", "000")  # the Homebrew download server; sizes can come from its cache even without internet
    return dict(target=name, label=label, formula=formula, ready=done, installed=here, **need, free=free, port=port, data=data, online=online, blocks=[dict(code=c, text=x) for c, x in stop])


def size_text(n):
    return t("tidak terbaca", "unknown") if n is None else f"{n / 1e6:.0f} MB"


def plan(a):
    d = plan_of(a.target)
    if a.json:
        print(json.dumps(d))
        return 0
    if d["ready"]:
        print(t(f"{d['label']} sudah terpasang.", f"{d['label']} is already installed."))
        return 0
    print(d["label"])
    print("  " + t(f"unduhan    : {size_text(d['download'])} ({d['packages']} paket)", f"download   : {size_text(d['download'])} ({d['packages']} packages)"))
    print("  " + t(f"ruang disk : {size_text(d['disk'])}, sisa {d['free'] / 1e9:.0f} GB", f"disk space : {size_text(d['disk'])}, {d['free'] / 1e9:.0f} GB free"))
    if d["port"]:
        print(f"  port       : 127.0.0.1:{d['port']}")
    if not d["online"]:
        print("  " + t("server unduhan Homebrew tidak menjawab: periksa koneksi internet Mac ini", "the Homebrew download server did not answer: check this Mac's internet connection"))
    for b in d["blocks"]:
        print("  " + t("BELUM BISA: ", "BLOCKED: ") + b["text"])
    return 1 if d["blocks"] else 0


# ---------------------------------------------------------------- the common stack


def stack_steps(php=("8.4", "8.5"), db="mariadb", redis=True, runtimes=True):
    """[(description, argv)]. Every step uses the same command as its button in the panel."""
    S = [(f"PHP {v}", [LABBIN, "php", "install", v]) for v in php]
    if php:
        S.append(("Composer", [LABBIN, "composer", "install"]))
    if db != "none":
        S.append((dbver.label(db), [LABBIN, "setup", "db", db, "--lang", LANG]))
    if redis:
        S.append(("Redis", [LABBIN, "setup", "redis", "--lang", LANG]))
    if runtimes:
        if not ready("mise"):
            S.append(("mise", [LABBIN, "setup", "mise", "--lang", LANG]))
        S += [(f"{n} ({v})", [LABBIN, "runtime", "use", n, v]) for n, v in (("node", "lts"), ("python", "3.13"), ("go", "latest"), ("pnpm", "latest"))]
    return S


def run_steps(steps):
    """Run all of them; one failure does not stop the others. Returns the descriptions of the steps that failed."""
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


# ---------------------------------------------------------------- final checks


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


def set_up(eng):
    """Set up for the panel: the package is there and its root password is known. A database you installed with brew yourself does not count yet."""
    return have(dbver.formula(eng)) and bool(root_keys().get(sw.ROOT_KEY[eng]))


def engine_rows(add):
    """One engine is enough, so a missing one is only optional (`opt`). Installed but dead is for you to fix; one you stopped on purpose is fine."""
    from labcli import services

    names = [e for e in dbver.DEFAULTS if set_up(e)]
    absent = t("opsional: hanya bila aplikasi Anda memakainya", "optional: only if your apps use it")
    rested = t("terpasang, sedang dimatikan", "installed, turned off")
    add("database", "todo", names, t("mesin database", "a database engine"), f"macpanel setup db {next(iter(dbver.DEFAULTS))}")
    engines = [(e, dbver.label(e), dbver.SERVICE_ID[e], e in names, lambda e=e: answers(e), f"macpanel setup db {e}") for e in dbver.DEFAULTS]
    for id_, label, svc, here, up, setup_it in (*engines, ("redis", "Redis", "redis", have("redis"), redis_answers, "macpanel setup redis")):
        if not here:
            add(id_, "opt", False, label, setup_it, absent)
        elif up():
            add(id_, "todo", True, label)
        else:
            off = services.switched_off(services.BY_ID[svc])
            add(id_, "todo", off, label, f"macpanel service start {svc}", rested if off else "")


def own_sites():
    """Sites you made; the panel's own sites do not count."""
    return {f.name.split(".conf")[0] for f in SITES.glob("*.conf*") if f.name.endswith((".conf", ".conf.disabled"))} - PROTECTED if SITES.is_dir() else set()


def whys(zone):
    """Why each check matters, in one sentence. A check whose reason is only known while it runs (nginx) gives its own."""
    pairs = {
        "packages": ("web server, sertifikat, dan DNS panel memakai paket ini", "the panel's web server, certificates and DNS use these packages"),
        "binary": ("berkas programnya tidak ada atau tidak bisa dijalankan", "the program file is missing or cannot be run"),
        "ui": ("berkas tampilannya tidak ada, jadi halaman panel kosong", "the files of the interface are missing, so the panel page is empty"),
        "key": ("tanpa kunci ini kode 2FA tidak bisa diperiksa, jadi tidak ada yang bisa masuk", "without it 2FA codes cannot be checked, so nobody can sign in"),
        "agent": ("panel tidak dimuat di launchd, jadi tidak menyala sesudah Mac dimulai ulang", "launchd has not loaded the panel, so it does not start after the Mac restarts"),
        "answers": ("program panel tidak menjawab; sebabnya ada di lognya", "the panel program does not answer; its log has the reason"),
        "https": ("nginx mati, atau situs panel belum terpasang", "nginx is stopped, or the panel site is not installed"),
        "admin": ("belum ada akun, jadi belum ada yang bisa masuk", "there is no account yet, so nobody can sign in"),
        "php": ("dibutuhkan situs PHP, termasuk Laravel dan WordPress", "needed by PHP sites, including Laravel and WordPress"),
        "composer": ("dipakai untuk membuat proyek Laravel dan memasang pustaka PHP", "used to create Laravel projects and install PHP libraries"),
        "database": ("tempat Laravel, WordPress, dan kebanyakan aplikasi menyimpan data", "where Laravel, WordPress and most apps keep their data"),
        "mise": ("tanpa mise, panel tidak bisa memasang versi Node, Go, Python, atau pnpm", "without mise the panel cannot install Node, Go, Python or pnpm versions"),
        "site": ("belum ada situs buatan Anda di Mac ini", "there is no site of yours on this Mac yet"),
        "ca": (f"browser di Mac ini memberi peringatan sertifikat di setiap situs .{zone}", f"browsers on this Mac show a certificate warning on every .{zone} site"),
        "dns": (f"alamat yang berakhiran .{zone} belum bisa dibuka di Mac ini", f"addresses ending in .{zone} do not open on this Mac yet"),
        "backup": ("backup harian belum dijadwalkan", "the daily backup is not scheduled"),
        "logrotate": ("log tumbuh terus sampai memenuhi disk", "logs keep growing until the disk is full"),
        "backup_disk": ("backup masih di disk yang sama dengan datanya; bila disk itu rusak, keduanya hilang", "backups are on the same disk as the data; if that disk fails, both are gone"),
        "backup_secrets": ("berkas .env dan kata sandi database belum ikut di backup", "the .env files and database passwords are not in the backup yet"),
        "tailscale": ("panel dan situs hanya bisa dibuka dari Mac ini", "the panel and the sites open only on this Mac"),
    }
    off = ("terpasang, tetapi tidak menjawab", "installed, but not answering")
    return {k: t(*v) for k, v in pairs.items()} | {k: t(*off) for k in (*dbver.DEFAULTS, "redis")}


def checks(wait=0, sleep=time.sleep):
    """[(id, level, ok, what, next step, reason)], in the order that makes sense to do them. Level `must`: the panel cannot be opened without it. `todo`: yours
    to do, or something nearly everyone needs. `opt`: only if you use it. The next step is always a command."""
    from labcli import backupdest, dnscheck

    out = []
    zone, panel = tld(), OPS / "panel/panel"
    known = whys(zone)
    add = lambda id_, level, ok, what, fix="", why="": out.append((id_, level, bool(ok), what, "" if ok else fix, why or ("" if ok else known.get(id_, ""))))
    host = f"panel.{zone}"
    again = f"cd {shlex.quote(str(OPS / 'panel'))} && ./install.sh"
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
    add("answers", "must", code == "200", t("panel menjawab di 127.0.0.1:9100", "panel answers on 127.0.0.1:9100"), f"tail -n 40 {LOGS / 'panel.log'}")
    try:
        r = sh([str(PREFIX / "bin/nginx"), "-t"])
        good, why = r.returncode == 0, next((ln for ln in r.stderr.splitlines() if "[emerg]" in ln), "")[-200:]
    except OSError:
        good, why = False, t("nginx tidak ada di Homebrew", "nginx is missing from Homebrew")
    add("nginx_conf", "must", good, t("konfigurasi nginx", "nginx configuration"), "nginx -t", "" if good else why)
    ca = caroot()
    trust = ["--cacert", str(ca)] if ca and ca.exists() else []
    code = http_code("--noproxy", "*", *trust, "--resolve", f"{host}:443:127.0.0.1", f"https://{host}/healthz")
    add("https", "must", code == "200", f"https://{host} " + t("lewat nginx", "through nginx"), "brew services restart nginx; macpanel nginx test")
    add("admin", "todo", users(), t("akun admin", "admin account"), f"{panel} user add <{t('nama', 'name')}>{lang}")
    trusted = ca and ca.exists() and sh([tool("security", "/usr/bin/security"), "verify-cert", "-c", str(ca)]).returncode == 0
    add("php", "todo", any(have(php_formula(v, str(PREFIX / "opt"))) for v in phps(str(PREFIX / "opt"))), "PHP", f"macpanel php install {PHP_BASE[-1]}")
    add("composer", "todo", (PREFIX / "bin/composer").exists(), "Composer", "macpanel composer install")
    engine_rows(add)
    add("ca", "todo", trusted, t("sertifikat lokal di Mac ini", "local certificates on this Mac"), "mkcert -install")
    ip = dnscheck.system_lookup(host)
    add("dns", "todo", ip and (ip.startswith("127.") or ip in dnscheck.own_ips()), t(f"DNS untuk .{zone} di Mac ini", f"DNS for .{zone} on this Mac"), dns_command(zone))
    add("site", "todo", own_sites(), t("situs pertama", "your first site"), f"macpanel site add <{t('nama', 'name')}> <folder>")
    add("mise", "todo", (PREFIX / "bin/mise").exists(), t("mise (versi Node, Go, Python, pnpm)", "mise (Node, Go, Python, pnpm versions)"), "macpanel setup mise")
    for label, what in ((backup.BK_LABEL, t("jadwal backup", "backup schedule")), (LOGROTATE_LABEL, t("rotasi log", "log rotation"))):
        add(label.rsplit(".", 1)[1], "todo", (LAUNCH / f"{label}.plist").exists() and (disabled(label) or lc("print", f"gui/{UID}/{label}").returncode == 0), what, "macpanel setup agents")
    dest = backupdest.read_dest()
    add("backup_disk", "todo", dest["BACKUP_DIR"] or dest["OFFSITE_DIR"], t("backup ke disk lain", "backup to another disk"), 'macpanel backup loc set --loc "/Volumes/<disk>"')
    add("backup_secrets", "todo", dest["AGE_RECIPIENT"], t("rahasia di dalam backup, terenkripsi", "secrets in the backup, encrypted"), "macpanel backup dest set --age-recipient age1...")
    state = dnscheck.tailscale(zone)[0]
    add(
        "tailscale",
        "todo",
        state == "running",
        t("Tailscale (akses dari perangkat lain)", "Tailscale (access from other devices)"),
        "tailscale up" if state == "stopped" else "macpanel tailscale install",
    )
    return out


def dns_command(zone):
    from labcli.domain import RESOLVER_DIR

    if (RESOLVER_DIR / zone).exists():
        return "macpanel sys dns"  # the resolver exists but does not answer: that command gives the diagnosis
    return "macpanel dns lock"  # one password: the service on port 53 and /etc/resolver


def check(a):
    rows = checks(a.wait)
    broken = [r for r in rows if r[1] == "must" and not r[2]]
    if a.json:
        print(json.dumps(dict(ok=not broken, checks=[dict(id=i, level=lv, ok=ok, what=w, next=fix, why=why) for i, lv, ok, w, fix, why in rows])))
        return 1 if broken else 0
    marks = {"must": t("GAGAL", "FAIL"), "todo": t("ANDA", "TODO"), "opt": "-"}
    for _, level, ok, what, fix, why in rows:
        print(f"  {'OK' if ok else marks[level]:6}{what}" + (f" ({why})" if why else "") + (f"\n        -> {fix}" if fix else ""))
    if broken:
        print("\n" + t("Panel BELUM bisa dipakai: ", "The panel is NOT usable yet: ") + ", ".join(r[3] for r in broken))
        return 1
    left = any(not r[2] and r[1] != "opt" for r in rows)
    print("\n" + t("Panel berjalan.", "The panel is running.") + (t(" Baris ANDA perlu Anda kerjakan sendiri.", " TODO lines are for you to do.") if left else ""))
    return 0


def setup_cmd(a):
    global LANG, AT
    LANG, AT = a.lang, ""
    parts = {"db": lambda: setup_db(a.engine), "redis": setup_redis, "mise": setup_mise}
    try:
        if a.act in ("check", "stack", "plan"):
            return {"check": check, "stack": stack, "plan": plan}[a.act](a)
        if a.act not in parts:
            {"agents": agents, "certs": certs, "workers": workers, "upgrade": upgrade, "old-name": lambda: [print(x) for x in old_name()]}[a.act]()
            return 0
        # One lock with `macpanel update`, `macpanel pkg`, and automatic updates. Being asked to stop (the panel's time limit) raises SystemExit, so the temporary server
        # and folder are cleaned up before leaving.
        with pkglock.try_hold(f"setup {a.act} {getattr(a, 'engine', '')}".strip()) as got, undo.stoppable():
            if not got:
                who = pkglock.owner() or t("tidak diketahui", "unknown")
                raise SetupError(t(f"pekerjaan paket lain sedang berjalan ({who}); coba lagi setelah selesai", f"another package job is running ({who}); try again after it finishes"))
            parts[a.act]()
    except (SetupError, sw.SwitchError, OSError) as e:
        print(f"{PROG}:", " ".join(halted(reason(e)).split()), file=sys.stderr)  # one line, because the panel shows only the line that starts with "lab:"
        return 1
    except SystemExit:
        if AT:
            print(f"{PROG}:", halted(t("dihentikan sebelum selesai", "it was stopped before it finished")), file=sys.stderr)
        raise
    return 0
