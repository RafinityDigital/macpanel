"""`macpanel` for the site sandbox (see sitebox.py): the REAL site modules (site, nginx, apache, deploy, composer, install, projects, php) run with every
/opt/homebrew path redirected to the fake prefix. Commands that touch launchd, databases, or the network are not run: they are recorded in $STUB/calls and
answered from files in $STUB.

Run as $MACPANEL_HOME/server/scripts/macpanel by sitebox.Box.lab() and by addsite.sh inside the sandbox.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
BREW, STUB, REAL = os.environ["SITEBOX_BREW"], Path(os.environ["STUB"]), "/opt/homebrew"
REAL_SLEEP = time.sleep  # the modules below get one that does nothing
BLOCKED = {"launchctl", "sudo", "security", "networksetup", "curl", "dig", "brew", "open", "osascript"}


def note(line):
    with open(STUB / "calls", "a") as f:
        f.write(line + "\n")


def flag(name):
    return (STUB / name).exists()


def swap(cmd):
    """argv[0] under /opt/homebrew -> the fake prefix; system tools that have a stub in $STUB/bin use that stub."""
    if not isinstance(cmd, (list, tuple)) or not cmd:
        return cmd
    exe = str(cmd[0])
    stub = STUB / "bin" / os.path.basename(exe)
    if exe.startswith(BREW + "/"):
        pass
    elif exe.startswith(REAL + "/"):
        exe = BREW + exe[len(REAL) :]
    elif stub.exists():
        exe = str(stub)
    elif os.path.basename(exe) in BLOCKED:
        return None
    return [exe, *cmd[1:]]


_run, _popen = subprocess.run, subprocess.Popen


def run(cmd, *a, **kw):
    real = swap(cmd)
    if real is None:
        note("DIBLOKIR " + " ".join(map(str, cmd)))
        txt = kw.get("text") or kw.get("universal_newlines") or kw.get("encoding")
        return subprocess.CompletedProcess(cmd, 1, "" if txt else b"", "diblokir di kotak pasir" if txt else b"diblokir di kotak pasir")
    return _run(real, *a, **kw)


class Popen(_popen):
    def __init__(self, cmd, *a, **kw):
        real = swap(cmd)
        if real is None:
            raise OSError("diblokir di kotak pasir: " + " ".join(map(str, cmd)))
        super().__init__(real, *a, **kw)


subprocess.run, subprocess.Popen = run, Popen

args = sys.argv[1:]
note("macpanel " + " ".join(args))


def fake_db(act, name, eng, file=""):
    """Fake databases in $STUB/db/<engine>/<name> with the REAL naming rules; the contents are text, to show whether the data was copied along."""
    from labcli.dbcore import check_name, die

    if act == "sizes":  # empty ones are absent, just like in information_schema
        print(json.dumps({e: {p.name: p.stat().st_size for p in (STUB / "db" / e).glob("*") if p.stat().st_size} for e in ("mariadb", "mysql", "pgsql")}))
        return
    check_name(name)
    d = STUB / "db" / eng / name
    if act == "create":
        if d.exists():
            die(f"database '{name}' sudah ada di {eng}")
        d.parent.mkdir(parents=True, exist_ok=True)
        d.write_text("")
        print(f"OK: {eng} database+user '{name}' dibuat")
        return
    if act in ("drop", "dump", "users", "creds", "restore") and not d.exists():
        die("database tidak ada")
    if act == "drop":
        if input().strip() != name:
            die("nama tidak cocok, dibatalkan")
        d.unlink()
    elif act == "creds":
        print(json.dumps(dict(DB_HOST="127.0.0.1", DB_PORT={"mariadb": "3306", "mysql": "3307", "pgsql": "5432"}[eng], DB_DATABASE=name, DB_USERNAME=name, DB_PASSWORD="sandi-" + name)))
    elif act == "dump":
        f = STUB.parent / "home/MacPanel/backup/db" / f"{name}-{eng}-20260101-000000.sql.gz"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(d.read_text())
        print("OK:", f, "(1 byte)")
    elif act == "restore":
        if not Path(file).name.startswith(f"{name}-{eng}-"):
            die("nama berkas harus milik database ini")
        d.write_text(Path(file).read_text())


# Commands that must not really run in a test: the answers come from files (out-<mod>-<act>), and they fail when fail-<mod>-<act> exists.
if args and args[0] in ("worker", "job", "db", "public", "service", "app", "sys", "backup", "docker", "redis") and not (args[0] == "public" and flag("public-real")):
    key = "-".join(args[:2])
    if flag("fail-" + key):
        print("macpanel: " + ((STUB / ("fail-" + key)).read_text().strip() or "gagal sengaja"), file=sys.stderr)
        sys.exit(1)
    if flag("out-" + key):
        sys.stdout.write((STUB / ("out-" + key)).read_text())
    if flag("slow-" + key):
        time.sleep(float((STUB / ("slow-" + key)).read_text() or 5))
    if args[0] == "db":
        opt = dict(zip(args[3::2], args[4::2], strict=False))
        fake_db(args[1], args[2] if len(args) > 2 else "", opt.get("--engine", ""), opt.get("--file", ""))
    if args[0] != "worker":
        sys.exit(0)

from labcli import core  # noqa: E402

core.ENV["PATH"] = f"{BREW}/bin:/usr/bin:/bin:/usr/sbin:/sbin"
core.BREW, core.MISE = f"{BREW}/bin/brew", f"{BREW}/bin/mise"
core.formula = lambda v, opt=None: f"php@{v}"  # fixed layout: does not read the /opt/homebrew of this machine
core.PHPS = ["8.2", "8.3", "8.4", "8.5"]

from labcli import phpenv  # noqa: E402

phpenv.COMPOSER = f"{BREW}/bin/composer"
phpenv.formula = core.formula
phpenv.php_home = lambda v: Path(f"{BREW}/opt/php@{v}")
phpenv.php_binary = lambda v: f"{BREW}/opt/php@{v}/bin/php"
phpenv.php_prefix = lambda v: f"{BREW}/opt/php@{v}"
phpenv.conf_dir = lambda v: Path(f"{BREW}/etc/php/{v}")
phpenv.sock = lambda v: Path(f"{BREW}/var/run/php-fpm-dev-{v}.sock")
phpenv.sock_ok = lambda v: phpenv.sock(v).exists() and not flag("fpm-down")
phpenv.time.sleep = lambda s: None

from labcli import apache, cli, php, projects  # noqa: E402
from labcli import nginx as ng  # noqa: E402

apache.HTTPD, apache.BREW_PREFIX = f"{BREW}/opt/httpd/bin/httpd", BREW
ng.CERTS = Path(BREW) / "etc/nginx/certs"
php.ETC, php.CELLAR = Path(BREW) / "etc/php", Path(BREW) / "Cellar"
php.time.sleep = lambda s: None
projects.time.sleep = lambda s: None
projects.wait_http = lambda port, secs=60: None if flag("app-down") else 200

from labcli import worker  # noqa: E402


def fake_launchctl(*a):
    """Fake launchd state: a registered job = a file in $STUB/launchd."""
    note("launchctl " + " ".join(a))
    d = STUB / "launchd"
    d.mkdir(exist_ok=True)
    lbl = os.path.basename(a[-1]).removesuffix(".plist")
    if flag("fail-worker-add") and a[0] == "bootstrap":
        return subprocess.CompletedProcess(a, 5, "", "Bootstrap failed: 5: Input/output error")
    if flag("real-workers"):
        return real_launchctl(a, d, lbl)
    if a[0] == "bootstrap":
        (d / lbl).touch()
    rc = 0 if (d / lbl).exists() else 113
    if a[0] == "bootout":
        (d / lbl).unlink(missing_ok=True)
    return subprocess.CompletedProcess(a, rc, "state = running\n" if rc == 0 else "", "")


# A job of launchd that is kept alive: it is started again a moment after it ended, and launchd counts how often. What it left in its process group is ended with it.
# Arguments: file for its state, then the program.
KEEP = """set -m; f=$1; shift; n=0; code='(never exited)'
while :; do
  n=$((n+1)); "$@" & pid=$!
  printf 'state = running\\nruns = %s\\npid = %s\\nlast exit code = %s\\n' $n $pid "$code" > "$f.new"; mv "$f.new" "$f"
  wait $pid; code=$?; kill -KILL -$pid 2>/dev/null
  printf 'state = spawn scheduled\\nruns = %s\\nlast exit code = %s\\n' $n $code > "$f.new"; mv "$f.new" "$f"
  sleep 1
done"""


def real_launchctl(a, d, lbl):
    """launchd that really runs the program, with nothing in its environment but what the definition says (and what the stand-ins here need)."""
    import plistlib
    import re
    import signal

    pid, state = d / f"{lbl}.pid", d / f"{lbl}.state"
    if a[0] == "bootstrap":
        p = plistlib.loads(Path(a[-1]).read_bytes())
        env = {**p["EnvironmentVariables"], **{k: os.environ[k] for k in ("STUB", "SITEBOX_BREW", "SITEBOX_PY")}}
        with open(p["StandardOutPath"], "a") as out:
            job = _popen(
                ["/bin/bash", "-c", KEEP, "job", str(state), *p["ProgramArguments"]], env=env, cwd=p["WorkingDirectory"], stdin=subprocess.DEVNULL, stdout=out, stderr=out, start_new_session=True
            )
        pid.write_text(str(job.pid))
        return subprocess.CompletedProcess(a, 0, "", "")
    if not pid.exists():
        return subprocess.CompletedProcess(a, 113, "", "Could not find service")
    running = lambda: next((int(x[1]) for x in [re.search(r"^pid = (\d+)", state.read_text(), re.M)] if x), 0) if state.exists() else 0
    if a[0] == "bootout":
        os.kill(int(pid.read_text()), signal.SIGKILL)
        pid.unlink()
        if child := running():
            os.killpg(child, signal.SIGKILL)
        state.unlink(missing_ok=True)
    if a[0] == "kickstart" and (child := running()):
        os.kill(child, signal.SIGTERM)
        REAL_SLEEP(1.5)
    for _ in range(50):
        if state.exists():
            break
        time.sleep(0.05)
    return subprocess.CompletedProcess(a, 0, f"{a[-1]} = {{\n\t" + state.read_text().replace("\n", "\n\t") if state.exists() else "", "")


worker.lc = fake_launchctl
worker.php_bin = lambda v: f"{BREW}/opt/php@{v}/bin"
worker.BASE_PATH = [f"{BREW}/bin", "/usr/bin", "/bin"]

from labcli import gitrepo  # noqa: E402

# Repositories "on the internet" are the $STUB/repos folder: the REAL git, https addresses rewritten to it, and the fake ssh (sitebox.SSH) opening it directly.
gitrepo.PROTOCOLS = "https:ssh:file"
gitrepo.EXTRA = [f"url.file://{STUB}/repos/.insteadOf=https://git.contoh.example/"]
if flag("git-limit"):
    gitrepo.MAX_SECS, gitrepo.MAX_KB = map(int, (STUB / "git-limit").read_text().split())

for mod in ("install", "deploy", "ext", "ini", "public", "domain"):
    m = sys.modules.get("labcli." + mod)
    if m is not None and hasattr(m, "time"):
        m.time.sleep = lambda s: None

from labcli import appsetup, db, deployrun, restoredb  # noqa: E402


def fake_query(sql, opts, db=""):
    """The number of tables in a database of fake_db, as the clients of MySQL and PostgreSQL print it with these options."""
    name = db or sql.rsplit("'", 2)[1]
    f = next((STUB / "db").glob(f"*/{name}"), None)
    return subprocess.CompletedProcess([], 0 if f else 1, f"{int(f.stat().st_size > 0)}\n" if f else "", "")


def fake_dump(name, eng, named=""):
    fake_db("dump", name, eng)
    return STUB.parent / "home/MacPanel/backup/db" / f"{name}-{eng}-20260101-000000.sql.gz"


db.dump = fake_dump
db.my_run = lambda sql, opts, eng: fake_query(sql, opts)
db.pg_run = lambda sql, opts, db: fake_query(sql, opts, db)
restoredb.my_run = lambda sql, opts, eng: fake_query(sql.replace("' AND table_type='BASE TABLE'", "'"), opts)
if flag("real-workers"):
    import http.client
    import re

    time.sleep = REAL_SLEEP
    appsetup.START_SECS, appsetup.OTHER_SECS, appsetup.WARM_SECS = 15, 2, 2

    def nginx_answers(site):
        """What nginx says for this address: nothing until its new workers know the name, a moment after the reload, and then what the app says."""
        conf, seen = core.SITES / f"{site}.conf", STUB / f"asked-{site}"
        with open(seen, "a") as f:
            f.write(".")
        port = re.search(r"proxy_pass http://127\.0\.0\.1:(\d+)", conf.read_text()) if conf.exists() else None
        if not port or seen.stat().st_size < 3 or flag("nginx-down"):
            return 0
        c = http.client.HTTPConnection("127.0.0.1", int(port[1]), timeout=5)
        try:
            c.request("GET", "/", headers={"Host": f"{site}.lab"})
            return c.getresponse().status
        except OSError:
            return 502

    deployrun.answers = nginx_answers

sys.argv = ["macpanel", *args]
cli.main()
