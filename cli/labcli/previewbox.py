"""The closed box of a test copy: its app runs in a process of its own that macOS keeps off the internet and out of every other folder.

launchd starts `macpanel preview _serve <copy>` (serve). That reads the record, proves that the box holds, and only then becomes the PHP-FPM or the app of the copy.
Whatever cannot be read or proven ends it, so that a copy is rather not served than served in an open box. Commands that run the code of the project go
through boxed().

What macOS cannot do here: limit an address (only ports), and refuse that an app listens on all networks (listens_outside looks afterwards).
"""

import contextlib
import ctypes
import json
import os
import re
import shlex
import shutil
import signal
import socket
import stat
import subprocess
import sys
import time
from pathlib import Path

from labcli import appenv, core, dbcore, detect, launchd, phpenv, worker
from labcli import previewrec as rec
from labcli.core import MISE, UID, sh, tail_file

SANDBOX = "/usr/bin/sandbox-exec"
RUN = Path("/opt/homebrew/var/run/macpanel-preview")  # its own folder per copy. A socket path has room for 104 bytes; the longest one here needs 91
KIND = "preview"  # of the LaunchAgent: com.lab.preview.<copy>
APPS = ("go", "python", "next", "node")
PG_PORT = 5432
PROBE_SECS = 10
PHP_SECS, APP_SECS = 20, 60
KEEP_LOG = 200_000
PHP_LOGS = ("fpm.log", "php.log")
RULES = 2  # of profile() and of how the app starts. A copy that runs under an older number is started again after an update of MacPanel (preview.renew)

# Asking one of these to do something is a way out of the box: they do the work in another process, or hand over email. Most of them already fail without the
# services of macOS; this makes it certain.
HELPERS = ("/bin/launchctl", "/usr/bin/osascript", "/usr/bin/open", "/usr/sbin/sendmail", "/usr/sbin/postdrop", "/usr/bin/mail", "/usr/bin/security", "/usr/bin/shortcuts")
# Who a user is. Without it Node fails in os.userInfo(); it does not look up hosts.
NAMES = "com.apple.system.opendirectoryd.libinfo"
# Only while the owner has opened the outgoing connections: finding addresses and checking certificates.
LOOKUP = "/private/var/run/mDNSResponder"
TRUST = ("com.apple.trustd", "com.apple.trustd.agent", "com.apple.SystemConfiguration.configd", "com.apple.SystemConfiguration.DNSConfiguration")


class Unproven(Exception):
    """The box could not be shown to hold. The copy must not run."""


def label(name):
    return worker.label(KIND, name)


def plist(name):
    return worker.plist_path(KIND, name)


def sock(name, v):
    """The name of the file is that of the shared PHP, so that everything that reads the PHP version out of a site config still can."""
    return RUN / name / f"php-fpm-dev-{v}.sock"


def log(name):
    return rec.state(name) / "log/serve.log"


def port_of(engine):
    return PG_PORT if engine == "pgsql" else dbcore.ENG[engine]["port"] if engine in dbcore.ENG else 0


def db_port(c):
    """The only port outside the box that a copy may reach: that of the engine of its own database. 0 without one."""
    return port_of(c.get("engine")) if c.get("db") else 0


# ---------------------------------------------------------------- the rules


def _q(p):
    s = str(p)
    if not s.isprintable():
        raise Unproven("nama folder memuat karakter yang tidak bisa dipakai")
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _paths(kind, paths):
    return "".join(f" ({kind} {_q(p)})" for p in dict.fromkeys(map(str, paths)))


def _fixed(folders):
    """What is in these folders may change, but not the folders themselves: nginx, launchd and MacPanel find them by their path, and would follow a link."""
    return f"(deny file-write-create file-write-unlink{_paths('literal', folders)})"


def profile(name, c, opened=False):
    """The rules as macOS reads them; the last one that matches counts."""
    own, box = rec.folder(name).resolve(), rec.state(name).resolve()
    home, root = core.HOME.resolve(), core.ROOT.resolve()
    tools = [(home / x).resolve() for x in (".local/share/mise/installs", ".local/share/uv/python")]  # the runtimes: programs, no settings
    hidden = (home, root, "/Users", "/Volumes", "/private/tmp", "/private/var/folders", "/opt/homebrew/var", "/opt/homebrew/etc/nginx", RUN.resolve())
    work, logs = (own, box / "tmp", box / "home"), [box / "log" / x for x in PHP_LOGS]
    above = [p for d in (*work, *tools, *logs) for p in d.parents] + [box / "log/serve.log"]  # Node ends at once when it may not ask what its output is
    port, db = int(c.get("port") or 0), db_port(c)
    out = [
        "(version 1)",
        "(allow default)",
        "(deny network*)",
        "(deny mach-lookup)",
        f'(allow mach-lookup (global-name "{NAMES}"))',
        "(deny mach-register) (deny mach-priv*) (deny job-creation) (deny appleevent-send)",
        "(deny signal) (allow signal (target same-sandbox))",
        "(deny process-info*) (allow process-info* (target same-sandbox))",
        f"(deny process-exec{_paths('literal', HELPERS)})",
        "(deny file-write*)",
        f'(allow file-write*{_paths("subpath", work)} (literal "/dev/null") (literal "/dev/tty") (literal "/dev/dtracehelper"))',
        f"(allow file-write-data{_paths('literal', logs)})",  # add to them, not put something else in their place
        _fixed(work),
        f"(deny file-write*{_paths('subpath', [own / '.git'])})",  # git runs outside the box and does what its config says
        f"(deny file-read*{_paths('subpath', hidden)})",
        f"(allow file-read-metadata{_paths('literal', above)})",
        f"(allow file-read*{_paths('subpath', (*work, *tools))}{_paths('literal', [box / 'fpm.conf', *logs])})",
        f"(deny file-read*{_paths('literal', [own / '.git/config'])})",  # its address can hold a token
        f"(allow network*{_paths('subpath', work)})",  # sockets of its own. The one that nginx uses is made outside (door)
    ]
    if db:
        out.append(f'(allow network-outbound (remote ip "localhost:{db}"))')
    if port:
        out.append(f'(allow network-outbound (remote ip "localhost:{port}")) (allow network-bind network-inbound (local ip "localhost:{port}"))')
    if opened:
        out += [
            '(allow network-outbound (remote ip "*:443")) (deny network-outbound (remote ip "localhost:443"))',  # not the other sites of this Mac
            f'(allow network-outbound (literal "{LOOKUP}"))',
            "(allow mach-lookup" + "".join(f' (global-name "{x}")' for x in TRUST) + ")",
            f"(allow file-read*{_paths('literal', [box / 'open'])})",  # members() tells an open box by this
        ]
    return "\n".join(out) + "\n"


# What a package manager and a build keep outside the project
CACHES = ("Library/Caches", "Library/pnpm", ".local/share/pnpm", ".local/state", ".cache", ".npm", ".composer", "go/pkg")
PNPM_LOCKS = f"/private/tmp/pnpm-store-operation-locks-{UID}"  # pnpm does not look at TMPDIR for these
KEYS = (".ssh", "Library/Keychains")  # never for the code of a branch, not even to fetch a private package
NOT_FOR_BUILDS = (22, 80, 443, 3306, 3307, 5432, 6379)  # on this Mac: the other sites, their databases and their cache


def download_profile(name, c):
    """For what has to reach the internet: installing packages and building. That runs code of the project too, so it can write to nothing but the folder of
    the copy and the caches, and cannot read the other sites or the passwords that MacPanel keeps."""
    own, tmp, home, root = rec.folder(name).resolve(), rec.state(name).resolve() / "tmp", core.HOME.resolve(), core.ROOT.resolve()
    closed = [p for p in dict.fromkeys((*NOT_FOR_BUILDS, *(port_of(e) for e in dbcore.ENGINES))) if p != db_port(c)]
    out = [
        "(version 1)",
        "(allow default)",
        "(deny job-creation) (deny appleevent-send)",
        f"(deny process-exec{_paths('literal', HELPERS)})",
        "(deny signal) (allow signal (target same-sandbox))",
        "(deny file-write*)",
        f"(allow file-write*{_paths('subpath', [own, tmp, '/dev', *((home / x).resolve() for x in CACHES), PNPM_LOCKS])})",
        _fixed([own, tmp]),
        f"(deny file-write*{_paths('subpath', [own / '.git'])})",
        f"(deny file-read*{_paths('subpath', [root, home / '.config/macminiops'])})",
        f"(allow file-read-metadata{_paths('literal', [p for d in (own, tmp) for p in d.parents])})",
        f"(allow file-read*{_paths('subpath', [own, tmp])})",
        f"(deny file-read*{_paths('subpath', [(home / x).resolve() for x in KEYS])})",
        "(deny network-outbound" + "".join(f' (remote ip "localhost:{p}")' for p in closed) + f"{_paths('subpath', ['/private/tmp', '/opt/homebrew/var'])})",
        f"(allow network*{_paths('subpath', [own, tmp])})",
    ]
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- the proof

# bash, because taskrun.sh needs it anyway. 192.0.2.0/24 belongs to nobody, and in a box that holds not one packet leaves this Mac.
REFUSED = "Operation not permitted"
# $0 is not used for the text to look for: bash puts it in front of each of its errors, and then every error would count as refused.
PROBE = 'want="$1"; shift; for t in "$@"; do m=$( (exec 3<>"/dev/$t") 2>&1 && echo TERSAMBUNG); case "$m" in *TERSAMBUNG*) echo TEMBUS;; *"$want"*) echo DITOLAK;; *) echo LAIN;; esac; done'


def prove(rules, opened=False):
    """Try to get out under these rules, and raise Unproven unless macOS refuses every attempt itself. "No route" and a timeout are no proof."""
    with socket.socket() as here:
        here.bind(("127.0.0.1", 0))
        here.listen(1)
        out = [f"tcp/127.0.0.1/{here.getsockname()[1]}", "tcp/192.0.2.1/587", "udp/192.0.2.1/53", *([] if opened else ["tcp/192.0.2.1/443"])]
        cmd = [SANDBOX, "-p", rules, "/bin/bash", "-c", PROBE, "uji", REFUSED, *out]
        try:
            r = subprocess.run(cmd, env={"LC_ALL": "C", "PATH": "/usr/bin:/bin"}, cwd="/", stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=PROBE_SECS)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise Unproven(f"uji sambungan keluar tidak selesai ({type(e).__name__})") from e
    if r.returncode or r.stdout.split() != ["DITOLAK"] * len(out):
        raise Unproven("sambungan keluar salinan ini tidak terbukti tertutup, jadi tidak dijalankan")


# ---------------------------------------------------------------- who is in the box

BY_PATH, QUIET = 1, 0x40000000


def _asker():
    f = ctypes.CDLL("/usr/lib/system/libsystem_sandbox.dylib").sandbox_check
    # A C function with a variable number of arguments, which Python before 3.10 calls the wrong way on this processor. The ninth argument is where such a
    # function looks for the first of them; on Intel it is the fourth.
    f.argtypes, f.restype = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, *[ctypes.c_char_p] * 6], ctypes.c_int
    return f


def _may_read(ask, pid, path):
    return ask(pid, b"file-read-data", BY_PATH | QUIET, *[os.fsencode(str(path))] * 6) == 0


def _pids():
    rows = [x.split() for x in sh(["/bin/ps", "-axo", "pid=,uid="]).stdout.splitlines()]
    return [int(p) for p, u in rows if u == str(UID)]


def members(name, only_open=False):
    """The processes that run in the box of this copy, also those that left their parent. macOS answers this for every process, and it cannot be undone from
    inside: they may read the folder of this copy, and not the one above it."""
    box = rec.state(name).resolve()
    if not (box / "tmp").is_dir():
        return []
    try:
        ask = _asker()
    except (OSError, AttributeError) as e:
        raise Unproven("proses salinan ini tidak bisa diperiksa") from e
    inside = lambda p: ask(p, None, 0, *[None] * 6) == 1 and _may_read(ask, p, box / "tmp") and not _may_read(ask, p, box.parent)
    return [p for p in _pids() if inside(p) and (not only_open or _may_read(ask, p, box / "open"))]


def end(name, only_open=False):
    """Kill what runs in the box. Raises Unproven when something is still there."""
    for _ in range(20):
        left = members(name, only_open)
        if not left:
            return
        for p in left:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.kill(p, signal.SIGKILL)
        time.sleep(0.1)
    raise Unproven("proses salinan ini tidak mau berhenti")


# ---------------------------------------------------------------- what runs in it


def folders(name):
    """What the box needs, as real folders and files. Until 1.14.0 the app of a copy could put a link in the place of some of them."""
    box = rec.state(name)
    inner = (box / "tmp", box / "home", box / "log", RUN / name)
    for d in (rec.DIR, box, RUN, *inner):
        if d in inner and os.path.lexists(d) and (d.is_symlink() or not d.is_dir()):
            d.unlink()
        d.mkdir(parents=True, exist_ok=True)
        d.chmod(0o700)
    for x in ("serve.log", *PHP_LOGS):
        own_file(box / "log" / x)
    (box / "open").touch(mode=0o600)
    return box


def own_file(f, empty=False):
    """f is a file of its own afterwards: not a link, and not another name of a file elsewhere."""
    if os.path.lexists(f):
        st = f.lstat()
        if stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and not empty:
            return
        shutil.rmtree(f) if stat.S_ISDIR(st.st_mode) else f.unlink()
    os.close(os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))


def door(name, v):
    """The socket where nginx finds the PHP of this copy. It is made here and handed over, so that what runs in the box cannot put another one in its place."""
    p = sock(name, v)
    p.unlink(missing_ok=True)
    s = socket.socket(socket.AF_UNIX)
    s.bind(str(p))
    p.chmod(0o600)
    s.listen(128)
    s.set_inheritable(True)
    return s


def environment(name, path=()):
    box = rec.state(name).resolve()
    e = {k: v for k, v in os.environ.items() if k in ("LANG", "LC_NUMERIC", "TZ", "USER", "LOGNAME")}
    return e | {"HOME": str(box / "home"), "TMPDIR": str(box / "tmp"), "PATH": ":".join([*path, "/opt/homebrew/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin"]), "MACPANEL_PREVIEW": name}


def php_flags(name):
    """OPcache and sessions want a folder that they can write to; mail() must not find a program."""
    tmp = rec.state(name).resolve() / "tmp"
    kv = {"opcache.lockfile_path": tmp, "sys_temp_dir": tmp, "upload_tmp_dir": tmp, "session.save_path": tmp, "soap.wsdl_cache_dir": tmp, "sendmail_path": "/usr/bin/false"}
    return [x for k, v in kv.items() for x in ("-d", f"{k}={v}")]


def write_pool(name, c):
    """The limits of the shared pool of this PHP version, which the owner may have changed, with fewer processes."""
    v, box, own = c["php"], rec.state(name).resolve(), rec.folder(name).resolve()
    try:
        tuned = re.findall(r"^php_(?:admin_)?(?:value|flag)\[(?!error_log\b)[\w.]+\]\s*=.*$", (phpenv.conf_dir(v) / "php-fpm.d/dev.conf").read_text(), re.M)
    except OSError:
        tuned = []
    lines = ["[global]", "daemonize = no", f"error_log = {box}/log/fpm.log", "[copy]", f"listen = {sock(name, v)}", "listen.mode = 0600", "pm = ondemand", "pm.max_children = 3"]
    lines += ["pm.process_idle_timeout = 30s", f"chdir = {own}", "security.limit_extensions = .php", *tuned, f"php_admin_value[error_log] = {box}/log/php.log", "php_admin_flag[log_errors] = on"]
    lines += [f"env[{k}] = {v}" for k, v in environment(name).items() if k in ("HOME", "TMPDIR", "PATH", "MACPANEL_PREVIEW")]
    f = rec.state(name) / "fpm.conf"
    f.write_text("\n".join(lines) + "\n")
    f.chmod(0o600)


def write_app(name, argv, env, dotenv=False):
    """How the app of a copy is started. It can hold settings, so nobody else may read it. dotenv: with the values of the .env of the copy, as its parent is."""
    f = rec.state(name) / "run.json"
    f.unlink(missing_ok=True)
    with os.fdopen(os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as fh:
        json.dump({"argv": argv, "env": env, "dotenv": dotenv}, fh)


def _where(tool):
    r = sh([MISE, "where", tool])
    if r.returncode or not r.stdout.strip():
        raise Unproven(f"{tool.split('@')[0]} belum terpasang; pasang di halaman Runtime")
    return f"{Path(r.stdout.strip()).resolve()}/bin"


def unwrapped(argv, own):
    """(command, folders for PATH) without mise and without `pnpm start`: both read settings in the home folder, and pnpm wants to download the version of itself
    that a project names. The start script of package.json then runs as they would run it."""
    path = [str(own / x) for x in (".venv/bin", "node_modules/.bin") if (own / x).is_dir()]
    if argv[:2] == [MISE, "exec"] and "--" in argv:
        at = argv.index("--")
        path += [_where(t) for t in argv[2:at]]
        argv = argv[at + 1 :]
    if argv and argv[0] in ("pnpm", "npm"):
        rest = argv[2:] if argv[1:2] == ["run"] else argv[1:]
        try:
            script = json.loads((own / "package.json").read_text())["scripts"][rest[0]]
        except (OSError, ValueError, KeyError, IndexError, TypeError) as e:
            raise Unproven("package.json tidak punya skrip start") from e
        extra = rest[2:] if rest[1:2] == ["--"] else rest[1:]
        argv = ["/bin/sh", "-c", " ".join([str(script), *map(shlex.quote, extra)])]
    return argv, path


def program(name, c):
    if c["kind"] not in APPS:
        fpm = str(phpenv.php_home(c["php"]) / "sbin/php-fpm")
        return [fpm, "-F", "-y", str(rec.state(name).resolve() / "fpm.conf"), *php_flags(name)], environment(name)
    try:
        d = json.loads((rec.state(name) / "run.json").read_text())
        argv, path = unwrapped(list(d["argv"]), rec.folder(name).resolve())
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise Unproven("cara menjalankan aplikasi ini tidak tercatat") from e
    mine = {**d["env"], **environment(name, path), "PORT": str(c["port"]), "HOST": "127.0.0.1", "HOSTNAME": "127.0.0.1"}
    return argv, {**appenv.parse(detect.read(rec.folder(name), ".env"), mine), **mine} if d.get("dotenv") else mine


def boxed(name, c, argv, **kw):
    """Run a command of the project in its closed box, whatever the owner has opened for the app itself. Returns the arguments for subprocess."""
    rules = profile(name, c)
    prove(rules)
    return dict(args=[SANDBOX, "-p", rules, *argv], cwd=str(rec.folder(name).resolve()), env=environment(name), stdin=subprocess.DEVNULL, **kw)


def downloading(name, c, argv, env):
    """(arguments, environment) for a command that has to reach the internet."""
    env = {k: v for k, v in env.items() if k != "SSH_AUTH_SOCK"}
    return [SANDBOX, "-p", download_profile(name, c), *argv], {**env, "TMPDIR": str(rec.state(name).resolve() / "tmp")}


# ---------------------------------------------------------------- the process that launchd starts


def _trim(f):
    with contextlib.suppress(OSError):
        if f.stat().st_size > KEEP_LOG:
            f.write_text(tail_file(f, 500, KEEP_LOG // 2) + "\n")


def serve(name):
    """Become the app of this copy, in its box. Returns an exit code only when it did not: launchd tries again later, except after 0."""
    try:
        c = rec.load()["copies"].get(name)
        if c is None or c.get("state") == "removing":
            return 0
        folders(name)
        for f in (log(name), *(log(name).with_name(x) for x in PHP_LOGS)):
            _trim(f)
        why = rec.not_ours(name, c)
        if why:
            raise Unproven(why)
        if c.get("dirty"):
            raise Unproven("pengaturan salinan ini belum selesai diganti; perbarui salinannya")
        end(name, only_open=True)  # left over from the time that it was open, whatever ended that
        left = rec.net_left(c)
        if not left and c.get("net_until"):
            rec.update(name, net_from=0, net_until=0)
        rules = profile(name, c, left != 0)
        prove(rules, left != 0)
        argv, env = program(name, c)
        fds = ()
        if c["kind"] not in APPS:
            fds = (door(name, c["php"]).detach(),)
            env = {**env, "FPM_SOCKETS": f"{sock(name, c['php'])}={fds[0]}"}  # how PHP-FPM hands its sockets to itself when it reloads
    except (Unproven, rec.Damaged, OSError, ValueError) as e:
        print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} tidak dijalankan: {e}", flush=True)
        return 75
    os.chdir(rec.folder(name))
    cmd = [SANDBOX, "-p", rules, *argv]
    if left > 0:
        return _until(name, cmd, env, left, fds)
    sys.stdout.flush()
    os.execve(SANDBOX, cmd, env)


def _still_open(name):
    try:
        return rec.net_left(rec.load()["copies"][name]) != 0
    except (rec.Damaged, KeyError):
        return False


def _until(name, cmd, env, left, fds=()):
    """Run the open box for as long as it may be open, then start over with the closed one. Both clocks count: the one on the wall goes on while the Mac sleeps,
    the other one cannot be put back."""
    last, told = time.monotonic() + left, []
    for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(s, lambda num, _: told.append(num))
    p = subprocess.Popen(cmd, env=env, pass_fds=fds)
    try:
        while p.poll() is None and not told and time.monotonic() < last and _still_open(name):
            with contextlib.suppress(subprocess.TimeoutExpired):
                p.wait(timeout=1)
    finally:
        p.terminate()
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
        end(name, only_open=True)
    return 75  # launchd starts it again, and serve() finds that the time is up


# ---------------------------------------------------------------- start and stop


def runs(c):
    """Whether this kind of copy has a process at all. nginx serves a static site by itself."""
    return c["kind"] != "static"


def _agent(name):
    env = {"PATH": core.ENV["PATH"], "HOME": str(core.HOME), "MACPANEL_HOME": str(core.ROOT)}
    return dict(
        Label=label(name),
        ProgramArguments=[core.LABBIN, "preview", "_serve", name],
        EnvironmentVariables=env,
        StandardOutPath=str(log(name)),
        StandardErrorPath=str(log(name)),
        RunAtLoad=True,
        KeepAlive={"SuccessfulExit": False},
        ThrottleInterval=5,
        ExitTimeOut=15,
        ProcessType="Background",
    )


def stop(name):
    """The app of this copy is gone when this returns; Unproven when that cannot be made certain. Its agent stays on the disk."""
    target = f"gui/{UID}/{label(name)}"
    r = worker.lc("bootout", target)
    if r.returncode and not launchd.wait_gone(worker.lc, target, tries=100):
        raise Unproven("macOS tidak mau menghentikan proses salinan ini")
    launchd.wait_gone(worker.lc, target, tries=100)
    end(name)
    shutil.rmtree(RUN / name, ignore_errors=True)


def forget(name):
    stop(name)
    plist(name).unlink(missing_ok=True)


def start(name):
    """(Re)start the app in its box and wait until it answers. Raises Unproven, with everything stopped, when it does not or when it is not in its box."""
    import plistlib

    c = rec.need(name)
    stop(name)
    if not runs(c):
        plist(name).unlink(missing_ok=True)
        return
    folders(name)
    if c["kind"] not in APPS:
        write_pool(name, c)
    own_file(log(name), empty=True)
    f = plist(name)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f".{f.name}.tmp")
    tmp.write_bytes(plistlib.dumps(_agent(name)))
    tmp.chmod(0o644)
    tmp.replace(f)
    try:
        r = launchd.bootstrap(worker.lc, f"gui/{UID}", f)
        if r.returncode:
            raise Unproven("launchctl: " + ((r.stderr or r.stdout).strip()[:200] or "tanpa pesan"))
        _ready(name, c)
        rec.update(name, rules=RULES)
    except BaseException:
        with contextlib.suppress(Unproven):
            forget(name)
        raise


def _ready(name, c):
    until = time.monotonic() + (APP_SECS if c["kind"] in APPS else PHP_SECS)
    while True:
        if _listens(name, c):
            break
        if time.monotonic() > until or "tidak dijalankan:" in log(name).read_text(errors="replace"):
            raise Unproven(_reason(name) or "aplikasi di salinan ini tidak menjawab")
        time.sleep(0.2)
    here = members(name)
    if not here:
        raise Unproven("aplikasi di salinan ini tidak terbukti tertutup, jadi dihentikan")
    if c["kind"] in APPS:
        why = listens_outside(c["port"], here)
        if why:
            raise Unproven(why)


def _reason(name):
    """Why it did not start, from its log. The app writes there too, so this can be anything; the panel masks secrets in the output of a job."""
    lines = [x.strip() for x in tail_file(log(name), 20).splitlines() if x.strip()] if log(name).exists() else []
    own = [x.split("tidak dijalankan: ", 1)[1] for x in lines if "tidak dijalankan: " in x]
    return (own or lines or [""])[-1][-300:]


ASK, ANSWER = bytes([1, 9, 0, 0, 0, 0, 0, 0]), bytes([1, 10])  # FCGI_GET_VALUES and the start of its result: PHP-FPM answers it without running a script


def _listens(name, c):
    """Whether the app itself answers. The socket of a PHP is there before its PHP is, so a connection alone says nothing."""
    try:
        if c["kind"] in APPS:
            socket.create_connection(("127.0.0.1", c["port"]), timeout=1).close()
            return True
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(1)
            s.connect(str(sock(name, c["php"])))
            s.sendall(ASK)
            return s.recv(8)[:2] == ANSWER
    except OSError:
        return False


def listens_outside(port, inside):
    """Why the port of an app may not stay open, or "". The box cannot keep an app from listening on all networks, where everybody at home could open the copy
    without the password and the access list that nginx asks for."""
    out = sh(["/usr/sbin/lsof", "-nP", f"-iTCP:{int(port)}", "-sTCP:LISTEN", "-Fpn"]).stdout.splitlines()
    pid, rows = 0, []
    for x in out:
        if x[:1] == "p":
            pid = int(x[1:])
        elif x[:1] == "n":
            rows.append((pid, x[1:].rsplit(":", 1)[0]))
    if not rows or any(p not in inside for p, _ in rows):
        return "port aplikasi di salinan ini dipakai program lain"
    if any(a not in ("127.0.0.1", "[::1]") for _, a in rows):
        return "aplikasi ini mendengar di semua jaringan, bukan hanya di Mac ini. Pakai alamat dari HOST (127.0.0.1) di kodenya"
    return ""


def restart_php(v):
    """After an update of PHP v, or a change of its settings: the copies on it start again. Each of them proves its box again."""
    try:
        copies = rec.load()["copies"]
    except rec.Damaged:  # then no copy starts either (serve); this is no reason to stop an update of PHP
        return
    for name, c in copies.items():
        if c.get("php") == v and c["kind"] not in APPS and plist(name).exists():
            with contextlib.suppress(OSError):
                write_pool(name, c)
            worker.lc("kickstart", "-k", f"gui/{UID}/{label(name)}")
