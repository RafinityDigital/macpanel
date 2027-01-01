"""macpanel uninstall: remove MacPanel and (if asked) all the apps bundled with it. Run by the USER in a terminal, not from the panel.

Levels 1 to 3 each include the previous one; level 4 stands alone:
  1  the panel and its integrations (LaunchAgents of the panel, proxy, encrypted DNS, backup; firewall root helper; Keychain key; the panel site in nginx).
       Other sites are STILL served, also after a restart of nginx or the Mac: the nginx.conf link, snippets, certificates, resolver, dnsmasq, PHP-FPM,
       workers, cron, and logrotate are not removed.
       The system proxy and DNS are put back FIRST. Blocked ports, including RustDesk, STAY blocked: the pf-block daemon and its files are not touched.
  2  + the bundled apps are stopped and removed from login (nginx, PHP-FPM, databases, Redis, Mailpit, Netdata, dnsmasq, Colima, 9router, Kuma), nginx.conf
       goes back to the Homebrew default, logrotate is removed, workers and cron are stopped with their definitions saved, and the port blocks are lifted.
       Packages and DATA stay.
  3  + a final backup outside ~/MacPanel that is VERIFIED (made while the databases are still running), then the bundled brew packages are removed, the data of
       the databases and sites is deleted, the mkcert CA is removed, and ~/MacPanel and ~/.config/macminiops are deleted.
  4  only Tailscale: the Homebrew package and its system service. Remote access is gone at once, so this is never part of another level.

Without --apply it only prints the plan (safe, changes nothing). Root steps use `sudo` per step (fixed arguments, absolute paths, no shell string); the
password is typed in this terminal.

The com.macminiops.* LaunchAgents are looked up on the machine, not in a fixed list: new components are removed too (those that are not known at level 2).

Never touched: Tailscale at levels 1 to 3 (including /etc/resolver/ts.net), the RustDesk app, Hermes (~/.hermes and the LaunchAgent hermes-dashboard), Homebrew itself, the
toolchain (mise, go, node, the mkcert binary, sqlite, composer), and personal data outside the lists below.
"""

import filecmp
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import time
from pathlib import Path
from typing import Any

from labcli.core import PROG

BREW = "/opt/homebrew"
PANEL_AGENTS = [
    "com.macminiops.panel",
    "com.macminiops.regproxy",
    "com.macminiops.backup",
    "com.macminiops.backup-mount",
    "com.macminiops.backup-catchup",
    "com.macminiops.auto-update",
    "com.macminiops.warp-guard",
    "com.macminiops.warp-full",
    "com.macminiops.doh-guard",
    "com.macminiops.doh",
    "com.macminiops.mihomo",
    "com.macminiops.public-domain",
    "com.macminiops.inspect",
    "com.macminiops.menubar",
]
PROXY_PREFIX = "com.macminiops.proxy."  # one agent per proxy connection (Tor, custom proxy, leftovers of an old version)
# Used by sites and databases that keep running at level 1: dns-local answers *.lab for this Mac; logrotate keeps the logs of nginx, PHP-FPM, databases, and
# workers from filling the disk (its script is in server/scripts and does not need the panel).
APP_AGENTS = [
    "com.macminiops.9router",
    "com.macminiops.uptime-kuma",
    "com.macminiops.pg-guard",
    "com.macminiops.mariadb",
    "com.macminiops.mysql",
    "com.macminiops.dns-local",
    "com.macminiops.colima",
    "com.macminiops.logrotate",
]
KEEP_AGENTS = ["com.macminiops.hermes-dashboard"]
MENUBAR_APP = "Applications/MacPanel.app"
MENUBAR_FILES = (".config/macminiops/menubar.json", ".config/macminiops/menubar-offered", "Library/Preferences/com.macminiops.menubar.plist")
# The agents that carry this Mac's internet while the proxy or encrypted DNS is on: they must not be removed before those settings are put back.
NET_AGENTS = {"com.macminiops.warp-guard", "com.macminiops.warp-full", "com.macminiops.doh-guard", "com.macminiops.doh", "com.macminiops.mihomo"}

DAEMONS = "/Library/LaunchDaemons"
FW_HELPER_FILES = [
    f"{DAEMONS}/com.macminiops.fw-helper.plist",
    "/usr/local/libexec/macminiops-fwhelper",
    "/etc/macminiops-fw.conf",
    "/var/run/macminiops-fw.sock",
    "/var/log/macminiops-fw-helper.log",
]
# All apps mode (TUN) has its own uninstaller. It is recognized by its folder alone, without importing its module. While it is there, the traffic of this Mac
# can depend on mihomo: removing mihomo first could cut off the internet, so the user runs this uninstaller before the other steps.
TUN_DIR = "/Library/MacPanelTun"
TUN_DAEMON = "com.macminiops.tun"
TUN_REMOVE = f"sudo /bin/bash {TUN_DIR}/remove.sh"
FW_PENDING = "/var/db/macminiops-fw.pending"  # exists = a firewall change is waiting for confirmation and the helper will undo it
PF_CONF = "/etc/pf.macminiops.conf"
PF_BLOCK_FILES = [
    f"{DAEMONS}/com.macminiops.pf-block.plist",
    "/usr/local/libexec/macminiops-pf-block",
    "/etc/macminiops-pf.ports",
    "/etc/pf.anchors/macminiops-block",
    PF_CONF,
    "/var/log/macminiops-pf-block.log",
    "/var/log/macminiops-pf-rustdesk.log",
]
KNOWN_DAEMONS = {"com.macminiops.fw-helper", "com.macminiops.pf-block", "com.macminiops.pf-rustdesk", "com.macminiops.dnsmasq"}


def _php_formulas(opt="/opt/homebrew/opt"):
    """Installed php@X.Y, read from Homebrew (this module imports no other labcli on purpose). New PHP series are covered without changing a list."""
    try:
        return sorted(n for n in os.listdir(opt) if n.startswith("php@"))
    except OSError:
        return []


USER_SERVICES = ["nginx", "httpd", "php", *_php_formulas(), "mysql@8.4", "mariadb@11.8", "postgresql@17", "redis", "mailpit", "netdata", "memcached"]
ROOT_SERVICES = ["dnsmasq"]
# Packages with a version in their name: `macpanel db switch` and new PHP series install names that are not in the fixed lists.
VERSIONED = re.compile(r"(php|mysql|mariadb|postgresql)(@[\d.]+)?")
# Database data folders in var/: the Homebrew defaults, the ones of `macpanel db switch` (mysql-9.4), and leftovers of an install or a version switch (.fresh-,
# .failed-, .setup-).
DB_DIR = re.compile(r"(mysql|mariadb|postgresql)(?:@\d+|-[\d.]+)?(?:\.(?:fresh|failed|setup)-\d{8}-\d{6})?")
# engine -> (key of the root password in db.env, dump file in the backup). Without that password cli/backup.sh skips the engine.
DB_DUMP = {"mysql": ("MYSQL_ROOT_PASSWORD", "mysql-all.sql.gz"), "mariadb": ("MARIADB_ROOT_PASSWORD", "mariadb-all.sql.gz"), "postgresql": ("POSTGRES_PASSWORD", "postgres-all.sql.gz")}
FORMULAS = [
    "nginx",
    "httpd",
    "php",
    "php@8.2",
    "php@8.3",
    "php@8.4",
    "php@8.5",
    "mysql@8.4",
    "mariadb@11.8",
    "postgresql@17",
    "redis",
    "mailpit",
    "netdata",
    "memcached",
    "dnsmasq",
    "cloudflared",
    "macmon",
    "smartmontools",
    "mihomo",
    "tor",
    "gost",
    "dnscrypt-proxy",
]
# The Docker tools may be in use outside the panel: only removed on request (--with-docker-tools, or when answered with yes during apply).
DOCKER_FORMULAS = ["colima", "docker", "docker-compose", "lima"]
DATA_DIRS = ["mysql", "mariadb", "postgresql@17", "db/redis", "netdata", "lib/netdata", "cache/netdata", "log/nginx", "run/nginx", "log/httpd", "run/httpd"]
COPY = "com.lab.preview."  # the LaunchAgent of a test copy (previewbox.py)
ISOLATED = "com.lab.isolate."  # that with the PHP of an isolated site (isolate.py)
MP_DIRS = ["wwwroot", "docs", "notes", "backup", "server"]  # made by the panel in ~/MacPanel, all in the final backup; server last: `lab` runs from there
LOG_FILES = {
    1: [
        "panel.log",
        "regproxy.log",
        "macminiops-backup.log",
        "macminiops-auto-update.log",
        "macminiops-self-update.log",
        "macminiops-doh.log",
        "macminiops-warp-guard.log",
        "macminiops-warp-full.log",
        "macminiops-inspect.log",
        "macminiops",
    ],
    2: ["9router.log", "colima.log", "mariadb.log", "mysql.log", "uptime-kuma.log", "macminiops-logrotate.log", "macminiops-pg-guard.log"],
    3: ["lab"],
}
RUSTDESK, HERMES = "aplikasi RustDesk", "Hermes: ~/.hermes dan LaunchAgent com.macminiops.hermes-dashboard"
RUSTDESK_APP = Path("/Applications/RustDesk.app")
UNTOUCHED = [
    "Tailscale dan /etc/resolver/ts.net",
    RUSTDESK,
    HERMES,
    "Homebrew, mise, go, node, pnpm, composer, mkcert (biner), sqlite",
    "file pribadi di luar daftar rencana",
]


class UninstallError(Exception):
    pass


LANG = "id"  # output language; uninstall_cmd sets it from --lang


def T(text):
    """Text for the screen. The plan and the errors are written in Indonesian; their translations are in uninstall_en.py."""
    if LANG != "en":
        return text
    from labcli.uninstall_en import translate

    return translate(text) or text


def hostname():
    return socket.gethostname().split(".")[0]


class Env:
    """The state of the machine that matters here. Made from a real machine (detect) or put together by a test."""

    def __init__(
        self,
        home,
        mp,
        uid,
        brew=BREW,
        agents=(),
        formulas=(),
        services=(),
        pf_block=False,
        pf_rustdesk=False,
        keychain=True,
        nginx_link=False,
        cli_links=(),
        mkcert_caroot=None,
        root_base="/",
        fw_helper=False,
        fw_ports=(),
        pf_backups=(),
        net=False,
        doh_snippet=False,
        webrtc=False,
        tunnels=(),
        workers=(),
        resolvers=(),
        daemons=(),
        leftovers=(),
        colima_data=False,
        tun=False,
        panel_site=False,
        db_dirs=(),
        undumped=(),
        strangers=(),
        own_tunnel=False,
        dns_lock=None,
        domain="",
        menubar=False,
        isolated=False,
        forms=(),
        lists=False,
    ):
        self.home, self.mp, self.uid, self.brew = Path(home), Path(mp), uid, Path(brew)
        self.agents, self.formulas, self.services = set(agents), set(formulas), set(services)
        self.pf_block, self.pf_rustdesk, self.keychain, self.nginx_link = pf_block, pf_rustdesk, keychain, nginx_link
        self.cli_links = list(cli_links)
        self.mkcert_caroot = Path(mkcert_caroot) if mkcert_caroot else None
        self.root_base = Path(root_base)
        self.fw_helper, self.fw_ports, self.pf_backups = fw_helper, list(fw_ports), list(pf_backups)
        self.tun = tun  # All apps mode is still installed
        self.panel_site = panel_site  # the site panel.<suffix> is in nginx
        self.net = net  # the system proxy or DNS may still be set by the panel
        self.doh_snippet, self.webrtc, self.colima_data = doh_snippet, webrtc, colima_data
        self.tunnels, self.workers, self.resolvers = list(tunnels), list(workers), list(resolvers)
        self.daemons, self.leftovers = list(daemons), list(leftovers)
        self.db_dirs, self.undumped = list(db_dirs), list(undumped)  # database data folders that exist; among them the ones that never go into a backup
        self.strangers = list(strangers)  # things in ~/MacPanel that the panel did not make
        self.domain = domain  # the domain of the fixed public addresses
        self.menubar = menubar  # ~/Applications/MacPanel.app is ours
        self.isolated = isolated  # sites ran in a box of their own
        self.forms = list(forms)  # what the program left that looks at the contents of forms (formbox.py)
        self.lists = lists  # nginx refuses known bad addresses (waflists.py)
        self.own_tunnel = own_tunnel  # cloudflared is also used by a tunnel that you made yourself
        self.dns_lock = dns_lock  # locked dnsmasq: {"dir": its folder, "plain": apply.sh arguments without encrypted DNS, empty when it is off}


def _json(path):
    try:
        d = json.loads(Path(path).read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def blocked_ports(path="/etc/macminiops-pf.ports"):
    """The ports that are listed as blocked (`port mode` per line); odd lines are skipped because this is only for display."""
    try:
        lines = Path(path).read_text().splitlines()
    except OSError:
        return []
    return sorted({int(ln.split()[0]) for ln in lines if re.fullmatch(r"\s*\d{1,5}\s+(tailnet|none)\s*", ln)})


def our_resolvers(tlds, folder="/etc/resolver"):
    """The resolver files of a local suffix that MacPanel made: marked `macminiops`, or exactly the one line that `macpanel domain` writes."""
    out = []
    for z in tlds:
        try:
            text = (Path(folder) / z).read_text()
        except OSError:
            continue
        if "# macminiops" in text or text.strip() == "nameserver 127.0.0.1":
            out.append(z)
    return out


def untouched(env):
    """What is never touched. The two programs that MacPanel does not install are only mentioned when they really are on this Mac."""
    absent = {RUSTDESK: not RUSTDESK_APP.exists(), HERMES: env is not None and not (env.home / ".hermes").exists()}
    return [u for u in UNTOUCHED if not absent.get(u)]


def strangers(mp):
    """Things in ~/MacPanel that the panel did not make. They do not go into the final backup, so they are not deleted."""
    return sorted(p.name for p in mp.iterdir() if p.name not in (*MP_DIRS, ".DS_Store")) if mp.is_dir() else []


def engine_of(folder):
    """The engine that owns a data folder in var/ ("" when it is not a database data folder)."""
    m = DB_DIR.fullmatch(folder)
    return m[1] if m else ""


def undumped_dirs(var, folders, db_env, pg):
    """Folders with data that never goes into `macpanel backup`: those of an engine without its root password in db.env, and other PostgreSQL clusters.
    Homebrew gives every PostgreSQL version its own folder: a postgresql@14 next to the version that the panel manages (`pg`) is yours, and the dump
    `postgres-all.sql.gz` does not contain it."""
    try:
        known = {k.strip() for k, _, v in (ln.partition("=") for ln in Path(db_env).read_text().splitlines()) if v.strip().strip("'\"")}
    except OSError:
        known = set()
    other = lambda d: re.fullmatch(r"postgresql(@\d+)?", d) and d not in (*DATA_DIRS, f"postgresql@{pg}")
    return [d for d in folders if (DB_DUMP[engine_of(d)][0] not in known or other(d)) and any((var / d).iterdir())]


def own_tunnel(home, daemons):
    """Cloudflare tunnels that you made yourself (e.g. for SSH from elsewhere). `macpanel public` never writes to these places."""
    la, cf = home / "Library/LaunchAgents", home / ".cloudflared"
    jobs = [daemons / "com.cloudflare.cloudflared.plist", la / "com.cloudflare.cloudflared.plist", la / "sh.brew.cloudflared.plist", daemons / "sh.brew.cloudflared.plist"]
    return any(p.exists() for p in jobs) or any(next(cf.glob(x), None) for x in ("*.json", "*.yml", "*.yaml", "cert.pem"))


def panel_conf(mp):
    return Path(mp) / "server/nginx/sites/panel.conf"


def detect_extra(home, mp, brew, agents, etc=Path("/etc"), daemons=Path(DAEMONS), libexec=Path("/usr/local/libexec"), tun=TUN_DIR):
    """Components outside the package lists: firewall helper, pf blocks, internet path, tunnels, workers, resolvers. Read-only."""
    from labcli import dbver, dnslock, menubar
    from labcli.core import active_tlds

    la, cfg = home / "Library/LaunchAgents", home / ".config/macminiops"
    sysproxy, doh = _json(cfg / "warp-sysproxy.json"), _json(cfg / "doh/state.json")
    pub, var = cfg / "public", brew / "var"
    db_dirs = sorted(p.name for p in var.iterdir() if p.is_dir() and engine_of(p.name)) if var.is_dir() else []
    return {
        "strangers": strangers(mp),
        "own_tunnel": own_tunnel(home, daemons),
        "db_dirs": db_dirs,
        "undumped": undumped_dirs(var, db_dirs, cfg / "db.env", dbver.load(cfg / "db-versions.json")["pgsql"]),
        "fw_helper": (daemons / "com.macminiops.fw-helper.plist").exists() or (libexec / "macminiops-fwhelper").exists(),
        "fw_ports": blocked_ports(etc / "macminiops-pf.ports"),
        "pf_backups": sorted(str(p) for p in etc.glob("pf.macminiops.conf.bak*")),
        "net": bool(sysproxy.get("services") or doh.get("services") or doh.get("enabled")) or any(a in NET_AGENTS or a.startswith(PROXY_PREFIX) for a in agents),
        "doh_snippet": (brew / "etc/dnsmasq.d/macminiops-doh.conf").exists(),
        "webrtc": (cfg / "webrtc.json").exists(),
        "tunnels": sorted({p.stem for p in [*pub.glob("*.json"), *pub.glob("*.plist")] if _json(p.with_suffix(".json")).get("kind") != "fixed"}),
        "domain": str(_json(pub / "domain/domain.json").get("domain") or "Cloudflare") if (pub / "domain").is_dir() else "",
        "workers": sorted(p.stem for p in la.glob("com.lab.*.plist")),
        "resolvers": our_resolvers(active_tlds(), etc / "resolver"),
        "daemons": sorted(p.stem for p in daemons.glob("com.macminiops.*.plist")),
        "leftovers": sorted(p.name for p in la.glob("com.macminiops.*") if p.suffix != ".plist"),
        "colima_data": (home / ".colima").exists(),
        "tun": os.path.lexists(tun),
        "dns_lock": dnslock.removal(doh.get("own", ())),
        "panel_site": panel_conf(mp).exists(),
        "isolated": (mp / "server/isolate").is_dir(),
        "forms": [str(p) for p in (mp / "server/inspect", brew / "var/run/macpanel-inspect", *sorted((var / "log/nginx").glob("macpanel-forms.log*"))) if p.exists()],
        "lists": (mp / "server/nginx/guard/lists/all.conf").exists(),
        "menubar": menubar.owner(home / MENUBAR_APP) == "ours",
    }


def detect(home=None, mp=None):
    home = Path(home or Path.home())
    mp = Path(mp or os.environ.get("MACPANEL_HOME") or home / "MacPanel")
    la = home / "Library/LaunchAgents"
    agents = {p.stem for p in la.glob("com.macminiops.*.plist")} if la.is_dir() else set()
    brew = Path(BREW)
    fm = set()
    cel = brew / "Cellar"
    if cel.is_dir():
        fm = {p.name for p in cel.iterdir()}
    services = set()
    for pl in la.glob("sh.brew.*.plist") if la.is_dir() else []:
        services.add(pl.stem[len("sh.brew.") :])
    if (Path("/Library/LaunchDaemons") / "sh.brew.dnsmasq.plist").exists():
        services.add("dnsmasq")
    ngx = brew / "etc/nginx/nginx.conf"
    nginx_link = ngx.is_symlink() and str(mp) in os.readlink(ngx)
    links = [p for p in (brew / "bin/lab", brew / "bin/macpanel", brew / "bin/panelctl") if p.is_symlink() and str(mp) in os.readlink(p)]
    caroot = None
    try:
        r = subprocess.run([str(brew / "bin/mkcert"), "-CAROOT"], capture_output=True, text=True, timeout=10)
        if r.returncode == 0 and r.stdout.strip():
            caroot = r.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    kc = subprocess.run(["/usr/bin/security", "find-generic-password", "-a", "panel", "-s", "panel-totp-key"], capture_output=True).returncode == 0
    pf_block = any(Path(p).exists() for p in PF_BLOCK_FILES[:4])
    pf_rustdesk = Path("/etc/pf.anchors/macminiops-rustdesk").exists()
    return Env(home, mp, os.getuid(), brew, agents, fm, services, pf_block, pf_rustdesk, kc, nginx_link, links, caroot, **detect_extra(home, mp, brew, agents))


# ---------------------------------------------------------------- plan


def step(level, phase, op, desc, **kw) -> dict[str, Any]:
    d: dict[str, Any] = {"level": level, "phase": phase, "op": op, "desc": desc, "tolerate": False}
    d.update(kw)
    return d


def allowed_roots(env):
    h = env.home
    return [
        env.mp,
        h / ".config/macminiops",
        h / ".cache/macpanel",
        h / "Library/LaunchAgents",
        h / "Library/Logs",
        h / "Library/Caches/macpanel-bait",
        h / MENUBAR_APP,
        *(h / f for f in MENUBAR_FILES),
        env.brew / "var",
        env.brew / "bin",
        env.brew / "etc/nginx/nginx.conf",
        env.brew / "etc/dnsmasq.d/macminiops-doh.conf",
        Path(env.mkcert_caroot) if env.mkcert_caroot else None,
    ]


def guard_path(env, path):
    """Only paths inside an allowed root (and not the root itself, except ~/MacPanel and the configuration folder of MacPanel)."""
    p = Path(os.path.abspath(path))
    if p in (env.home, Path("/"), env.home / "Library", env.brew, env.brew / "var", env.brew / "bin", env.home / "Library/LaunchAgents", env.home / "Library/Logs"):
        raise UninstallError(f"menolak menghapus {p}")
    if _inside(env.home, p) or _inside(env.brew, p):  # MACPANEL_HOME can be anything, also a parent of the home folder or a path in different letter case
        raise UninstallError(f"menolak menghapus {p}: folder rumah atau Homebrew ada di dalamnya")
    for root in allowed_roots(env):
        if root is None:
            continue
        r = Path(os.path.abspath(str(root)))
        if p == r or r in p.parents:
            return p
    raise UninstallError(f"path di luar daftar yang boleh dihapus: {p}")


def _inside(child, parent):
    """child is the same as parent or inside it, according to the disk: through links, and on APFS regardless of upper/lower case."""
    c, p = Path(os.path.realpath(child)), Path(os.path.realpath(parent))
    return any(a == p or (a.exists() and p.exists() and os.path.samefile(a, p)) for a in (c, *c.parents))


def data_dirs(env):
    """The folders in var/ that level 3 deletes: the fixed list and the database folders of other versions, without those that never go into a backup."""
    return [d for d in dict.fromkeys([*DATA_DIRS, *env.db_dirs]) if d not in env.undumped]


def ours(names, fixed):
    """Names of the packages or services in the bundle: the fixed list (in its order), then other versions that are installed."""
    return [*[n for n in fixed if n in names], *sorted(n for n in names if n not in fixed and VERSIONED.fullmatch(n))]


def build_plan(env, level, backup_dir=None, with_docker=False):
    """The steps in order. Does not change the machine; the only thing it reads is where --backup-dir is."""
    if level not in (1, 2, 3, 4):
        raise UninstallError("tingkat harus 1, 2, 3, atau 4")
    if level == 4:
        return tailscale_steps(env)
    if level == 3:
        guard_path(env, env.mp)  # before anything is removed, not in the last step
        if not backup_dir:
            raise UninstallError("tingkat 3 wajib --backup-dir (lokasi di luar ~/MacPanel)")
        bd = Path(os.path.abspath(backup_dir))
        doomed = [env.mp, env.home / ".config/macminiops", env.home / ".cache/macpanel", *(env.brew / "var" / d for d in data_dirs(env))]
        if any(_inside(bd, d) for d in [*doomed, *([Path(env.mkcert_caroot)] if env.mkcert_caroot else [])]):
            raise UninstallError("--backup-dir tidak boleh berada di dalam folder yang ikut dihapus (~/MacPanel, ~/.config/macminiops, data database)")
    P = []
    gl = f"gui/{env.uid}"
    la = env.home / "Library/LaunchAgents"

    def agent_steps(labels, lvl, phase):
        for lab in labels:
            if lab in env.agents:
                P.append(step(lvl, phase, "exec", f"hentikan LaunchAgent {lab}", argv=["/bin/launchctl", "bootout", f"{gl}/{lab}"], tolerate=True))
                P.append(step(lvl, phase, "rm", f"hapus {lab}.plist", path=str(la / f"{lab}.plist")))

    def lab(lvl, phase, desc, *args, tolerate=False):
        P.append(step(lvl, phase, "exec", desc, argv=[str(env.mp / "server/scripts/macpanel"), *args], tolerate=tolerate))

    # level 1: the internet path is put back and CHECKED before a single agent is removed
    if env.tun:
        P.append(step(1, "L1 persiapan", "check_tun", f"lepas mode semua aplikasi (TUN) lebih dulu, di Terminal: {TUN_REMOVE}"))
    if env.fw_helper:
        P.append(step(1, "L1 persiapan", "check_fw", "pastikan tidak ada perubahan firewall yang masih menunggu konfirmasi"))
    if "com.macminiops.warp-full" in env.agents:
        lab(1, "L1 persiapan", "kembalikan WARP dari terowongan penuh ke mode Proxy", "tun", "off")
    if env.net:
        lab(1, "L1 persiapan", "kembalikan proxy sistem macOS ke pengaturan sebelum MacPanel", "warp", "sysproxy", "off")
        lab(1, "L1 persiapan", "kembalikan DNS sistem ke pengaturan sebelum MacPanel", "doh", "off")
    P.append(step(1, "L1 persiapan", "check_net", "pastikan proxy dan DNS sistem tidak lagi menunjuk ke layanan yang akan dilepas", stops_dns=level >= 2))
    if env.webrtc:
        lab(1, "L1 persiapan", "kembalikan pengaturan WebRTC Firefox", "webrtc", "off", "firefox", tolerate=True)
    for n in env.tunnels:
        lab(1, "L1 persiapan", f"tutup alamat publik sementara situs {n}", "public", "off", n, tolerate=True)
    if env.domain:  # when this fails, for instance without internet, the tunnel still stops together with its agent below
        lab(1, "L1 persiapan", f"tutup alamat tetap di domain {env.domain}, lalu hapus catatan DNS, tunnel, dan kredensialnya", "public", "domain", "remove", "--yes", tolerate=True)
    if env.lists:  # without the panel nobody downloads them again, and the addresses get other owners
        lab(1, "L1 persiapan", "lepas daftar alamat jahat dari nginx", "waf", "lists", "set", "--off", tolerate=True)
    # Only the panel site: without the panel it answers 502. Before the agents are removed, so that an nginx that refuses the configuration stops everything
    # while the panel is still there.
    if env.panel_site:
        conf, main = str(panel_conf(env.mp)), str(env.mp / "server/nginx/nginx.conf")
        P.append(step(1, "L1 persiapan", "panel_site", "hapus situs panel dari nginx; situs lain tetap dilayani", path=conf, conf=main, strict=level == 1))
    agent_steps([*PANEL_AGENTS, *sorted(a for a in env.agents if a.startswith(PROXY_PREFIX))], 1, "L1 panel")
    if env.menubar:
        P.append(step(1, "L1 panel", "rm", "hapus aplikasi menu bar", path=str(env.home / MENUBAR_APP)))
        for f in MENUBAR_FILES:
            P.append(step(1, "L1 panel", "rm", "hapus pengaturan aplikasi menu bar", path=str(env.home / f), missing_ok=True))
    if env.doh_snippet:
        P.append(step(1, "L1 panel", "rm", "hapus terusan DNS terenkripsi dari dnsmasq", path=str(env.brew / "etc/dnsmasq.d/macminiops-doh.conf"), missing_ok=True))
        if "dnsmasq" in env.services:
            P.append(step(1, "L1 panel", "sudo", "mulai ulang dnsmasq tanpa terusan itu", argv=["/bin/launchctl", "kickstart", "-k", "system/sh.brew.dnsmasq"], tolerate=True))
    if env.dns_lock and env.dns_lock["plain"]:
        P.append(step(1, "L1 panel", "sudo", "hapus terusan DNS terenkripsi dari dnsmasq", argv=["/bin/bash", f"{env.dns_lock['dir']}/apply.sh", "set", *env.dns_lock["plain"]], tolerate=True))
    # Only the helper (the door for CHANGING the rules). The pf-block daemon enforces the blocks; at level 1 the daemon and its files are not touched.
    if env.fw_helper:
        P.append(step(1, "L1 firewall", "sudo", "hentikan helper root firewall", argv=["/bin/launchctl", "bootout", "system/com.macminiops.fw-helper"], tolerate=True))
        for f in FW_HELPER_FILES:
            P.append(step(1, "L1 firewall", "sudo", f"hapus {f}", argv=["/bin/rm", "-f", f]))
    if env.keychain:
        P.append(
            step(
                1,
                "L1 panel",
                "exec",
                "hapus kunci enkripsi panel dari Keychain (rahasia TOTP tidak bisa dibaca lagi)",
                argv=["/usr/bin/security", "delete-generic-password", "-a", "panel", "-s", "panel-totp-key"],
                tolerate=True,
            )
        )
    P.append(step(1, "L1 panel", "rm", "hapus cache proxy npm", path=str(env.home / ".cache/macpanel"), missing_ok=True))
    if env.forms:  # the program was part of the panel; nginx goes on without it (formset.py)
        for p in env.forms:
            P.append(step(1, "L1 panel", "rm", "hapus pemeriksa isi formulir dan catatannya", path=p, missing_ok=True))
        if not env.isolated:  # else it goes with those sites
            P.append(step(1, "L1 panel", "rm", "hapus berkas uji isolasi", path=str(env.home / "Library/Caches/macpanel-bait"), missing_ok=True))
    for n in LOG_FILES[1]:
        P.append(step(1, "L1 panel", "rm", f"hapus log {n}", path=str(env.home / "Library/Logs" / n), missing_ok=True))
    if level == 1:
        return _sorted(P)

    # level 2. Workers and sites stop first, then (level 3) the backup while the databases are still running, and only then the rest.
    for w in env.workers:
        P.append(
            step(
                2,
                "L2 worker",
                "exec",
                f"hentikan salinan uji {w[len(COPY) :]}" if w.startswith(COPY) else f"hentikan PHP terisolasi {w[len(ISOLATED) :]}" if w.startswith(ISOLATED) else f"hentikan {w}",
                argv=["/bin/launchctl", "bootout", f"{gl}/{w}"],
                tolerate=True,
            )
        )
        P.append(step(2, "L2 worker", "save_agent", f"simpan definisi {w} ke {saved_dir(env)}", path=str(la / f"{w}.plist"), dest=str(saved_dir(env) / f"{w}.plist")))
    if any(w.startswith(COPY) for w in env.workers):
        P.append(step(2, "L2 worker", "rm", "hapus soket salinan uji", path=str(env.brew / "var/run/macpanel-preview"), missing_ok=True))
    if env.isolated or any(w.startswith(ISOLATED) for w in env.workers):  # the agent is only that of a site with PHP
        P.append(step(2, "L2 worker", "rm", "hapus soket situs terisolasi", path=str(env.brew / "var/run/macpanel-site"), missing_ok=True))
        P.append(step(2, "L2 worker", "rm", "hapus berkas uji isolasi", path=str(env.home / "Library/Caches/macpanel-bait"), missing_ok=True))
    if "colima" in env.formulas:
        P.append(step(2, "L2 aplikasi", "exec", "hentikan Docker/Colima (VM)", argv=[str(env.brew / "bin/colima"), "stop"], tolerate=True))
    agent_steps(APP_AGENTS, 2, "L2 aplikasi")
    agent_steps(unknown_agents(env), 2, "L2 aplikasi")
    for s in ours(env.services - set(env.undumped), USER_SERVICES):  # the service and package of a cluster of your own are left alone too
        web = s in ("nginx", "httpd") or s.startswith("php")
        P.append(step(2, "L2 situs" if web else "L2 aplikasi", "exec", f"hentikan dan lepas layanan brew {s}", argv=[str(env.brew / "bin/brew"), "services", "stop", s], tolerate=True))
    if env.nginx_link:  # after nginx has stopped. At level 1 this link stays: without it the sites are gone as soon as nginx or the Mac is restarted
        ngx = str(env.brew / "etc/nginx/nginx.conf")
        P.append(step(2, "L2 situs", "rm", "lepas tautan nginx.conf ke ~/MacPanel", path=ngx))
        P.append(step(2, "L2 situs", "restore_nginx", "pulihkan nginx.conf bawaan Homebrew (bila ada)", default=f"{ngx}.default", dest=ngx))
    for s in ROOT_SERVICES:
        if s in env.services:
            P.append(step(2, "L2 aplikasi", "sudo", f"hentikan dan lepas layanan root {s}", argv=[str(env.brew / "bin/brew"), "services", "stop", s], tolerate=True))
    if env.dns_lock:
        P.append(step(2, "L2 aplikasi", "sudo", f"hentikan dan hapus dnsmasq terkunci di {env.dns_lock['dir']}", argv=["/bin/bash", f"{env.dns_lock['dir']}/remove.sh"], tolerate=True))
    for z in env.resolvers:
        P.append(step(2, "L2 aplikasi", "sudo", f"hapus /etc/resolver/{z} (nama *.{z} tidak lagi dijawab di Mac ini)", argv=["/bin/rm", "-f", f"/etc/resolver/{z}"]))
    if env.pf_block:
        ports = ", ".join(map(str, env.fw_ports)) or "tidak ada"
        P.append(step(2, "L2 firewall", "sudo", "hentikan daemon blokir port", argv=["/bin/launchctl", "bootout", "system/com.macminiops.pf-block"], tolerate=True))
        P.append(step(2, "L2 firewall", "sudo", f"kembali ke aturan pf bawaan macOS; port yang terbuka lagi ke jaringan rumah: {ports}", argv=["/sbin/pfctl", "-f", "/etc/pf.conf"]))
        P.append(step(2, "L2 firewall", "sudo", "kosongkan aturan blokir yang masih termuat", argv=["/sbin/pfctl", "-a", "macminiops-block", "-F", "rules"], tolerate=True))
        for f in [*PF_BLOCK_FILES, *env.pf_backups]:
            P.append(step(2, "L2 firewall", "sudo", f"hapus {f}", argv=["/bin/rm", "-f", f]))
    if env.pf_rustdesk:
        s = str(env.mp / "server/scripts/rustdesk-lock.sh")
        P.append(step(2, "L2 firewall", "exec", "lepas kunci firewall RustDesk (skrip memanggil sudo sendiri)", argv=["/bin/bash", s, "--remove"], tolerate=True))
    for n in LOG_FILES[2]:
        P.append(step(2, "L2 aplikasi", "rm", f"hapus log {n}", path=str(env.home / "Library/Logs" / n), missing_ok=True))
    if level == 2:
        return _sorted(P)

    # level 3
    bd = Path(os.path.abspath(backup_dir))
    P.append(step(3, "L3 backup", "backup", f"backup akhir ke {bd} (backup DB, situs tanpa node_modules, backup lama, konfigurasi, catatan) lalu verifikasi", dest=str(bd)))
    for f in ours(env.formulas - set(env.undumped), FORMULAS + (DOCKER_FORMULAS if with_docker else [])):
        if f == "cloudflared" and env.own_tunnel:  # your own remote access; like Tailscale, it is not cut off at this level
            continue
        P.append(step(3, "L3 hapus", "exec", f"brew uninstall {f}", argv=[str(env.brew / "bin/brew"), "uninstall", "--formula", f], tolerate=True))
    for d in data_dirs(env):
        P.append(step(3, "L3 hapus", "rm", f"hapus data {d}", path=str(env.brew / "var" / d), missing_ok=True))
    if env.mkcert_caroot:
        P.append(step(3, "L3 hapus", "exec", "lepas CA mkcert dari Keychain (macOS meminta otorisasi)", argv=[str(env.brew / "bin/mkcert"), "-uninstall"], tolerate=True))
        P.append(step(3, "L3 hapus", "rm", "hapus berkas CA mkcert", path=str(env.mkcert_caroot), missing_ok=True))
    for n in LOG_FILES[3]:
        P.append(step(3, "L3 hapus", "rm", "hapus log worker dan cron", path=str(env.home / "Library/Logs" / n), missing_ok=True))
    P.append(step(3, "L3 hapus", "rm", "hapus pengaturan dan kredensial ~/.config/macminiops", path=str(env.home / ".config/macminiops"), missing_ok=True))
    if env.strangers:
        for d in MP_DIRS:
            P.append(step(3, "L3 akhir", "rm", f"hapus ~/MacPanel/{d}", path=str(env.mp / d), missing_ok=True))
    else:
        P.append(step(3, "L3 akhir", "rm", "hapus ~/MacPanel (situs, backup lama, dokumentasi, kode panel)", path=str(env.mp)))
    for l in env.cli_links:
        P.append(step(3, "L3 akhir", "rm", f"hapus tautan {l.name}", path=str(l)))
    return _sorted(P)


TS_FORMULA = "tailscale"


def tailscale_steps(env):
    """Level 4: only Tailscale (the Homebrew package and the system daemon). It stands alone and does not include levels 1-3."""
    P = []
    if TS_FORMULA in env.formulas:
        P.append(
            step(
                4, "L4 tailscale", "sudo", "hentikan tailscaled (layanan sistem; akses Tailscale putus saat ini juga)", argv=[str(env.brew / "bin/brew"), "services", "stop", TS_FORMULA], tolerate=True
            )
        )
        P.append(step(4, "L4 tailscale", "exec", "brew uninstall tailscale", argv=[str(env.brew / "bin/brew"), "uninstall", "--formula", TS_FORMULA]))
    return P


def remote_over_tailnet(environ=None):
    """True when this SSH session comes from a tailnet address (100.64.0.0/10 or fd7a:115c:a1e0::/48): disconnecting Tailscale would end the session."""
    import ipaddress

    sc = (environ if environ is not None else os.environ).get("SSH_CONNECTION", "").split()
    if not sc:
        return False
    try:
        ip = ipaddress.ip_address(sc[0])
    except ValueError:
        return True  # cannot be read: assume a risk
    return ip in ipaddress.ip_network("100.64.0.0/10") or ip in ipaddress.ip_network("fd7a:115c:a1e0::/48")


# The L3 backup before the L2 apps: database dumps can only be made while the databases are running.
_ORDER = {
    "L1 persiapan": 5,
    "L1 panel": 10,
    "L1 firewall": 11,
    "L2 worker": 15,
    "L2 situs": 16,
    "L3 backup": 18,
    "L2 aplikasi": 20,
    "L2 firewall": 21,
    "L3 hapus": 31,
    "L4 tailscale": 40,
    "L3 akhir": 99,
}


def unknown_agents(env):
    """The com.macminiops.* LaunchAgents that are in no list: components newer than this file. Removed at level 2."""
    known = {*PANEL_AGENTS, *APP_AGENTS, *KEEP_AGENTS}
    return sorted(a for a in env.agents if a not in known and not a.startswith(PROXY_PREFIX))


def saved_dir(env):
    """The definitions of workers and cron. Inside server/, so they go into the final backup of level 3 together with their scripts (server/tasks)."""
    return env.mp / "server/saved-agents"


def kept(env, level, plan, with_docker=False):
    """What is STILL there after this plan, computed from the machine and the plan (not a fixed text)."""
    if level == 4:
        return []
    gone = {s["path"] for s in plan if s["op"] in ("rm", "save_agent")}
    la = env.home / "Library/LaunchAgents"
    out = []
    if level == 1 and env.pf_block:
        ports = ", ".join(map(str, env.fw_ports)) or "tidak ada"
        rd = ", termasuk RustDesk" if 21118 in env.fw_ports else ""
        out.append(f"blokir port dari jaringan rumah{rd} (port diblokir: {ports}): daemon com.macminiops.pf-block, {', '.join(PF_BLOCK_FILES[1:5])}")
    if level == 1 and env.pf_rustdesk:
        out.append("kunci firewall RustDesk versi lama (com.macminiops.pf-rustdesk)")
    jobs = [w for w in env.workers if not w.startswith((COPY, ISOLATED))]
    copies, boxed = ([w[len(x) :] for w in env.workers if w.startswith(x)] for x in (COPY, ISOLATED))
    if level == 1 and jobs:
        out.append("worker dan cron tetap berjalan: " + ", ".join(jobs))
    if level == 1 and boxed:
        out.append(f"situs terisolasi tetap berjalan: {', '.join(boxed)}")
    names = ", ".join(copies)
    if copies and level == 1:
        out.append(f"salinan uji tetap berjalan: {names}")
    if copies and level == 2:
        out.append(f"salinan uji berhenti; folder dan databasenya tetap ada: {names}")
    if copies and level == 3:
        out.append(f"salinan uji: foldernya ikut backup akhir, databasenya tidak: {names}")
    if level > 1 and jobs:
        where = "server.tar.gz di folder backup akhir (server/saved-agents)" if level == 3 else str(saved_dir(env))
        out.append(f"definisi worker dan cron: {where}; skripnya di server/tasks")
    agents = [a for a in sorted(env.agents - set(KEEP_AGENTS)) if str(la / f"{a}.plist") not in gone]
    if agents:
        out.append("LaunchAgent: " + ", ".join(agents))
    if level < 3:
        out.append(f"{env.mp}: situs, backup, catatan, dan kode panel; perintah `macpanel` tetap bisa dipakai")
        out.append(f"{env.home / '.config/macminiops'}: pengaturan dan kredensial")
        out.append(f"data database di {env.brew / 'var'}")
    if level == 1 and env.nginx_link:
        ngx = env.brew / "etc/nginx"
        out.append(f"situs, tetap dilayani juga setelah nginx atau Mac dimulai ulang: tautan {ngx / 'nginx.conf'}, {env.mp / 'server/nginx'}, {ngx / 'certs'}")
    if level == 1:
        out += [f"layanan yang sedang berjalan: {', '.join(sorted(env.services))}"] if env.services else []
        out += [f"/etc/resolver/{z}" for z in env.resolvers]
        out += [f"dnsmasq terkunci di {env.dns_lock['dir']}; tetap menjawab nama lokal"] if env.dns_lock else []
    removed = {s["argv"][-1] for s in plan if s["op"] == "exec" and s["argv"][1:2] == ["uninstall"]}
    left = [f for f in sorted(ours(env.formulas, [*FORMULAS, *DOCKER_FORMULAS])) if f not in removed]
    if left:
        out.append("paket Homebrew: " + ", ".join(left))
    if env.colima_data:
        out.append(f"{env.home / '.colima'}: mesin virtual Docker beserta container dan volumenya")
    if level == 3:
        if env.undumped:
            out.append("data database yang bukan dipasang MacPanel; tidak ikut backup, jadi tidak dihapus: " + ", ".join(str(env.brew / "var" / d) for d in env.undumped))
        if env.strangers:
            out.append(f"isi {env.mp} yang bukan buatan panel: {', '.join(env.strangers[:12])}{' ...' if len(env.strangers) > 12 else ''}")
        elif env.mp.is_symlink():
            out.append(f"isi {os.path.realpath(env.mp)}: ~/MacPanel hanya tautan ke sana, dan yang dihapus tautannya")
        out.append(f"berkas konfigurasi paket di {env.brew / 'etc'}")
    if env.leftovers:
        out.append(f"{len(env.leftovers)} berkas cadangan plist di {la} (tidak dijalankan)")
    other = [d for d in env.daemons if d not in KNOWN_DAEMONS and not (env.tun and d == TUN_DAEMON)]
    if other:
        out.append("LaunchDaemon root yang TIDAK dilepas perintah ini, lepas dengan caranya sendiri: " + ", ".join(other))
    return out


def _sorted(plan):
    """Sort by phase; within a phase the order in which the steps were made is kept (stable sort)."""
    return sorted(plan, key=lambda s: _ORDER[s["phase"]])


# ---------------------------------------------------------------- backup


def _walk_size(root, skip=("node_modules",)):
    total = 0
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in skip]
        for f in fn:
            try:
                total += os.lstat(os.path.join(dp, f)).st_size
            except OSError:
                pass
    return total


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _tar(src, out, skip=("node_modules",)):
    def flt(ti):
        return None if any(part in skip for part in Path(ti.name).parts) else ti

    with tarfile.open(out, "w:gz") as t:
        t.add(src, arcname=Path(src).name, filter=flt)


def new_backup(env, since):
    """The folder that `macpanel backup run` has just made, according to its own record (backup-last.json). The location can be on another disk, and the working
    folder in ~/MacPanel/backup always changes, so the age of the files there proves nothing."""
    d = _json(env.home / ".config/macminiops/backup-last.json")
    name, loc, at = d.get("name"), d.get("loc"), d.get("at")
    if d.get("ok") is True and isinstance(at, int) and at >= since - 5 and re.fullmatch(r"\d{8}-\d{6}", str(name)):
        p = (env.mp / "backup/staging" if loc == "internal" else Path(str(loc)) / "macmini-backup") / str(name)
        if p.is_dir():
            return p
    raise UninstallError("backup baru (dump database) tidak ditemukan setelah `macpanel backup`; tidak ada yang dihapus")


def missing_dumps(env, backup):
    """Data folders that are about to be deleted while the dump of their engine is not in that backup."""
    var = env.brew / "var"
    filled = [(var / d, backup / DB_DUMP[engine_of(d)][1]) for d in data_dirs(env) if engine_of(d) and (var / d).is_dir() and any((var / d).iterdir())]
    return [f"{d} ({dump.name})" for d, dump in filled if not (dump.is_file() and dump.stat().st_size)]


def make_backup(env, dest, run_lab_backup, now=time.time):
    """The final backup. Returns the backup folder. Canceled (UninstallError) when there is not enough space or the verification fails."""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    os.chmod(dest, 0o700)
    need = _walk_size(env.mp / "wwwroot") + _walk_size(env.mp / "backup", ()) + _walk_size(env.home / ".config/macminiops", ())
    free = shutil.disk_usage(dest).free
    if free < need * 1.2 + (200 << 20):
        raise UninstallError(f"ruang kosong di {dest} kurang: perlu ±{need * 1.2 / 1e9:.1f} GB, ada {free / 1e9:.1f} GB")
    started = now()
    run_lab_backup()
    bk, fresh = env.mp / "backup", new_backup(env, started)
    lost = missing_dumps(env, fresh)
    if lost:
        raise UninstallError(f"data ini tidak ada salinannya di backup, jadi tidak ada yang dihapus: {', '.join(lost)}")
    out = dest / f"macpanel-final-{time.strftime('%Y%m%d-%H%M%S', time.localtime(now()))}"
    out.mkdir(mode=0o700)
    arts = []
    for name, src in (
        ("wwwroot", env.mp / "wwwroot"),
        ("config", env.home / ".config/macminiops"),
        ("notes", env.mp / "notes"),
        ("docs", env.mp / "docs"),
        ("server", env.mp / "server"),
        ("redis", env.brew / "var/db/redis"),
    ):
        if src.exists():
            o = out / f"{name}.tar.gz"
            _tar(src, o, skip=("node_modules",) if name in ("wwwroot", "server") else ())
            arts.append(o)
    if bk.is_dir():
        shutil.copytree(bk, out / "backup", symlinks=True)
    if bk not in fresh.parents:  # the backup location is on another disk: its latest dump is still included here
        shutil.copytree(fresh, out / "backup/staging" / fresh.name, symlinks=True)
    manifest = {}
    for p in sorted(out.rglob("*")):
        if p.is_file():
            manifest[str(p.relative_to(out))] = _sha256(p)
    (out / "MANIFEST.json").write_text(json.dumps({"dibuat": time.strftime("%Y-%m-%d %H:%M:%S"), "files": manifest}, indent=1))
    for p in arts:
        os.chmod(p, 0o600)
    verify_backup(out)
    return out


def verify_backup(out):
    """Read everything back: the hashes match the manifest, and every archive can be read to the end. Failure = UninstallError."""
    out = Path(out)
    try:
        m = json.loads((out / "MANIFEST.json").read_text())["files"]
    except (OSError, ValueError, KeyError) as e:
        raise UninstallError(f"manifest backup tidak terbaca: {e}")
    if not m:
        raise UninstallError("backup kosong")
    for rel, h in m.items():
        p = out / rel
        if not p.is_file() or _sha256(p) != h:
            raise UninstallError(f"verifikasi backup gagal: {rel}")
        if rel.endswith(".tar.gz"):
            try:
                with tarfile.open(p) as t:
                    n = 0
                    for ti in t:
                        n += 1
                        if ti.isreg():
                            f = t.extractfile(ti)
                            while f and f.read(1 << 20):
                                pass
                    if n == 0:
                        raise UninstallError(f"arsip kosong: {rel}")
            except (tarfile.TarError, EOFError, OSError) as e:
                raise UninstallError(f"arsip rusak {rel}: {e}")
    return len(m)


# ---------------------------------------------------------------- eksekusi


def net_problems(stops_dns, run=None):
    """Reasons why removing the services now would cut off the internet of this Mac. Empty = safe. Read-only (`networksetup -get...`)."""
    from labcli import securedns, warp

    svcs = warp.enabled_services(run)
    if not svcs:
        return ["pengaturan jaringan macOS tidak terbaca"]
    socks = [(s, warp.service_socks(s, run)) for s in svcs]
    # panel_port, not is_ours: the port of a connection that was already removed from the list also dies with its agent
    out = [f"proxy sistem {s} masih menunjuk ke MacPanel" for s, k in socks if k["enabled"] and k["server"] == warp.PROXY_HOST and warp.panel_port(k["port"])]
    held = securedns.load_state()["services"]
    for s in svcs:
        if s in held:
            out.append(f"DNS {s} belum dikembalikan ke pengaturan semula")
        elif stops_dns and securedns.LISTEN_HOST in securedns.get_dns(s, run):
            out.append(f"DNS {s} menunjuk ke {securedns.LISTEN_HOST}, padahal dnsmasq akan dihentikan")
    return out


def save_agent(env, src, dest):
    """Move a worker/cron definition: copy it, compare the contents, only then delete the original. Another version already saved is not overwritten."""
    src, dest = guard_path(env, src), Path(dest)
    if dest.parent != saved_dir(env) or not src.name.startswith("com.lab."):
        raise UninstallError(f"menolak memindahkan {src}")
    if not src.exists():
        return None
    dest.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(dest.parent, 0o700)
    base, n = dest, 1
    while dest.exists() and not filecmp.cmp(src, dest, shallow=False):
        n += 1
        dest = base.with_name(f"{base.stem}.{n}.plist")
    shutil.copy2(src, dest)
    os.chmod(dest, 0o600)
    if not filecmp.cmp(src, dest, shallow=False):
        raise UninstallError(f"salinan {src.name} tidak sama dengan aslinya")
    src.unlink()
    return dest


def remove_panel_site(env, runner, path, main, strict, now=time.time):
    """Take panel.conf out of nginx. Its contents are saved in server/nginx/ (outside sites/, so it is not loaded).

    strict (level 1): when nginx refuses the configuration that remains, panel.conf is put back and the removal stops, because the other sites would not
    come up again after nginx is restarted. At levels 2 and 3 nginx is stopped after this."""
    conf = guard_path(env, path)
    if not conf.exists():
        return None
    base = conf.parent.parent / f"panel.conf.bak-{time.strftime('%Y%m%d-%H%M%S', time.localtime(now()))}"
    saved, n = base, 1
    while saved.exists():
        n += 1
        saved = base.with_name(f"{base.name}-{n}")
    conf.rename(saved)
    nginx = str(env.brew / "bin/nginx")
    if runner.run([nginx, "-t", "-q", "-c", main]) and strict:
        saved.rename(conf)
        raise UninstallError(
            "nginx menolak konfigurasinya (pesan di atas), jadi situs tidak akan jalan lagi setelah nginx dimulai ulang. Situs panel dikembalikan; perbaiki berkas yang disebut, lalu ulangi"
        )
    runner.run([nginx, "-s", "reload"])  # fails when nginx is down: it reads the new configuration when it comes up
    return saved


class Runner:
    def run(self, argv, sudo=False):
        full = (["/usr/bin/sudo"] + argv) if sudo else argv
        try:
            return subprocess.run(full).returncode
        except FileNotFoundError:
            return 127  # the program does not exist: the same answer as a shell gives, and a step that may fail still may fail

    def net_problems(self, stops_dns):
        return net_problems(stops_dns)

    def fw_pending(self):
        return os.path.exists(FW_PENDING)

    def tun_present(self):
        return os.path.lexists(TUN_DIR)


def tun_blocker():
    return f"mode semua aplikasi (TUN) masih terpasang, dan melepas mihomo sekarang bisa memutus internet Mac ini. Jalankan dulu: {TUN_REMOVE}. Setelah {TUN_DIR} hilang, ulangi perintah ini"


def execute(env, plan, runner=None, out=sys.stdout, lab_backup=None):
    runner = runner or Runner()
    os.chdir(env.home)  # do not stand inside a folder that is about to be deleted
    n = len(plan)
    for i, s in enumerate(plan, 1):
        print(f"[{i}/{n}] {T(s['desc'])}", file=out)
        op = s["op"]
        try:
            if op in ("exec", "sudo"):
                rc = runner.run(s["argv"], sudo=(op == "sudo"))
                if rc and not s["tolerate"]:
                    raise UninstallError(f"kode keluar {rc}")
                if rc:
                    print("      " + T(f"(dilewati: kode {rc})"), file=out)
            elif op == "rm":
                p = guard_path(env, s["path"])
                if not os.path.lexists(p):
                    if not s.get("missing_ok", False):
                        print("      " + T("(sudah tidak ada)"), file=out)
                    continue
                if p.is_symlink() or p.is_file():
                    p.unlink()
                else:
                    shutil.rmtree(p)
            elif op == "check_fw":
                if runner.fw_pending():
                    raise UninstallError("ada perubahan firewall yang menunggu konfirmasi; pertahankan (macpanel firewall confirm) atau tunggu dibatalkan otomatis, lalu ulangi")
            elif op in ("check_tun", "check_net") and runner.tun_present():
                raise UninstallError(tun_blocker())  # check_net too: the TUN may have been installed after the plan was made
            elif op == "check_tun":
                print("      " + T("(sudah dilepas)"), file=out)
            elif op == "check_net":
                bad = runner.net_problems(s["stops_dns"])
                if bad:
                    raise UninstallError("; ".join(bad) + ". Belum ada layanan yang dilepas. Perbaiki di System Settings > Network, lalu ulangi")
            elif op == "save_agent":
                saved = save_agent(env, s["path"], s["dest"])
                print("      " + (str(saved) if saved else T("(sudah tidak ada)")), file=out)
            elif op == "panel_site":
                copy = remove_panel_site(env, runner, s["path"], s["conf"], s["strict"])
                print("      " + (T(f"salinannya: {copy}") if copy else T("(sudah tidak ada)")), file=out)
            elif op == "restore_nginx":
                d, t = Path(s["default"]), Path(s["dest"])
                if d.exists() and not os.path.lexists(t):
                    shutil.copy2(d, t)
            elif op == "backup":
                # 3 = partial: a database engine was left out. missing_dumps in make_backup decides whether its data is still here, and names it.
                lb = lab_backup or (lambda: runner.run([str(env.mp / "server/scripts/macpanel"), "backup", "run"]) in (0, 3) or (_ for _ in ()).throw(UninstallError("macpanel backup gagal")))
                outdir = make_backup(env, s["dest"], lb)
                print("      " + T(f"backup terverifikasi: {outdir}"), file=out)
            else:
                raise UninstallError(f"op tidak dikenal: {op}")
        except UninstallError as e:
            print(T(f"GAGAL pada langkah {i}: {e}. Berhenti; langkah berikutnya tidak dijalankan."), file=out)
            return 1
        except OSError as e:
            print(T(f"GAGAL pada langkah {i}: {e}. Berhenti."), file=out)
            return 1
    return 0


def print_plan(plan, level, out=sys.stdout, env=None, with_docker=False):
    names = {
        4: "HANYA Tailscale dihapus (akses jarak jauh lewat Tailscale berakhir)",
        1: "panel dan integrasinya (situs tetap dilayani)",
        2: "panel + aplikasi bundel dihentikan (paket dan data tetap)",
        3: "SEMUA: paket, data, dan ~/MacPanel dihapus setelah backup terverifikasi",
    }
    print(T(f"Rencana uninstall tingkat {level}: {names[level]}"), file=out)
    phase = None
    for i, s in enumerate(plan, 1):
        if s["phase"] != phase:
            phase = s["phase"]
            print(f"\n{T(phase)}", file=out)
        gone = s["op"] in ("rm", "panel_site")
        tag = {
            "sudo": "[sudo] ",
            "rm": "[hapus] ",
            "panel_site": "[hapus] ",
            "backup": "[backup] ",
            "save_agent": "[simpan] ",
            "check_tun": "[Anda jalankan] ",
            "check_fw": "[periksa] ",
            "check_net": "[periksa] ",
        }.get(s["op"], "")
        where = f": {s['path']}" if gone else ""
        desc = T(s["desc"])
        if gone:  # the verb is already in the [hapus] mark
            desc = desc.removeprefix("hapus ").removeprefix("delete ")
        print(f"  {i:>2}. {T(tag) if tag else ''}{desc}{where}", file=out)
    if env is not None and env.net and level != 4:
        print("\n" + T("Perhatian: aplikasi Docker yang diarahkan ke proxy panel kehilangan internet. Matikan proxy-nya dulu (tab Proxy, atau `macpanel warp app off <aplikasi>`)."), file=out)
    if level == 3 and not with_docker and env is not None:
        opt = [f for f in DOCKER_FORMULAS if f in env.formulas]
        if opt:
            print("\n" + T(f"Opsional, TIDAK ikut dihapus: {', '.join(opt)}. Tambahkan --with-docker-tools bila memang ingin menghapusnya."), file=out)
    if level == 4:
        print("\n" + T("Tidak disentuh: panel, situs, database, backup, dan /etc/resolver/*."), file=out)
        print(T("Status node di Tailscale (/var/lib/tailscale) tetap; hapus perangkat ini di admin console Tailscale bila tidak dipakai lagi."), file=out)
        return
    if env is not None:
        print("\n" + T("Tetap ada setelah tingkat ini:"), file=out)
        for k in kept(env, level, plan, with_docker):
            print(f"  - {T(k)}", file=out)
    print("\n" + T("Tidak disentuh:"), file=out)
    for u in untouched(env):
        print(f"  - {T(u)}", file=out)


def uninstall_cmd(a):
    global LANG
    LANG = getattr(a, "lang", "id")
    env = detect()
    plan = []
    try:
        if a.level == 4:
            if os.geteuid() == 0:
                raise UninstallError("jangan jalankan sebagai root; sudo dipanggil per langkah")
            if a.apply and remote_over_tailnet() and not a.allow_remote_cut:
                raise UninstallError(
                    "sesi SSH ini lewat Tailscale: menghapus Tailscale akan memutus sesi ini di tengah jalan dan Anda tidak bisa masuk lagi dari jauh. Jalankan dari layar/keyboard Mac ini, atau tambahkan --allow-remote-cut bila memang sadar."
                )
            plan = build_plan(env, 4)
            if not plan:
                raise UninstallError("Tailscale tidak terpasang lewat Homebrew; tidak ada yang dilepas (versi aplikasi: hapus lewat Finder)")
        elif not env.mp.exists():
            raise UninstallError(f"{env.mp} tidak ada; tidak ada yang bisa dilepas")
        if a.level != 4:
            if (env.mp / "server").exists() is False:
                raise UninstallError(f"{env.mp} tidak tampak seperti instalasi MacPanel (tanpa folder server/); dibatalkan")
            if os.geteuid() == 0:
                raise UninstallError("jangan jalankan sebagai root; sudo dipanggil per langkah")
            plan = build_plan(env, a.level, a.backup_dir, a.with_docker_tools)
    except UninstallError as e:
        print(f"{PROG}:", T(str(e)), file=sys.stderr)
        return 1
    print_plan(plan, a.level, env=env, with_docker=a.with_docker_tools)
    if not a.apply:
        print("\n" + T("INI HANYA RENCANA. Tidak ada yang diubah. Tambahkan --apply untuk menjalankan."))
        return 0
    if a.level != 4 and env.tun:
        print(f"{PROG}: {T(tun_blocker())}.", file=sys.stderr)
        return 1
    if a.level == 3 and not a.with_docker_tools and sys.stdin.isatty() and any(f in env.formulas for f in DOCKER_FORMULAS):
        if input("\n" + T("Hapus juga alat Docker (colima, docker, docker-compose, lima)? [y/N] ")).strip().lower() == "y":
            a.with_docker_tools = True
            plan = build_plan(env, a.level, a.backup_dir, True)
    if a.level in (3, 4):
        what = "MENGHAPUS SEMUANYA" if a.level == 3 else "MENGHAPUS TAILSCALE (akses jarak jauh berakhir)"
        if a.confirm_host != hostname() and not (sys.stdin.isatty() and input("\n" + T(f"Ketik nama mesin ({hostname()}) untuk {what}: ")).strip() == hostname()):
            print(f"{PROG}:", T("nama mesin tidak cocok; dibatalkan."), file=sys.stderr)
            return 1
    elif not a.yes:
        if not sys.stdin.isatty() or input("\n" + T("Ketik 'uninstall' untuk melanjutkan: ")).strip() != "uninstall":
            print(f"{PROG}:", T("dibatalkan."), file=sys.stderr)
            return 1
    if any(s["op"] == "sudo" for s in plan):
        if subprocess.run(["/usr/bin/sudo", "-v"]).returncode:
            print(f"{PROG}:", T("sudo gagal; jalankan dari terminal Anda sendiri."), file=sys.stderr)
            return 1
    return execute(env, plan)
