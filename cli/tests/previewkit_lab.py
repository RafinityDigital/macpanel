"""`macpanel` for the tests of the test copies (see previewkit.py): the REAL commands in a fake HOME and MACPANEL_HOME, with the REAL sandbox-exec, git, and
PHP-FPM. launchctl, nginx, mkcert and brew are stand-ins, and the databases are servers that the test started itself.

Not inside a sandbox of its own, like sitebox: macOS does not allow a box in a box. What this may reach is limited by the paths below instead.
"""

import contextlib
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
KIT = Path(os.environ["PREVIEW_KIT"])
assert os.environ["HOME"].startswith(str(KIT)) and os.environ["MACPANEL_HOME"].startswith(str(KIT)), "only in a fake home"
OPT = json.loads((KIT / "options.json").read_text())


def note(line):
    with open(KIT / "calls", "a") as f:
        f.write(line + "\n")


args = sys.argv[1:]
note("macpanel " + " ".join(args))

from labcli import core  # noqa: E402

core.BREW = core.MISE = str(KIT / "brew/bin/no-brew")
if OPT.get("mise"):
    core.MISE = "/opt/homebrew/bin/mise"

from labcli import appsetup, cli, dbcore, deployrun, gitrepo, isolate, isolatebox, nginx, pgdoor, phpenv, previewbox, previewenv, previewrec, projects, public, worker  # noqa: E402

previewbox.RUN = KIT / "r"
isolatebox.RUN, isolatebox.SHARED = KIT / "s", KIT / "r"
isolate.APP_SECS = 6
nginx.serving = set  # the nginx of this Mac never sees these sites
nginx.CERTS = KIT / "brew/etc/nginx/certs"
gitrepo.PROTOCOLS = "https:ssh:file"
for eng, port in OPT.get("ports", {}).items():
    if eng in dbcore.ENG:
        dbcore.ENG[eng]["port"] = port
    else:
        previewbox.PG_PORT = pgdoor.PORT = port
    previewenv.PORTS[eng] = port
if OPT.get("probe_ok"):  # as if macOS did not hold the box
    previewbox.REFUSED = "TIDAK PERNAH"

if OPT.get("hour"):  # a shorter hour
    previewrec.NET["1h"] = OPT["hour"]

projects.PORTS = range(OPT["apps_from"], 4000)  # tests that run at the same time do not see each other's locks: those are in the fake home
JOBS = KIT / "jobs"
CLIENTS = ("mysql", "mysqldump", "mariadb", "mariadb-dump", "psql", "pg_dump", "pg_dumpall", "pg_restore")


class Popen(subprocess.Popen):
    """No database program may go anywhere but to the server of this test: the default ports are those of the real databases of this Mac."""

    def __init__(self, cmd, *a, **kw):
        exe = os.path.basename(str(cmd[0])) if isinstance(cmd, (list, tuple)) else ""
        if exe in CLIENTS and "--version" not in cmd:
            pg = exe.startswith(("psql", "pg_"))
            port = (kw.get("env") or os.environ).get("PGPORT") if pg else next((x[2:] for x in map(str, cmd) if x.startswith("-P")), "")
            if port not in {str(p) for p in OPT["ports"].values()} or port in ("3306", "3307", "5432") or (pg and "-p" in cmd):
                raise AssertionError(f"{exe} would go to a real database")
        super().__init__(cmd, *a, **kw)


subprocess.Popen = Popen


def end(pid, how):
    with contextlib.suppress(ProcessLookupError):  # a schedule that is done
        os.kill(pid, how)


def launchctl(*a):
    """launchd with its state in files. A job is a small loop that starts the program again unless it ended with 0, as KeepAlive does."""
    import plistlib

    note("launchctl " + " ".join(a))
    JOBS.mkdir(exist_ok=True)
    done = lambda rc, out="": subprocess.CompletedProcess(a, rc, out, "" if rc == 0 else "tidak ada")
    name = os.path.basename(a[-1])
    f = JOBS / (name[:-6] if name.endswith(".plist") else name)
    if a[0] == "bootstrap":
        if f.exists() or (KIT / "launchctl-fail").exists():
            return done(5)
        d = plistlib.loads(Path(a[-1]).read_bytes())
        env = {**d["EnvironmentVariables"], "PREVIEW_KIT": str(KIT)}
        loop = 'while :; do "$@"; [ $? = 0 ] && exit; sleep 0.3; done'
        with open(d["StandardOutPath"], "a") as out:
            p = subprocess.Popen(
                ["/bin/bash", "-c", loop, "job", *d["ProgramArguments"]], env=env, cwd=d.get("WorkingDirectory"), stdin=subprocess.DEVNULL, stdout=out, stderr=out, start_new_session=True
            )
        f.write_text(str(p.pid))
        return done(0)
    if not f.exists():
        return done(113)
    pid = int(f.read_text())
    if a[0] == "print":  # the process of launchd is the program itself, not the loop around it
        only = real_run(["/usr/bin/pgrep", "-P", str(pid)], capture_output=True, text=True).stdout.split()
        return done(0, f"state = running\nruns = 1\npid = {only[0]}\n" if only else "state = spawn scheduled\nruns = 1\n")
    if a[0] == "bootout":
        f.unlink()
    if a[0] in ("bootout", "kickstart"):
        only = subprocess.run(["/usr/bin/pgrep", "-P", str(pid)], capture_output=True, text=True).stdout.split()
        if a[0] == "bootout":
            end(pid, signal.SIGKILL)
        for x in only:
            end(int(x), signal.SIGTERM)
        time.sleep(0.2)
    return done(0, "state = running\n")


worker.lc = launchctl
real_run = subprocess.run


def run(cmd, *a, **kw):
    exe = str(cmd[0])
    if os.path.basename(exe) in ("launchctl", "brew", "sudo", "curl", "open", "networksetup", "no-brew") or exe == "/opt/homebrew/bin/nginx":
        note("DIBLOKIR " + " ".join(map(str, cmd)))
        return subprocess.CompletedProcess(cmd, 1, "", "diblokir di tes")
    return real_run(cmd, *a, **kw)


subprocess.run = run


def answers(site):
    """What the site says, asked in its box: the real nginx of this Mac must not be asked."""
    from labcli import previewrec
    from previewkit import ask

    if (KIT / "answer").exists():
        return int((KIT / "answer").read_text())
    c = previewrec.get(site)
    conf = core.SITES / f"{site}.conf"
    if c is None and conf.exists() and "proxy_pass" in conf.read_text():  # an app that is no copy
        return appsetup.ask(projects.port_of_site(site), f"{site}.lab") or 502
    if not conf.exists():
        return 0
    seen = KIT / "asked" / f"{site}-{conf.stat().st_ino}"
    seen.parent.mkdir(exist_ok=True)
    with open(seen, "a") as f:  # right after a reload the old workers of nginx still answer, and they do not know a new name
        f.write(".")
    if seen.stat().st_size < 3:
        return 0
    try:
        return ask(previewbox.RUN / site, previewrec.folder(site) / c["root"], c)[0]
    except OSError:
        return 502


deployrun.answers = answers
deployrun.PAUSE = 0.2
public.reload_nginx = lambda: ""
phpenv.sock = lambda v: KIT / f"r/php-fpm-dev-{v}.sock"


def cut(where, how):
    """Stop at a chosen function: before or after it, with an error, SIGTERM, or SIGKILL."""
    mod, _, fn = where.partition(".")
    fn, _, when = fn.partition(":")
    m = sys.modules["labcli." + mod]
    real = getattr(m, fn)

    def hit():
        note(f"CUT {where} {how}")
        (KIT / "cut").unlink(missing_ok=True)
        if how == "error":
            core.die("gagal sengaja")
        os.kill(os.getpid(), signal.SIGKILL if how == "kill" else signal.SIGTERM)
        time.sleep(5)

    def fake(*a, **kw):
        if not (KIT / "cut").exists():  # only once: what cleans up has to be able to use it
            return real(*a, **kw)
        if when == "after":
            out = real(*a, **kw)
            hit()
            return out
        return hit()

    setattr(m, fn, fake)


if (KIT / "cut").exists() and args[:2] != ["preview", "_serve"]:
    from labcli import preview  # noqa: F401 - loads everything that can be cut

    where, how = (KIT / "cut").read_text().split()
    if "labcli." + where.split(".")[0] in sys.modules:
        cut(where, how)

if args[:1] == ["preview"]:
    from labcli import preview

    preview.LOG_DIR = KIT / "log"
    preview.LOG_DIR.mkdir(exist_ok=True)

sys.argv = ["macpanel", *args]
cli.main()
