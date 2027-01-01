"""The program that looks at the contents of forms (`panel inspect`): its closed box, its LaunchAgent, and whether it answers.

It takes apart what strangers send, so it runs apart from the panel and can do next to nothing: read itself and its settings, add to its log, and answer at the sockets in
its own folder. No network, no home folder, no Keychain, no other program. launchd starts `macpanel waf body _serve`, which proves that the box holds and only then
becomes the program; when it does not hold, nothing starts.

It runs only while an open public address uses it: for its forms, or for the passes of visitors while the site is under attack (attackset.py). New settings reach it by
SIGHUP, so that no request goes by unseen. nginx lets everything pass while it is away (formset.py), so nothing here may keep a site from opening.
"""

import contextlib
import fcntl
import functools
import hashlib
import http.client
import json
import os
import plistlib
import re
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path

from labcli import boxkit, core, formset, isolatebox, launchd
from labcli.boxkit import REFUSED, SANDBOX, Unproven
from labcli.core import HOME, OPS, UID, sh, tail_file

LABEL = "com.macminiops.inspect"
AGENTS = HOME / "Library/LaunchAgents"
DIR = OPS / "inspect"  # its settings
LOG = Path("/opt/homebrew/var/log/nginx/macpanel-forms.log")  # what was found, next to the log of the visits; read by `macpanel waf body found`
OUTPUT = HOME / "Library/Logs/macminiops-inspect.log"
START_S, LOAD_S, REFUSED_S, ANSWER_S = 15, 5, 1, 2
PROBE_S = 10
WHY = {
    "missing": "program panel di Mac ini belum bisa memeriksanya. Perbarui MacPanel",
    "stopped": "programnya tidak berjalan",
    "stuck": "programnya tidak menjawab",
    "config": "programnya menolak pengaturannya",
}


def lc(*a):
    return sh(["/bin/launchctl", *a])


def target():
    return f"gui/{UID}/{LABEL}"


def plist():
    return AGENTS / f"{LABEL}.plist"


def config():
    return DIR / "config.json"


@functools.cache
def _knows(path, changed):
    """Whether this panel has the program. An older one takes `inspect` for a word that it does not know, and has no such options."""
    try:
        r = subprocess.run([path, "inspect", "-h"], stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return all(re.search(rf"^\s*--?{x}\b", r.stdout + r.stderr, re.M) for x in ("config", "log", "run"))


def supported():
    p = launchd.panel_bin()
    try:
        return _knows(str(p), p.stat().st_mtime_ns)
    except OSError:
        return False


# ---------------------------------------------------------------- the box


def profile(panel, trial=False):
    """The rules as macOS reads them: everything is closed, except what is named here and what macOS itself needs to start any program (system.sb). trial: with the shell that
    prove() uses."""
    one = lambda *p: boxkit.paths("literal", p)
    run = boxkit.paths("subpath", [formset.RUN.resolve()])
    shell = f"(allow process-fork) (allow process-exec file-read*{one('/bin/bash')})" if trial else "(deny process-fork)"
    out = [
        "(version 1)",
        "(deny default)",
        '(import "system.sb")',
        f"(deny mach-lookup) (allow mach-lookup{boxkit.names([boxkit.NAMES])})",
        "(deny mach-register)",
        "(allow signal (target same-sandbox))",
        f"(allow process-exec{one(panel)})",
        shell,
        f"(allow file-read*{one(panel, config().resolve())})",
        f"(allow file-read* file-write-data{one(LOG.resolve())})",  # to add to it, not to put something else in its place
        f"(allow file-read* file-write*{run})",
        boxkit.fixed([formset.RUN.resolve()]),
        f"(allow network-bind network-inbound{run})",
    ]
    return "\n".join(out) + "\n"


# As in isolatebox.py: "No such file" and a timeout are no proof.
PROBE = """want="$1"; shift
for t in "$@"; do
  p="${t#*:}"
  case "$t" in
    read:*) m=$( (exec 3<"$p") 2>&1 && echo TERBUKA) ;;
    write:*) m=$( (exec 3>>"$p") 2>&1 && echo TERBUKA) ;;
    run:*) m=$( ("$p") 2>&1 && echo TERBUKA) ;;
    *) m=$( (exec 3<>"/dev/tcp/127.0.0.1/$p") 2>&1 && echo TERBUKA) ;;
  esac
  case "$m" in *TERBUKA*) echo TERBUKA ;; *"$want"*) echo DITOLAK ;; *) echo LAIN ;; esac
done"""


def prove(rules):
    """Try under these rules what they must refuse and what they must allow, and raise Unproven unless macOS does exactly that."""
    word = secrets.token_hex(4)
    bait = isolatebox.bait_folder()
    private, there, panel, mine = bait / word, bait / f"{word}.new", DIR / f".bait-{word}", formset.RUN / f".bait-{word}"
    try:
        with socket.socket() as here:
            here.bind(("127.0.0.1", 0))
            here.listen(1)
            bait.mkdir(parents=True, exist_ok=True)
            for f in (private, panel):
                boxkit.own_file(f, empty=True)
            closed = [f"read:{private}", f"read:{panel}", f"write:{there}", f"port:{here.getsockname()[1]}", "run:/usr/bin/true"]
            ask = [*((x, "DITOLAK") for x in closed), *((x, "TERBUKA") for x in (f"read:{config()}", f"write:{LOG}", f"write:{mine}"))]
            cmd = [SANDBOX, "-p", rules, "/bin/bash", "-c", PROBE, "uji", REFUSED, *(x for x, _ in ask)]
            r = subprocess.run(cmd, env={"LC_ALL": "C", "PATH": "/usr/bin:/bin"}, cwd="/", stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=PROBE_S)
            if r.returncode or r.stdout.split() != [want for _, want in ask] or there.exists():
                raise Unproven("kurungannya tidak terbukti bekerja di macOS ini")
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Unproven(f"kurungannya tidak bisa diuji ({type(e).__name__})") from e
    finally:
        for f in (private, there, panel, mine):
            f.unlink(missing_ok=True)


def places():
    """The files and folders that the box names, as real ones of this account only."""
    for d in (DIR, formset.RUN):
        boxkit.own_folder(d)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    boxkit.own_file(LOG)


def serve():
    """Become the program, in its box. Returns an exit code only when it did not: launchd tries again later, except after 0."""
    try:
        if not config().exists():
            return 0
        if not supported():
            raise Unproven(WHY["missing"])
        places()
        panel = launchd.panel_bin().resolve()
        prove(profile(panel, trial=True))
        rules = profile(panel)
    except (Unproven, OSError) as e:
        print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} tidak dijalankan: {e}", flush=True)
        return 75
    argv = [SANDBOX, "-p", rules, str(panel), "inspect", "--config", str(config().resolve()), "--log", str(LOG.resolve()), "--run", str(formset.RUN.resolve())]
    sys.stdout.flush()
    os.chdir("/")
    os.execve(SANDBOX, argv, {"HOME": "/var/empty", "PATH": "/usr/bin:/bin", **{k: x for k, x in os.environ.items() if k in ("LANG", "TZ")}})


# ---------------------------------------------------------------- whether it answers


def ask(sock="status.sock", **headers):
    """What the program says about itself, or at another of its sockets. OSError: TimeoutError when it hangs, another one when nobody is there."""
    c = http.client.HTTPConnection("localhost")
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(ANSWER_S)
        s.connect(str(formset.RUN / sock))
        c.sock = s
        try:
            c.request("GET", "/", headers=headers)
            d = json.loads(c.getresponse().read(1 << 16))
        except (ValueError, http.client.HTTPException) as e:
            raise OSError(type(e).__name__) from e
    if not isinstance(d, dict):
        raise OSError("bentuk")
    return d


def signs(name):
    """Whether visitors of this site under attack get a question, and with that a pass."""
    try:
        return bool(ask("pass.sock", **{"X-Mp-Site": name, "X-Mp-Ip": "127.0.0.1"}).get("c"))
    except OSError:
        return False


def look():
    """(what it says or {}, why it does not do its work: "", stopped, stuck or config)."""
    try:
        d = ask()
    except TimeoutError:
        return {}, "stuck"
    except OSError:
        return {}, "stopped"
    return d, "config" if d.get("error") else ""


def reason(why):
    """The same for people: what the program said when it did not start is better than that it does not run."""
    if why == "stopped" and OUTPUT.exists():
        last = (tail_file(OUTPUT, 1) or "").strip()
        if "tidak dijalankan: " in last:
            return last.split("tidak dijalankan: ", 1)[1][:300]
    return WHY.get(why, why)


# ---------------------------------------------------------------- start and stop


@contextlib.contextmanager
def alone():
    boxkit.own_folder(DIR)
    with (DIR / ".lock").open("w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


# After going back to a version of MacPanel that does not know the command, launchd would try it every ten seconds. `exec`: what launchd signals is the program itself.
START = '"$0" waf body -h >/dev/null 2>&1 || exit 0; exec "$0" waf body _serve'


def agent():
    env = {"PATH": core.ENV["PATH"], "HOME": str(HOME), "MACPANEL_HOME": str(core.ROOT)}
    return dict(
        Label=LABEL,
        ProgramArguments=["/bin/bash", "-c", START, core.LABBIN],
        EnvironmentVariables=env,
        StandardOutPath=str(OUTPUT),
        StandardErrorPath=str(OUTPUT),
        RunAtLoad=True,
        KeepAlive={"SuccessfulExit": False},
        ThrottleInterval=10,
        ExitTimeOut=5,
        ProcessType="Interactive",  # visitors wait for it
    )


def write(path, data, mode):
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.unlink(missing_ok=True)
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode), "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)


def until(secs, sha):
    """Wait until the program goes by these settings. "" or why not."""
    begun = time.monotonic()
    while True:
        d, why = look()
        if not why and d.get("config") == sha:
            return ""
        if time.monotonic() - begun > (REFUSED_S if why == "config" else secs):  # an error can still be about the settings before these
            return why or "config"
        time.sleep(0.1)


def start(sha):
    places()
    AGENTS.mkdir(parents=True, exist_ok=True)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    write(plist(), plistlib.dumps(agent()), 0o644)
    r = launchd.reload_job(lc, f"gui/{UID}", LABEL, plist())
    return f"launchctl: {(r.stderr or r.stdout).strip()[-200:] or r.returncode}" if r.returncode else until(START_S, sha)


def stop():
    if plist().exists() or config().exists():
        plist().unlink(missing_ok=True)  # first: whatever happens to the job, launchd does not start it again after a restart of the Mac
        config().unlink(missing_ok=True)
        lc("bootout", target())
        launchd.wait_gone(lc, target())


def older(d):
    """It started before the panel on this Mac was replaced by an update."""
    try:
        return type(d.get("started")) is int and d["started"] < int(launchd.panel_bin().stat().st_ctime)
    except OSError:
        return False


def follow(sites, again=False, passes=None):
    """Bring the program in line with {site: {"profile", "allow"}} of the open addresses, and passes: {site: {"key", "since"}} of those under attack. "" or why it does not
    look at them, in words. again: start it anew when it does not answer; without that a program that fails is left to the panel, which looks at it every few seconds."""
    if not sites and not passes:
        stop()
        return ""
    if not supported():
        stop()
        return WHY["missing"]
    # Without passes the same text as in 1.16, so that an update does not change the settings of everybody.
    text = json.dumps({"v": 1, "limit": formset.LIMIT, "sites": sites, **({"pass": passes} if passes else {})}, indent=1, sort_keys=True).encode()
    sha = hashlib.sha256(text).hexdigest()
    try:
        with alone():
            new = not config().exists() or config().read_bytes() != text
            if new:
                write(config(), text, 0o600)
            loaded = plist().exists() and not lc("print", target()).returncode
            d, why = look() if loaded else ({}, "stopped")
            if not loaded or older(d) or (again and why):
                why = start(sha)
            elif d and (why or d.get("config") != sha):
                lc("kill", "SIGHUP", target())
                why = until(LOAD_S, sha)
    except (OSError, Unproven) as e:
        return str(e)
    if why == "config" and passes:  # a program of 1.16 refuses all its settings because of them, and the forms must not go by unseen for that
        follow(sites)
    return reason(why) if why else ""
