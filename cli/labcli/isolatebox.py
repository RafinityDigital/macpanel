"""The closed box of a site that is open to the internet: when somebody breaks into the site, the code that they run cannot read the private files of the owner, the
other sites, the panel or the backups.

It is wider than the box of a test copy (previewbox.py): the internet stays open, and so do the database, the Redis and the Mailpit that the site uses. Everything
that runs code from the folder of the site belongs in it, because one program left outside makes the box worthless: its PHP, its app, its workers and schedules
(isolate.py) and the steps of a deploy (building).

Refusals carry a mark with the name of the site, by which denied() finds them in the log of macOS. What nobody can allow is written last, because the last rule
that matches counts, and has a mark of its own.

What macOS cannot do here: limit an address (only ports), so the network at home and the tailnet stay as reachable as the internet is.
"""

import os
import re
import secrets
import socket
import subprocess
from pathlib import Path
from typing import NamedTuple

from labcli import backupdest, backuploc, boxkit, core
from labcli import isolaterec as rec
from labcli.boxkit import HELPERS, KEYS, LOOKUP, NAMES, REFUSED, SANDBOX, TOOLS, TRUST, Unproven

SHARED = Path("/opt/homebrew/var/run")  # the sockets of the PHP that all other sites share
RUN = SHARED / "macpanel-site"  # its own folder per site; a socket path has room for 104 bytes
RULES = 1  # of profile() and of how the programs start. A site that runs under an older number is started again after an update of MacPanel
PHP_LOGS = ("fpm.log", "php.log")
SOFT, HARD, PROOF = "MPSITUS", "MPKERAS", "MPBUKTI"  # the marks: what the owner can allow, what nobody can, and what prove() asked for itself
PANEL_PORTS = (22, 9100, 9101)  # sshd, the panel and its webhooks
# Every program asks for these, and does without them. Not worth a line in the list of what was refused.
NOISE = ("com.apple.logd", "com.apple.diagnosticd", "com.apple.system.notification_center", "com.apple.cfprefsd.agent", "com.apple.cfprefsd.daemon")
QUIET_PLACES = (".CFUserTextEncoding", "Library/Preferences")
SNMP = "/opt/homebrew/var/db/net-snmp"  # an extension of PHP looks for it in every process
KEYCHAIN = ("com.apple.SecurityServer", "com.apple.securityd.xpc")
PROBE_SECS = 10
ANY_BACKUP = f'(regex #"^/Volumes/([^/]+/)+{re.escape(backuploc.SUBDIR)}(/|$)")'  # also of a disk that no list knows


class Site(NamedTuple):
    """What the rules need to know about a site."""

    name: str
    dir: Path  # of the project
    ports: tuple = ()  # on this Mac: its database, its Redis, its Mailpit
    listen: tuple = ()  # the port of its own app
    outputs: tuple = ()  # logs that launchd opens for it. A program may ask what they are, not read them
    scripts: tuple = ()  # of its schedules; they are in the folder of the panel
    sockets: tuple = ()  # of its database, when its settings say "localhost"


def sock(name, v):
    """The name of the file is that of the shared PHP, so that everything that reads the PHP version out of a site config still can."""
    return RUN / name / f"php-fpm-dev-{v}.sock"


def folders(name):
    """What the box needs, as real folders and files."""
    box = rec.state(name)
    for d in (rec.DIR, RUN):
        d.mkdir(parents=True, exist_ok=True)
        d.chmod(0o700)
    for d in (box, box / "tmp", box / "home", box / "log", RUN / name):
        boxkit.own_folder(d)
    for x in ("serve.log", *PHP_LOGS):
        boxkit.own_file(box / "log" / x)
    return box


# ---------------------------------------------------------------- the rules


def _above(items):
    return [p for d in items for p in Path(d).parents]


def never():
    """Folders that stay closed whatever the owner allows: keys, Keychain, the panel with its settings and secrets, and the backups, also those on a disk that is
    not the one in use now."""
    home, root = core.HOME.resolve(), core.ROOT.resolve()
    kept = {backuploc.active(), *(i["loc"] for i in backuploc.load_catalog()["items"])}
    away = [x for x in (backupdest.read_dest()["OFFSITE_DIR"], *(str(backuploc.root_of(x)) for x in sorted(kept))) if x]
    return [*((home / x).resolve() for x in KEYS), (home / ".config/macminiops").resolve(), *(root / x for x in ("server", "backup", "notes")), *map(Path, away)]


def _mark(kind, name):
    return f'(with message "{kind}:{name}")'


def profile(site, allow=(), trial=False):
    """The rules as macOS reads them. allow: what the owner allowed, [{"kind", "what"}]. trial: reading and connecting on this Mac is written down, not refused."""
    own, box = site.dir.resolve(), rec.state(site.name).resolve()
    home, root = core.HOME.resolve(), core.ROOT.resolve()
    soft, hard = _mark(SOFT, site.name), _mark(HARD, site.name)
    loose = f"allow (with report) {soft}" if trial else f"deny {soft}"
    more = {k: [Path(a["what"]).resolve() if k != "port" else int(a["what"]) for a in allow if a["kind"] == k] for k in rec.KINDS}
    work, logs = (own, box / "tmp", box / "home"), [box / "log" / x for x in PHP_LOGS]
    tools = [(home / x).resolve() for x in TOOLS]
    reads = [*work, *tools, *more["read"], *more["write"]]
    files = [box / "fpm.conf", *logs, *site.scripts]
    asked = [*_above([*reads, *files, *site.outputs]), box / "log/serve.log", *site.outputs]  # Node ends at once when it may not ask what its output is
    hidden = (home, root, "/Users", "/Volumes", "/private/tmp", "/private/var/folders", "/opt/homebrew/var", "/opt/homebrew/etc/nginx", RUN.resolve())
    to = lambda ports: "".join(f' (remote ip "localhost:{p}")' for p in ports)
    at = lambda ports: "".join(f' (local ip "localhost:{p}")' for p in ports)
    reach, listen = [*site.ports, *site.listen, *more["port"]], [*site.listen, *more["port"]]
    out = [
        "(version 1)",
        "(allow default)",
        f"(deny mach-lookup {soft})",
        f"(allow mach-lookup{boxkit.names((NAMES, *TRUST))})",
        f"(deny mach-lookup{boxkit.names(NOISE)} (with no-report))",
        "(deny mach-register) (deny mach-priv*) (deny job-creation) (deny appleevent-send)",
        "(deny signal) (allow signal (target same-sandbox))",
        "(deny process-info*) (allow process-info* (target same-sandbox))",
        f"(deny process-exec{boxkit.paths('literal', HELPERS)} {soft})",
        f"(deny file-write* {soft})",
        f'(allow file-write*{boxkit.paths("subpath", [*work, *more["write"]])} (literal "/dev/null") (literal "/dev/tty") (literal "/dev/dtracehelper"))',
        f"(allow file-write-data{boxkit.paths('literal', logs)})",  # add to them, not put something else in their place
        boxkit.fixed([*work, *more["write"]]),
        f"(deny file-write*{boxkit.paths('subpath', [RUN.resolve() / site.name])} (with no-report))",  # PHP-FPM wants to remove its socket when it stops
        f"(deny file-write*{boxkit.paths('subpath', [own / '.git'])} {soft})",  # git runs outside the box and does what its config says
        f"({loose} file-read*{boxkit.paths('subpath', hidden)})",
        f"(allow file-read*{boxkit.paths('subpath', reads)}{boxkit.paths('literal', files)})",
        f"(deny file-read*{boxkit.paths('subpath', [*(home / x for x in QUIET_PLACES), SNMP])} (with no-report))",
        f"(deny network-inbound network-bind {soft})",
        f"(deny network-outbound{boxkit.paths('subpath', ['/private/tmp', '/private/var/run', '/opt/homebrew/var'])} {soft})",
        f'({loose} network-outbound (remote ip "localhost:*"))',
        f'(allow network-outbound (literal "{LOOKUP}"))',
        *([f"(allow network-outbound{to(reach)}{boxkit.paths('literal', site.sockets)})"] if reach or site.sockets else []),
        *([f"(allow network-bind network-inbound{at(listen)})"] if listen else []),
        f"(allow network-outbound network-inbound network-bind{boxkit.paths('subpath', work)})",  # sockets of its own. The one that nginx uses is made outside
        # From here on nothing can be allowed, also not during a trial. The box itself is in the folder of the panel.
        f"(deny file-read* file-write* (require-all (require-any{boxkit.paths('subpath', never())} {ANY_BACKUP}) (require-not (require-any{boxkit.paths('subpath', [box])}{boxkit.paths('literal', site.scripts)}))) {hard})",
        f"(deny file-read* file-write* (require-all{boxkit.paths('subpath', [box])} (require-not (require-any{boxkit.paths('subpath', work[1:])}{boxkit.paths('literal', files)}))) {hard})",
        f"(deny file-read*{boxkit.paths('literal', [own / '.git/config'])} {hard})",  # its address can hold a token
        f"(allow file-read-metadata{boxkit.paths('literal', asked)})",
        f"(deny network-outbound{to(PANEL_PORTS)} {hard})",
        f"(deny network-bind network-inbound{at(PANEL_PORTS)} {hard})",
        f"(deny mach-lookup{boxkit.names(KEYCHAIN)} {hard})",
    ]
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- the proof

# bash, because taskrun.sh needs it anyway. $0 is not used for the text to look for: bash puts it in front of each of its errors, and then every error would count
# as refused. "No such file" and a timeout are no proof.
PROBE = """want="$1"; shift
for t in "$@"; do
  p="${t#*:}"
  case "$t" in
    read:*) m=$( (exec 3<"$p") 2>&1 && echo TERBUKA) ;;
    write:*) m=$( (exec 3>"$p") 2>&1 && echo TERBUKA) ;;
    *) m=$( (exec 3<>"/dev/tcp/127.0.0.1/$p") 2>&1 && echo TERBUKA) ;;
  esac
  case "$m" in *TERBUKA*) echo TERBUKA ;; *"$want"*) echo DITOLAK ;; *) echo LAIN ;; esac
done"""


def bait_folder():
    """In the home folder, and in no folder that is closed for another reason: what is refused here, is refused by the ordinary rules. allow() lets nobody open it."""
    return core.HOME / "Library/Caches/macpanel-bait"


def prove(site, rules, trial=False):
    """Try under these rules what they must refuse and what they must allow, and raise Unproven unless macOS does exactly that. That macOS accepts a set of rules
    says nothing: a rule that a new version of macOS no longer knows can be accepted and do nothing."""
    box = rec.state(site.name)
    word = secrets.token_hex(4)
    mine, private, secret, there = box / "tmp/.mine", bait_folder() / word, rec.DIR / f".bait-{word}", bait_folder() / f"{word}.new"
    try:
        with socket.socket() as here:
            here.bind(("127.0.0.1", 0))
            here.listen(1)
            bait_folder().mkdir(parents=True, exist_ok=True)
            for f in (mine, private, secret):
                boxkit.own_file(f, empty=True)
            closed = [f"read:{secret}", f"write:{there}", f"port:{PANEL_PORTS[1]}", *([] if trial else [f"read:{private}", f"port:{here.getsockname()[1]}"])]
            ask = [*((x, "DITOLAK") for x in closed), (f"read:{mine}", "TERBUKA"), (f"write:{mine}", "TERBUKA")]
            told = rules.replace(f"{SOFT}:", f"{PROOF}:").replace(f"{HARD}:", f"{PROOF}:")  # nobody has to read about this in the list of what was refused
            cmd = [SANDBOX, "-p", told, "/bin/bash", "-c", PROBE, "uji", REFUSED, *(x for x, _ in ask)]
            r = subprocess.run(cmd, env={"LC_ALL": "C", "PATH": "/usr/bin:/bin"}, cwd="/", stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=PROBE_SECS)
            got = r.stdout.split()
            if r.returncode or got != [want for _, want in ask] or there.exists():
                raise Unproven("isolasi situs ini tidak terbukti bekerja di macOS ini, jadi situsnya tidak dijalankan")
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Unproven(f"isolasi situs ini tidak bisa diuji ({type(e).__name__}), jadi situsnya tidak dijalankan") from e
    finally:
        for f in (mine, private, secret, there):
            f.unlink(missing_ok=True)


# ---------------------------------------------------------------- who is in it


def members(name):
    """The processes that run in the box of this site, also those that left their parent. macOS answers this for every process, and it cannot be undone from inside:
    they may read the temporary folder of this site, and not the folder above it."""
    box = rec.state(name).resolve()
    if not (box / "tmp").is_dir():
        return []
    try:
        ask = boxkit.asker()
    except (OSError, AttributeError) as e:
        raise Unproven("proses situs ini tidak bisa diperiksa") from e
    return [p for p in boxkit.pids() if boxkit.in_a_box(ask, p) and boxkit.may_read(ask, p, box / "tmp") and not boxkit.may_read(ask, p, box.parent)]


# ---------------------------------------------------------------- the environment


def environment(name, given=()):
    """What a program of the site gets: its own home and temporary folder in place of those of the owner."""
    box = rec.state(name).resolve()
    return {**dict(given), "HOME": str(box / "home"), "TMPDIR": str(box / "tmp"), "MACPANEL_SITE": name}


def boxed(rules, argv):
    return [SANDBOX, "-p", rules, *map(os.fspath, argv)]
