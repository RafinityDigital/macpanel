"""macpanel service / app: launchd services, the catalog of optional apps, the installers for 9Router and Docker."""

import argparse
import json
import os
import re
import shutil
import socket
import subprocess
import time
from pathlib import Path

from labcli import dbver, dnslock, launchd, menubar, pkglock, preflight
from labcli.core import BREW, HOME, OPS, ROOT, UID, die, formula, phps, sh, stream, tail_file, tld
from labcli.site import SITES_DIR

LAUNCH = HOME / "Library/LaunchAgents"


NGINX_LOG_ROOT = Path("/opt/homebrew/var/log")


def S(id, label, group, kind, name, **kw):
    return dict(
        id=id,
        label=label,
        group=group,
        kind=kind,
        name=name,
        port=kw.get("port"),
        sock=kw.get("sock"),
        log=kw.get("log"),
        ctl=kw.get("ctl", True),
        optional=kw.get("optional", False),
        proc=kw.get("proc"),
        desc=kw.get("desc", ""),
    )


def php_entries():
    """One PHP-FPM row per installed or known series (core.phps). Its formula comes from core.formula, so 8.5 = php@8.5 and 8.6 = php."""
    return [
        S(
            f"php-{v}",
            f"PHP-FPM {v}",
            "PHP",
            "brew",
            formula(v),
            sock=f"/opt/homebrew/var/run/php-fpm-dev-{v}.sock",
            log=str(NGINX_LOG_ROOT / "php-fpm.log"),
            desc="Pool dev (unix socket); log master FPM dipakai bersama semua versi PHP",
        )
        for v in phps()
    ]


CATALOG = [
    S("nginx", "nginx", "Web server", "brew", "nginx", port=443, log=str(NGINX_LOG_ROOT / "nginx/error.log"), desc=f"Reverse proxy dan web server semua situs .{tld()}"),
    *php_entries(),
    S("postgresql", dbver.label("pgsql"), "Database", "brew", dbver.formula("pgsql"), port=5432, log=str(NGINX_LOG_ROOT / f"{dbver.formula('pgsql')}.log"), desc="127.0.0.1:5432"),
    S("mariadb", dbver.label("mariadb"), "Database", "launchd", "com.macminiops.mariadb", port=3306, log=str(HOME / "Library/Logs/mariadb.log"), desc="127.0.0.1:3306 (port bawaan MySQL/MariaDB)"),
    S(
        "mysql",
        dbver.label("mysql"),
        "Database",
        dbver.service_kind("mysql"),
        dbver.formula("mysql") if dbver.service_kind("mysql") == "brew" else dbver.LAUNCHD_LABEL["mysql"],
        port=3307,
        log="/opt/homebrew/var/mysql/*.err",
        desc="127.0.0.1:3307",
    ),
    S("redis", "Redis", "Cache dan antrean", "brew", "redis", port=6379, log=str(NGINX_LOG_ROOT / "redis.log"), desc="127.0.0.1:6379"),
    S("memcached", "Memcached", "Cache dan antrean", "brew", "memcached", port=11211, optional=True, desc="Cache memori, opsional (port 11211)"),
    S(
        "docker",
        "Docker (Colima)",
        "Alat pengembangan",
        "launchd",
        "com.macminiops.colima",
        sock=str(HOME / ".colima/default/docker.sock"),
        optional=True,
        log=str(HOME / "Library/Logs/colima.log"),
        desc="Runtime Docker tanpa GUI (VM 2 CPU / 4 GB, hanya wwwroot dibagikan). Dikelola di menu Docker",
    ),
    S(
        "9router",
        "9Router",
        "Alat pengembangan",
        "launchd",
        "com.macminiops.9router",
        port=20128,
        optional=True,
        log=str(HOME / "Library/Logs/9router.log"),
        desc=f"Router/proxy model AI lokal (127.0.0.1:20128, lewat 9router.{tld()} di Tailscale). Password bawaan hanya bisa diganti dari Mac ini sendiri di http://127.0.0.1:20128",
    ),
    S(
        "httpd",
        "Apache",
        "Web server",
        "brew",
        "httpd",
        port=8080,
        optional=True,
        log=str(NGINX_LOG_ROOT / "httpd/error.log"),
        desc="Web server untuk situs yang butuh .htaccess. Hanya 127.0.0.1:8080 di belakang nginx",
    ),
    S(
        "cloudflared",
        "Cloudflare Tunnel",
        "Jaringan",
        "brew",
        "cloudflared",
        proc="cloudflared",
        optional=True,
        desc="Membuka satu situs ke internet (tanpa akun/domain). Tidak punya proses sendiri: nyalakan per situs di tab Publik. Berhenti = semua tunnel dimatikan",
    ),
    S("mailpit", "Mailpit", "Alat pengembangan", "brew", "mailpit", port=8025, optional=True, desc="Penangkap email dev: SMTP 1025, UI 127.0.0.1:8025"),
    S(
        "netdata",
        "Netdata",
        "Monitoring",
        "brew",
        "netdata",
        port=19999,
        log=str(NGINX_LOG_ROOT / "netdata/daemon.log"),
        desc="Pengumpul metrik sistem; paket Homebrew tidak lagi menyertakan dashboard",
    ),
    S("uptime-kuma", "Uptime Kuma", "Monitoring", "launchd", "com.macminiops.uptime-kuma", port=3001, log=str(HOME / "Library/Logs/uptime-kuma.log"), desc=f"Pemantau uptime (kuma.{tld()})"),
    # port, not process name: the optional resolver on port 5354 (com.macminiops.dns-local) is called dnsmasq too
    S("dnsmasq", "dnsmasq", "Jaringan", "brew", "dnsmasq", port=53, ctl=False, desc=f"DNS *.{tld()}; dijalankan sebagai root, diatur di Sistem > DNS"),
    S("panel", "Panel", "Sistem", "launchd", "com.macminiops.panel", port=9100, ctl=False, log=str(HOME / "Library/Logs/panel.log"), desc="Panel ini; tidak bisa dihentikan dari dirinya sendiri"),
]


BY_ID = {c["id"]: c for c in CATALOG}


def tcp_ok(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.4):
            return True
    except OSError:
        return False


def unix_ok(path):
    try:
        c = socket.socket(socket.AF_UNIX)
        c.settimeout(0.4)
        c.connect(path)
        c.close()
        return True
    except OSError:
        return False


def brew_versions():
    r = sh([BREW, "list", "--versions"])
    out = {}
    for ln in r.stdout.splitlines():
        parts = ln.split()
        if not parts:
            continue
        # Several old kegs can pile up; the active one is the target of the symlink opt/<formula>.
        active = os.path.basename(os.path.realpath(f"/opt/homebrew/opt/{parts[0]}"))
        out[parts[0]] = active if active in parts[1:] else parts[-1]
    return out


def brew_status():
    """{} when brew gives no answer or cannot be started at all: then the state is unknown, and the caller goes on with the rest."""
    try:
        r = sh([BREW, "services", "list", "--json"])
        return {x["name"]: x.get("status") for x in json.loads(r.stdout or "[]")}
    except Exception:
        return {}


def probe(c):
    if c["port"]:
        return tcp_ok(c["port"])
    if c["sock"]:
        return unix_ok(c["sock"])
    if c["proc"]:
        return sh(["/usr/bin/pgrep", "-x", c["proc"]]).returncode == 0
    return False


def job_pids():
    """{label: PID} of the jobs of this account, 0 = loaded without a process. One call for all of them; {} when launchd does not answer."""
    out = sh(["/bin/launchctl", "print", f"gui/{UID}"]).stdout or ""
    return {m[2]: int(m[1]) for m in re.finditer(r"(?m)^\t\t\s*(\d+)\s+\S+\s+(\S+)$", out.partition("services = {")[2].partition("\n\t}")[0])}


def foreign(c, pids):
    """True when the own job of this service has no process, so whoever answers on its port is another program. Unknown (no `pids`) counts as its own."""
    labels = (c["name"], f"sh.brew.{c['name']}", f"homebrew.mxcl.{c['name']}")  # Homebrew has renamed its labels
    return bool(pids and c["port"] and c["ctl"]) and not any(pids.get(x) for x in labels)


def launchd_loaded(label):
    return sh(["/bin/launchctl", "print", f"gui/{UID}/{label}"]).returncode == 0


def wait_unloaded(label):
    """Wait until the job is really unloaded after bootout (at most 90 seconds). bootout finishes in the background: MariaDB closes its port first and then
    writes the rest of its data, and a start that comes while the job is still loaded would not send anything to launchd."""
    for _ in range(180):
        if not launchd_loaded(label):
            return
        time.sleep(0.5)


def launchd_disabled(label):
    """True when the job is marked disabled in launchd (this survives a reboot). Not in the list = enabled.
    macOS 13+ writes `=> disabled|enabled`, older versions `=> true|false` (true = disabled)."""
    r = sh(["/bin/launchctl", "print-disabled", f"gui/{UID}"])
    for ln in (r.stdout or "").splitlines():
        if f'"{label}"' in ln:
            return ln.split("=>")[-1].strip().rstrip(",") in ("disabled", "true")
    return False


def switched_off(c):
    """True when Stop turned the service off; it did not die (error, failed to load). Only Start turns it on again: restarts, settings, and updates do not."""
    if c["kind"] == "brew":
        return brew_status().get(c["name"]) == "none"
    if launchd_loaded(c["name"]):
        return False
    return c["id"] == "docker" or launchd_disabled(c["name"])  # Docker's disabled mark belongs to its autostart switch, so it does not prove a Stop


def autostart_on(c):
    """Does it start by itself at login/reboot? Only Docker (Colima) has this switch; for other services None."""
    return (not launchd_disabled(c["name"])) if c["id"] == "docker" else None


def snapshot():
    # One `brew list` call for everything; `brew services` (0.4 s) is only read when there is a brew service that does not respond.
    vers, rows, bst, pids = brew_versions(), [], None, job_pids()
    for c in CATALOG:
        if c["kind"] == "brew":
            installed, ver = c["name"] in vers, vers.get(c["name"], "")
            if c["id"] == "dnsmasq" and dnslock.locked():  # what runs is the copy in the root folder, not the Homebrew package
                installed, ver = True, dnslock.version()
        else:
            installed, ver = (LAUNCH / f"{c['name']}.plist").exists(), ""
            if installed and c["id"] in ("mariadb", "mysql"):
                ver = vers.get(dbver.formula(c["id"]), "")
            if installed and c["id"] == "docker":
                ver = vers.get("docker", "")
            if installed and c["id"] == "9router":
                try:
                    ver = json.loads((NR_DIR / "node_modules/9router/package.json").read_text()).get("version", "")
                except (OSError, ValueError):
                    pass
        if not installed:
            state = "not_installed"
        elif probe(c) and not foreign(c, pids):
            state = "running"
        elif c["kind"] == "brew" and (bst := bst if bst is not None else brew_status()).get(c["name"]) == "error":
            state = "error"
        else:
            state = "stopped"
        rows.append(
            dict(
                id=c["id"],
                label=c["label"],
                group=c["group"],
                kind=c["kind"],
                version=ver,
                state=state,
                port=c["port"],
                installed=installed,
                ctl=c["ctl"],
                optional=c["optional"],
                desc=c["desc"],
                has_log=bool(c["log"]),
                autostart=autostart_on(c) if installed else None,
                # off = Stop turned it off (or it was never started): not a problem. A service that died, or that Stop cannot touch, is not off.
                off=state == "stopped" and c["ctl"] and (bst.get(c["name"]) == "none" if c["kind"] == "brew" else switched_off(c)),
            )
        )
    return rows


def set_autostart(c, value):
    """macpanel service autostart docker on|off|status: only changes whether the VM comes up by itself at login; it does not start or stop the VM."""
    if c["id"] != "docker":
        die(f"autostart hanya tersedia untuk Docker (Colima), bukan '{c['id']}'")
    if not (LAUNCH / f"{c['name']}.plist").exists():
        die("Docker (Colima) belum terpasang")
    tgt = f"gui/{UID}/{c['name']}"
    if value in ("on", "off"):
        r = sh(["/bin/launchctl", "enable" if value == "on" else "disable", tgt])
        if r.returncode:
            die((r.stderr or r.stdout).strip()[-300:] or "gagal")
    now = autostart_on(c)
    if value in ("on", "off") and now != (value == "on"):
        die("status autostart tidak berubah; periksa launchctl print-disabled")
    print("on" if now else "off")


def service(a):
    if a.act == "list":
        rows = snapshot()
        if a.json:
            print(json.dumps(rows))
            return
        for r in rows:
            print(f"{r['id']:14}{r['state']:15}{r['version']:10}{r['label']}")
        return
    c = BY_ID.get(a.id)
    if not c:
        die(f"layanan '{a.id}' tidak dikenal")
    if a.act == "logs":
        if not c["log"]:
            die("layanan ini tidak punya log yang bisa ditampilkan")
        import glob

        fs = sorted(glob.glob(c["log"]), key=os.path.getmtime)
        if not fs:
            die("log belum ada")
        n = max(1, min(int(a.n), 500))
        print(f"== {fs[-1]}")
        print(tail_file(fs[-1], n))
        return
    if a.act == "autostart":
        return set_autostart(c, a.value)
    if not c["ctl"]:
        die(f"'{c['id']}' tidak bisa dikendalikan dari sini ({c['desc']})")
    if not snapshot_one(c)[0]:
        die(f"'{c['id']}' belum terpasang")
    if c["id"] == "cloudflared":
        from labcli import public

        if a.act == "start":
            print("OK: Cloudflare Tunnel siap. Tidak ada proses sendiri; nyalakan akses publik per situs (macpanel public on SITUS atau tab Publik).")
            return
        public.off(argparse.Namespace(all=True, name=None))
        return
    # Stop = stays off after a Mac restart, until Start. `brew services stop` already works that way (its plist is removed from login); launchd services are
    # marked `disable`, which survives a reboot, and start/restart runs `enable` on them first.
    # Docker (Colima) has its own autostart switch, so start and stop put that choice back: a VM with 4 GB of RAM does not come up silently.
    # Defined before the branches: brew services (MySQL, Redis, ...) also go through the checks below.
    manual = c["id"] == "docker"
    if manual and a.act in ("start", "restart"):
        from labcli import dockerloc

        # Incident on 2026-12-20: Colima was started while the data SSD was not mounted -> the VM came up without its data disk, the boot disk grew, and every
        # start after that failed. Refuse before anything is changed (a VM that is already running is left alone on restart).
        err = dockerloc.datadisk_problem()
        if err:
            die(err)
        dk_guard_plist()
    if a.act == "restart" and switched_off(c):  # e.g. an old tab that still shows the button
        die(f"{c['label']} sedang dimatikan, jadi tidak dimulai ulang. Nyalakan dengan Mulai, atau: macpanel service start {c['id']}")
    if a.act in ("start", "restart") and probe(c) and foreign(c, job_pids()):  # else the other program would pass for this service below
        who = preflight.port_user(c["port"]) or dict(name="", pid=None)
        if who["name"]:
            die(f"port {c['port']} sedang dipakai {who['name']} (PID {who['pid']}), jadi {c['label']} tidak dinyalakan. Tutup program itu dulu, lalu coba lagi")
        die(f"port {c['port']} sedang dipakai program milik pengguna lain, jadi {c['label']} tidak dinyalakan. Untuk melihat namanya: sudo lsof -nP -iTCP:{c['port']} -sTCP:LISTEN")
    was_auto = autostart_on(c) if manual else None
    tgt = f"gui/{UID}/{c['name']}"
    held = None  # the result of `launchctl disable` on stop
    if c["kind"] == "brew":
        r = sh(brew_service_argv(a.act, c["name"]))
    else:
        plist = str(LAUNCH / f"{c['name']}.plist")
        lc = lambda *args: sh(["/bin/launchctl", *args])  # noqa: E731
        if a.act in ("start", "restart"):
            sh(["/bin/launchctl", "enable", tgt])  # a label that is marked disabled refuses bootstrap
        if a.act == "restart":
            # bootout (SIGTERM, a clean shutdown) and then bootstrap; kickstart -k uses SIGKILL and puts a database at risk
            if launchd_loaded(c["name"]):
                sh(["/bin/launchctl", "bootout", tgt])
                wait_unloaded(c["name"])
            if manual:
                dk_reap_usernet()
            r = launchd.bootstrap(lc, f"gui/{UID}", plist)
        elif a.act == "stop":
            r = sh(["/bin/launchctl", "bootout", tgt])
            if manual:
                if not was_auto:
                    sh(["/bin/launchctl", "disable", tgt])
                # bootout only unloads the `colima start --foreground` job; the VM (limactl/Virtualization) can stay alive and use 4 GB
                try:
                    sh([str(DK_COLIMA), "stop"], timeout=150)
                except subprocess.TimeoutExpired:
                    die("VM Docker belum berhenti setelah 150 detik; coba lagi, atau matikan paksa di terminal: colima stop --force")
                dk_reap_usernet()
            elif not r.returncode or "No such process" in (r.stderr or ""):
                # before waiting: a power cut while MariaDB writes the rest of its data must not make it start again (RunAtLoad)
                held = sh(["/bin/launchctl", "disable", tgt])
            if not r.returncode:
                wait_unloaded(c["name"])
        elif not launchd_loaded(c["name"]):
            if manual:
                dk_reap_usernet()
            r = launchd.bootstrap(lc, f"gui/{UID}", plist)
        else:
            r = sh(["/usr/bin/true"])
    if manual and a.act in ("start", "restart") and not was_auto:
        # `enable` is only needed for bootstrap. Without this, a Colima that was started from the panel would still come up by itself after a reboot although
        # autostart is off. A job that is already running is not affected by disable.
        sh(["/bin/launchctl", "disable", tgt])
    if r.returncode and not (a.act == "stop" and "No such process" in (r.stderr or "")):  # stop on a service that is already off = already achieved
        die((r.stderr or r.stdout).strip()[-300:] or "gagal")
    want = a.act != "stop"
    for _ in range(600 if c["id"] == "docker" else 120 if c["id"] in ("9router", "mariadb") else 20):  # first 9router start sets up the SQLite runtime (±20 s)
        time.sleep(0.5)
        if probe(c) == want:
            break
    now = probe(c)
    if now != want:
        die(f"perintah {a.act} dikirim, tetapi {c['label']} {'belum berjalan' if want else 'masih berjalan'}")
    if held is not None and held.returncode:
        die(f"{c['label']} berhenti, tetapi akan menyala lagi setelah Mac dimulai ulang ({(held.stderr or held.stdout or '').strip()[-200:] or f'exit {held.returncode}'})")
    print(f"OK: {c['label']} {'berjalan' if now else 'berhenti'}")


# Brew services that use their own plist (loopback bind). `brew services start|restart <f>` WITHOUT --file rewrites ~/Library/LaunchAgents/sh.brew.<f>.plist
# from the stock formula (mailpit/httpd then listen on all interfaces). That is why every start/restart of a brew service from lab (including the update flow)
# MUST go through brew_service_argv/restart_brew.
CUSTOM_PLIST = {"mailpit": lambda: mailpit_plist(), "httpd": lambda: httpd_plist()}


def brew_service_argv(act, name):
    """argv of `brew services <act> <formula>` that respects lab's custom plist for start/restart."""
    extra = [f"--file={CUSTOM_PLIST[name]()}"] if act in ("start", "restart") and name in CUSTOM_PLIST else []
    return [BREW, "services", act, name, *extra]


def restart_brew(name):
    """Restart one brew service the lab way (its custom plist is kept). Returns a CompletedProcess."""
    return sh(brew_service_argv("restart", name))


def mailpit_plist():
    """The plist that Homebrew ships opens Mailpit on all interfaces (LAN, no login). Use a separate plist that is bound to loopback."""
    import plistlib

    f = HOME / ".config/macminiops/mailpit.plist"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(
        plistlib.dumps(
            {
                "Label": "sh.brew.mailpit",
                "KeepAlive": True,
                "RunAtLoad": True,
                "ProgramArguments": ["/opt/homebrew/opt/mailpit/bin/mailpit", "--listen", "127.0.0.1:8025", "--smtp", "127.0.0.1:1025"],
                "StandardOutPath": "/opt/homebrew/var/log/mailpit.log",
                "StandardErrorPath": "/opt/homebrew/var/log/mailpit.log",
            }
        )
    )
    os.chmod(f, 0o600)
    return str(f)


def httpd_plist():
    """The plist that Homebrew ships uses the default config (Listen 8080 on all interfaces). Use a separate config that is bound to loopback."""
    import plistlib

    from labcli import apache

    apache.write_conf()
    r = apache.check()
    if r.returncode:
        die("config Apache tidak valid: " + (r.stderr or r.stdout).strip()[-300:])
    f = HOME / ".config/macminiops/httpd.plist"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(
        plistlib.dumps(
            {
                "Label": "sh.brew.httpd",
                "KeepAlive": True,
                "RunAtLoad": True,
                "ProgramArguments": [apache.HTTPD, "-f", str(apache.CONF), "-D", "FOREGROUND"],
                "StandardOutPath": "/opt/homebrew/var/log/httpd/launchd.log",
                "StandardErrorPath": "/opt/homebrew/var/log/httpd/launchd.log",
            }
        )
    )
    os.chmod(f, 0o600)
    return str(f)


def snapshot_one(c):
    if c["kind"] == "brew":
        return (c["name"] in brew_versions(),)
    return ((LAUNCH / f"{c['name']}.plist").exists(),)


NR_LABEL, NR_PORT = "com.macminiops.9router", 20128


NR_DIR = ROOT / "server/apps/9router"


NR_NODE = HOME / ".local/share/mise/shims/node"


NR_NPM = HOME / ".local/share/mise/shims/npm"


def nr_plist():
    cli = NR_DIR / "node_modules/9router/cli.js"
    # --host 127.0.0.1 is REQUIRED: the default of 9router is 0.0.0.0 (open to every network). HOSTNAME is forced as well because the Next server reads it.
    return {
        "Label": NR_LABEL,
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 30,
        # No ProcessType=Background: macOS would run it on the efficiency cores with limited I/O (~3.5x slower).
        "Umask": 63,
        "ProgramArguments": [str(NR_NODE), str(cli), "--host", "127.0.0.1", "--port", str(NR_PORT), "--no-browser", "--skip-update", "--log"],
        "WorkingDirectory": str(NR_DIR),
        "EnvironmentVariables": {"HOME": str(HOME), "PATH": f"{HOME}/.local/share/mise/shims:/opt/homebrew/bin:/usr/bin:/bin", "HOSTNAME": "127.0.0.1", "PORT": str(NR_PORT), "NODE_ENV": "production"},
        "StandardOutPath": str(HOME / "Library/Logs/9router.log"),
        "StandardErrorPath": str(HOME / "Library/Logs/9router.log"),
    }


def nr_site():
    return any((SITES_DIR / f"9router.conf{x}").exists() for x in ("", ".disabled"))


def nr_install():
    """The plist is written LAST: its existence means "installed" in the panel, so a step that failed before it can be repeated."""
    import plistlib

    plist, cli = LAUNCH / f"{NR_LABEL}.plist", NR_DIR / "node_modules/9router/cli.js"
    if plist.exists() and cli.exists() and nr_site():
        print("sudah terpasang: 9Router")
        return
    if not NR_NODE.exists() or not NR_NPM.exists():
        die("node/npm (mise) tidak ditemukan; pasang Node lewat 'macpanel runtime' dulu")
    NR_DIR.mkdir(parents=True, exist_ok=True)
    print("[1/4] npm install 9router (tanpa skrip instalasi)" + (": sudah ada" if cli.exists() else ""))
    if not cli.exists() and stream([str(NR_NPM), "install", "--prefix", str(NR_DIR), "9router", "--ignore-scripts", "--no-audit", "--no-fund"]):
        die("npm install 9router gagal")
    if not cli.exists():
        die("paket 9router tidak lengkap setelah npm install")
    print("[2/4] folder data ~/.9router (izin 0700: berisi token akun AI)")
    d = HOME / ".9router"
    d.mkdir(exist_ok=True)
    d.chmod(0o700)
    print(f"[3/4] situs https://9router.{tld()} (khusus Tailscale)")
    if not nr_site() and stream([str(OPS / "scripts/addsite.sh"), "9router", str(NR_PORT)]):
        die(f"pembuatan situs 9router.{tld()} gagal")
    print("[4/4] LaunchAgent (bind 127.0.0.1:20128)")
    LAUNCH.mkdir(parents=True, exist_ok=True)
    plist.write_bytes(plistlib.dumps(nr_plist()))
    plist.chmod(0o644)
    print(
        f"OK: 9Router terpasang. Jalankan dari halaman Aplikasi. Login jarak jauh DITOLAK sampai password bawaan diganti: ganti dari Mac ini di http://127.0.0.1:20128 (dari laptop: ssh -L 20128:127.0.0.1:20128 <mac> lalu buka http://localhost:20128), baru pakai https://9router.{tld()}."
    )


def nr_remove():
    plist = LAUNCH / f"{NR_LABEL}.plist"
    sh(["/bin/launchctl", "bootout", f"gui/{UID}/{NR_LABEL}"])
    plist.unlink(missing_ok=True)
    bad = nr_site() and stream([str(OPS / "scripts/addsite.sh"), "--remove", "9router"])
    if NR_DIR.exists() and NR_DIR.resolve() == (ROOT / "server/apps/9router").resolve() and not NR_DIR.is_symlink():
        shutil.rmtree(NR_DIR)
    if bad:
        die(f"9Router dihapus, tetapi situs 9router.{tld()} gagal dihapus dari nginx (pesannya di atas); periksa: macpanel nginx test")
    print("OK: 9Router dihapus. Data akun di ~/.9router TIDAK dihapus (hapus sendiri bila tidak dipakai lagi).")


DK_LABEL = "com.macminiops.colima"


DK_SOCK = HOME / ".colima/default/docker.sock"


DK_BREW = ("colima", "docker", "docker-compose")


DK_NETS = HOME / ".colima/_lima/_networks"


DK_COLIMA = Path("/opt/homebrew/bin/colima")


DK_VM = HOME / ".colima/_lima/colima"  # the VM folder; gone after a successful `colima delete`


# LaunchAgent wrapper: an autostart at login (or KeepAlive) must not start Colima without its data disk.
# A data disk symlink whose target does not exist (the external disk is not mounted yet) -> exit without starting anything; launchd tries again every
# ThrottleInterval (30 s), so Docker comes up by itself once the disk is mounted.
# The script is fixed (no user input); the colima arguments are passed on as "$@", not inserted into the script.
DK_GUARD = (
    'l="$HOME/.colima/_lima/_disks/colima"; '
    'if [ -L "$l" ] && [ ! -d "$l/" ]; then '
    'echo "$(date \'+%F %T\') colima tidak dinyalakan: disk data Docker belum terpasang ($(readlink "$l")) | colima not started: Docker data disk is not mounted" >&2; exit 78; fi; '
    'exec "$@"'
)


def dk_guarded(argv):
    return ["/bin/sh", "-c", DK_GUARD, "colima-guard", *argv]


def dk_guard_plist():
    """An old Colima plist (installed before the wrapper existed) runs colima directly: wrap its arguments as they are."""
    import plistlib

    f = LAUNCH / f"{DK_LABEL}.plist"
    try:
        d = plistlib.loads(f.read_bytes())
    except Exception:  # plist missing or broken: leave it, launchctl will report it
        return
    args = d.get("ProgramArguments") if isinstance(d, dict) else None
    if not (isinstance(args, list) and args and str(args[0]).endswith("/colima")):
        return
    d["ProgramArguments"] = dk_guarded(args)
    f.write_bytes(plistlib.dumps(d))
    f.chmod(0o644)


def dk_reap_usernet(run=None, kill=None):
    """Stop orphaned `limactl usernet -p ~/.colima/_lima/_networks/...` processes of this user.

    Every `colima start` that fails leaves one usernet process behind (13 in 6 minutes while KeepAlive kept retrying). Only runs when no Colima/Lima is
    starting or running (`colima start`, `limactl start`, `limactl hostagent`), and only for processes of this UID whose pid file is directly under the
    Colima network folder. Returns the list of PIDs that were stopped."""
    import signal

    r = (run or sh)(["/bin/ps", "-ww", "-U", str(UID), "-o", "pid=,args="])
    if r.returncode:
        return []
    marker = f" -p {DK_NETS}/"
    victims = []
    for line in (r.stdout or "").splitlines():
        pid, _, cmd = line.strip().partition(" ")
        if not pid.isdigit():
            continue
        tok = cmd.split()
        prog = os.path.basename(tok[0]) if tok else ""
        sub = tok[1] if len(tok) > 1 else ""
        if (prog == "colima" and sub == "start") or (prog == "limactl" and sub in ("start", "hostagent")):
            return []  # Colima is starting/running: this usernet belongs to it
        if prog == "limactl" and sub == "usernet" and marker in cmd and int(pid) != os.getpid():
            victims.append(int(pid))
    done = []
    for pid in victims:
        try:
            (kill or os.kill)(pid, signal.SIGTERM)
            done.append(pid)
        except (ProcessLookupError, PermissionError):
            pass
    if done:
        print(f"PERINGATAN: membersihkan {len(done)} proses limactl usernet yatim dari start Colima yang gagal", flush=True)
    return done


def dk_plist():
    wwwroot = ROOT / "wwwroot"
    # The VM is limited to 2 CPU / 4 GB; only wwwroot is shared (not the whole home folder); docker runtime.
    return {
        "Label": DK_LABEL,
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 30,
        # No ProcessType=Background: with it, the VM and its containers would run at low priority too.
        "ProgramArguments": dk_guarded(
            [
                "/opt/homebrew/bin/colima",
                "start",
                "--foreground",
                "--runtime",
                "docker",
                "--vm-type",
                "vz",
                "--cpu",
                "2",
                "--memory",
                "4",
                "--disk",
                "40",
                "--mount-type",
                "virtiofs",
                "--mount",
                f"{wwwroot}:w",
            ]
        ),
        "EnvironmentVariables": {"HOME": str(HOME), "PATH": "/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"},
        "StandardOutPath": str(HOME / "Library/Logs/colima.log"),
        "StandardErrorPath": str(HOME / "Library/Logs/colima.log"),
    }


def dk_install():
    import plistlib

    plist = LAUNCH / f"{DK_LABEL}.plist"
    have = brew_versions()
    missing = [f for f in DK_BREW if f not in have]
    if not missing and plist.exists():
        print("sudah terpasang: Docker (Colima)")
        return
    print(f"[1/3] brew install {' '.join(missing) or '(sudah ada)'}")
    if missing and stream([BREW, "install", *missing]):
        die("brew install gagal")
    print("[2/3] plugin compose untuk docker CLI")
    cfg = HOME / ".docker/config.json"
    cfg.parent.mkdir(exist_ok=True)
    try:
        d = json.loads(cfg.read_text()) if cfg.exists() else {}
    except ValueError:
        d = {}
    dirs = d.setdefault("cliPluginsExtraDirs", [])
    if "/opt/homebrew/lib/docker/cli-plugins" not in dirs:
        if cfg.exists():
            shutil.copy2(cfg, f"{cfg}.bak.{time.strftime('%Y%m%d-%H%M%S')}")
        dirs.append("/opt/homebrew/lib/docker/cli-plugins")
        cfg.write_text(json.dumps(d, indent=2))
        cfg.chmod(0o600)
    print("[3/3] LaunchAgent colima (VM 2 CPU / 4 GB, hanya wwwroot dibagikan)")
    LAUNCH.mkdir(parents=True, exist_ok=True)
    plist.write_bytes(plistlib.dumps(dk_plist()))
    plist.chmod(0o644)
    print("OK: Docker terpasang. Jalankan dari halaman Aplikasi atau menu Docker; start pertama mengunduh image VM (beberapa menit).")


def dk_remove():
    from labcli import dockerloc

    plist = LAUNCH / f"{DK_LABEL}.plist"
    sh(["/bin/launchctl", "bootout", f"gui/{UID}/{DK_LABEL}"])
    if DK_COLIMA.exists():
        sh([str(DK_COLIMA), "stop"])
        r = sh([str(DK_COLIMA), "delete", "--force"])
        if DK_VM.exists():  # without the colima binary this VM can no longer be deleted, so do not remove the package yet
            die(f"VM Docker gagal dihapus, paketnya belum dicopot: {(r.stderr or r.stdout or '').strip()[-200:] or 'tanpa pesan'}. Coba lagi, atau: colima delete --force")
    plist.unlink(missing_ok=True)
    have = brew_versions()
    present = [f for f in DK_BREW if f in have]
    if present and stream([BREW, "uninstall", *present]):
        die("brew uninstall gagal")
    # colima 0.9+ does not delete its data disk without --data; a reinstall would use it again.
    data = dockerloc.LINK
    if data.is_symlink() or data.exists():
        where = os.path.realpath(data)
        print(
            f"OK: Docker (Colima) dihapus beserta VM-nya. Data container, image, dan volume TIDAK dihapus: {where} (dipakai lagi bila Docker dipasang ulang; hapus folder itu sendiri bila tidak perlu)."
        )
        return
    print("OK: Docker (Colima) dihapus, termasuk VM dan semua container/image di dalamnya.")


def app(a):
    opt = {c["id"]: c for c in CATALOG if c["optional"]}
    if a.act == "list":
        for r in snapshot():
            if r["optional"]:
                print(f"{r['id']:12}{'terpasang' if r['installed'] else 'belum':10}{r['version']}")
        here = menubar.owner(menubar.APP) == "ours"
        print(f"{'menubar':12}{'terpasang' if here else 'belum':10}{menubar.info(menubar.APP).get('MacPanelVersion', '') if here else ''}")
        return
    if a.id == "menubar":  # an app of this Mac, not a service: no state, port or log
        with pkglock.hold(f"app {a.act} menubar"):
            return menubar.app(a.act)
    c = opt.get(a.id)
    if not c:
        die(f"aplikasi '{a.id}' tidak ada di katalog (opsional: {', '.join([*opt, 'menubar'])})")
    if c["id"] == "9router":
        nr_install() if a.act == "install" else nr_remove()
        return
    with pkglock.hold(f"app {a.act} {c['id']}"):  # the same lock as automatic updates, `macpanel update apply`, and `macpanel pkg`
        if c["id"] == "docker":
            return dk_install() if a.act == "install" else dk_remove()
        return brew_app(a, c)


def brew_app(a, c):
    installed = c["name"] in brew_versions()
    if a.act == "install":
        if installed:
            print(f"sudah terpasang: {c['label']}")
            return
        if stream([BREW, "install", c["name"]]):
            die("brew install gagal")
        print(f"OK: {c['label']} terpasang. Jalankan dari halaman Aplikasi.")
    else:
        if not installed:
            print(f"belum terpasang: {c['label']}")
            return
        if c["id"] == "cloudflared":
            from labcli import public

            public.off(argparse.Namespace(all=True, name=None))
        else:
            sh([BREW, "services", "stop", c["name"]])
        if stream([BREW, "uninstall", c["name"]]):
            die("brew uninstall gagal")
        print(f"OK: {c['label']} dihapus")
