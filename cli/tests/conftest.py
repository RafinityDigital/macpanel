import json
import os
import re
import shutil
import signal
import subprocess
import sys
from pathlib import Path

import pytest

CLI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CLI_DIR))
os.environ["MACPANEL_LANG"] = "id"  # the short commands would follow the language of this Mac
os.environ["COLUMNS"] = "100"  # fixed width so that argparse's help text is deterministic

LIVE = os.environ.get("MACPANEL_LIVE") == "1"
MACOS = sys.platform == "darwin"

# The paths in `lab` point at the real home folder, so one forgotten patch makes a test overwrite the services, settings, or sites of whoever runs it. This hook
# sees every write of this process, also those inside libraries. Child processes are not covered: tests that start one give it its own HOME.
_HOME = Path.home()
_REAL = tuple(f"{p}/" for p in (_HOME / "Library/LaunchAgents", _HOME / ".config/macminiops", _HOME / ".ssh", _HOME / "MacPanel", _HOME / "Applications", "/opt/homebrew/etc", "/opt/homebrew/var"))
_OWN = f"{CLI_DIR.parent}/"
_WRITE = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
_CHANGES = {"os.remove": 1, "os.rmdir": 1, "os.mkdir": 1, "os.chmod": 1, "os.truncate": 1, "os.rename": 2, "os.link": 2, "os.symlink": 2, "sqlite3.connect": 1}
_real_writes = []


def _signals_real_nginx(cmd, env):
    """Whether this command reloads or stops the nginx that serves this Mac. Tests that need nginx start their own, with -c."""
    cmd = [os.fsdecode(c) for c in cmd] if isinstance(cmd, (list, tuple)) else []
    if not cmd or os.path.basename(cmd[0]) != "nginx" or "-s" not in cmd or "-c" in cmd:
        return False
    found = shutil.which(cmd[0], path=(env or os.environ).get("PATH"))
    return bool(found) and os.path.realpath(found).startswith("/opt/homebrew/")


def _refuse_real_writes(event, args):
    if event == "subprocess.Popen" and _signals_real_nginx(args[1], args[3]):
        _real_writes.append("nginx " + " ".join(map(str, args[1][1:])))
        raise PermissionError("a test may not reload the real nginx: put a stand-in in front of PATH, or patch the call")
    if event == "open":
        paths = args[:1] if isinstance(args[2], int) and args[2] & _WRITE else ()
    elif event in _CHANGES:
        paths = args[: _CHANGES[event]]
    else:
        return
    for p in paths:
        if isinstance(p, (str, bytes, os.PathLike)):
            full = os.path.abspath(os.fsdecode(p))
            if full.startswith(_REAL) and not full.startswith(_OWN):
                _real_writes.append(f"{event} {full}")
                raise PermissionError(f"a test may not write to the real {full}: patch the path to tmp_path")


if not LIVE:
    sys.addaudithook(_refuse_real_writes)


def pytest_configure(config):
    config.addinivalue_line("markers", "live: touches the real machine (databases, Docker); needs MACPANEL_LIVE=1")
    config.addinivalue_line("markers", "macos: runs tools that only exist on macOS (launchctl, pfctl, plutil, stat -f, sandbox-exec); skipped on Linux")


def pytest_collection_modifyitems(config, items):
    if not MACOS:
        nomac = pytest.mark.skip(reason="needs macOS: uses tools or folders that do not exist on this system")
        for it in items:
            if "macos" in it.keywords:
                it.add_marker(nomac)
    if LIVE:
        return
    skip = pytest.mark.skip(reason="live test: set MACPANEL_LIVE=1 to run it")
    for it in items:
        if "live" in it.keywords:
            it.add_marker(skip)


@pytest.fixture
def golden():
    return json.loads((Path(__file__).parent / "golden" / "help.json").read_text())


ERRTEXTS = CLI_DIR.parent / "internal" / "core" / "errtexts.go"
_ENTRY = re.compile(r'^\t\{"(err\.[a-z0-9]+\.[a-z0-9_]+)", ("(?:[^"\\]|\\.)*")\},$', re.M)


def _err_index():
    exact, pats = {}, []
    for code, lit in _ENTRY.findall(ERRTEXTS.read_text()):
        msg = json.loads(lit)
        names = re.findall(r"\{(\w+)\}", msg)
        if not names:
            exact[msg] = code
            continue
        parts = re.split(r"\{\w+\}", msg)
        src = "([\\s\\S]*?)".join(re.escape(p) for p in parts)
        pats.append((sum(map(len, parts)), code, re.compile(f"^{src}$"), names))
    pats.sort(key=lambda p: -p[0])  # most specific pattern first, same as core.ErrCode and the UI
    return exact, pats


@pytest.fixture
def err_code():
    """Code in the error catalog (internal/core/errtexts.go) for a lab message, matched like core.ErrCode and the UI. The UI translates registered CLI
    messages; changing their text without the catalog turns the English UI back into Indonesian."""
    exact, pats = _err_index()

    def code(msg):
        msg = re.sub(r"^(lab|macpanel): ", "", msg.strip())
        if msg in exact:
            return exact[msg], {}
        for _n, c, rx, names in pats:
            m = rx.match(msg)
            if m:
                return c, dict(zip(names, m.groups()))
        return None, {}

    return code


@pytest.fixture(autouse=True)
def _no_real_writes():
    """Fail the test even when the code under test swallows the error of the refused write."""
    _real_writes.clear()
    yield
    assert not _real_writes, _real_writes


@pytest.fixture(autouse=True)
def _nothing_is_isolated(monkeypatch, tmp_path):
    """The record of the isolated sites of this Mac is not read, and opening a site puts nothing in a box. test_isolate.py does both, in a fake home."""
    from labcli import core, isolatebox, isolaterec, nginxlinks, public

    monkeypatch.setattr(isolaterec, "DIR", tmp_path / "no-isolate")
    monkeypatch.setattr(isolatebox, "RUN", tmp_path / "no-isolate-run")
    monkeypatch.setattr(nginxlinks, "DIR", tmp_path / "none/nginx/links")
    monkeypatch.setattr(core, "SITES", tmp_path / "none/nginx/sites")  # `macpanel nginx reload` holds the addresses of the isolated ones
    monkeypatch.setattr(public, "isolation", lambda act, name, *how: 0)


@pytest.fixture(autouse=True)
def _nobody_is_asked(monkeypatch):
    """`macpanel waf auto ban` asks Cloudflare for the address of the home. No test may do that; the ones about it have a server of their own."""
    from labcli import homeip

    monkeypatch.setattr(homeip, "SERVERS", ())
    monkeypatch.setattr(homeip, "around", lambda: "")


@pytest.fixture(autouse=True)
def _own_task_folders(tmp_path_factory, monkeypatch):
    """Installing or upgrading a task also touches the script that records its runs, and `macpanel setup upgrade` looks at every cron job of this Mac."""
    from labcli import nginx, taskhist, waf, worker

    d = tmp_path_factory.mktemp("tasks")
    monkeypatch.setattr(taskhist, "RUNNER", d / "taskrun.sh")
    monkeypatch.setattr(taskhist, "HISTORY", d / "history")
    monkeypatch.setattr(worker, "AGENTS", d / "agents")
    monkeypatch.setattr(nginx, "NGINX_CONF", d / "nginx.conf")  # does not exist, so `macpanel waf install` has nothing to do
    monkeypatch.setattr(waf, "NG", d)
    monkeypatch.setattr(waf, "DIR", d / "guard")
    monkeypatch.setattr(waf, "STATE", d / "guard/guard.json")


@pytest.fixture(autouse=True)
def _process_state():
    """`lab` code may ignore signals or change folders until its process ends. Here one process runs thousands of tests: unless this is put back, every child
    process after that inherits an ignored SIGTERM and cannot be stopped."""
    cwd, handlers = os.getcwd(), {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)}
    yield
    os.chdir(cwd)
    for s, h in handlers.items():
        signal.signal(s, h)


@pytest.fixture(autouse=True)
def _isolate_proxy_registry(tmp_path, monkeypatch):
    """Tests must not read or write the proxy source registry of this machine."""
    from labcli import proxysrc, proxystat

    monkeypatch.setattr(proxystat, "STATE", tmp_path / "px-state")
    monkeypatch.setattr(proxysrc, "HOME", tmp_path / "px-home")  # the panel's own keys are in HOME/.ssh: never the real ~/.ssh
    monkeypatch.setattr(proxysrc, "LOGDIR", tmp_path / "px-logs")
    monkeypatch.setattr(proxysrc, "AGENTS", tmp_path / "px-agents")
    monkeypatch.setattr(proxysrc, "DIR", tmp_path / "px")
    monkeypatch.setattr(proxysrc, "REG", tmp_path / "px" / "sources.json")
    monkeypatch.setattr(proxysrc, "SECRETS", tmp_path / "px" / "secrets")
    real = proxysrc._run
    # Tests must not query or change the launchd of this machine; other commands still run.
    monkeypatch.setattr(proxysrc, "_run", lambda argv, *a, **k: subprocess.CompletedProcess(argv, 1, "", "blocked in tests") if argv[0] == "/bin/launchctl" else real(argv, *a, **k))
    from labcli import mihomo

    # Tests must not touch the mihomo LaunchAgent of this machine; integration tests run their own process.
    monkeypatch.setattr(mihomo, "_lc", lambda *a: subprocess.CompletedProcess(a, 1, "", "blocked in tests"))


@pytest.fixture(autouse=True)
def _isolate_system_proxy(tmp_path, monkeypatch):
    """Removing a connection can reach sysproxy_off(): tests must not touch networksetup, launchctl, or the system proxy record of this machine."""
    import subprocess

    from labcli import warp

    monkeypatch.setattr(warp, "STATE", tmp_path / "wp" / "state.json")
    monkeypatch.setattr(warp, "PLIST", tmp_path / "wp" / "guard.plist")
    monkeypatch.setattr(warp, "LOG", tmp_path / "wp" / "guard.log")
    # No network services at all: the reading succeeds (a failed one is an error now), but there is nothing to change.
    monkeypatch.setattr(warp, "_run", lambda argv, timeout=20: subprocess.CompletedProcess(argv, int("-listallnetworkservices" not in argv), "", "blocked in tests"))
    monkeypatch.setattr(warp, "_launchctl", lambda *a: subprocess.CompletedProcess(a, 0, "", ""))


@pytest.fixture(autouse=True)
def _isolate_public_domain(tmp_path, monkeypatch):
    """Tests must not read or change the domain, the login, the tunnel, or the open sites of whoever runs them."""
    from labcli import emergency, public, publicdomain, publictunnel

    # `emergency cut` stops what it finds, and asks the open listeners for their page: never those of this Mac.
    monkeypatch.setattr(public, "jobs", lambda: {})
    monkeypatch.setattr(public, "processes", lambda: {})
    monkeypatch.setattr(emergency, "answer", lambda port: None)
    monkeypatch.setattr(public, "AUTH_DIR", tmp_path / "pubdom" / "auth")
    monkeypatch.setattr(publicdomain, "SETTINGS", tmp_path / "pubdom" / "guard.json")
    monkeypatch.setattr(publicdomain, "DOH", ())  # nobody to ask, so no question reaches the internet
    monkeypatch.setattr(public, "PUBLIC_DIR", tmp_path / "pubdom")  # `macpanel setup upgrade` and `macpanel nginx reload` look at every open site
    monkeypatch.setattr(public, "CONF_DIR", tmp_path / "pubdom" / "nginx/public")
    monkeypatch.setattr(public, "SETTINGS", tmp_path / "pubdom" / "guard.json")
    monkeypatch.setattr(publicdomain, "DIR", tmp_path / "pubdom" / "domain")
    monkeypatch.setattr(publicdomain, "API", "http://127.0.0.1:9/no-api-in-tests")
    monkeypatch.setattr(publicdomain, "CLOUDFLARED", str(tmp_path / "no-cloudflared"))
    monkeypatch.setattr(publictunnel, "AGENTS", tmp_path / "pubdom" / "agents")


@pytest.fixture(autouse=True)
def _nobody_looks_at_forms(tmp_path, monkeypatch):
    """The program that looks at the contents of forms is not there, and what it needs is not on this Mac. test_formbox.py has one of its own."""
    from labcli import formbox, formset

    monkeypatch.setattr(formset, "RUN", tmp_path / "forms/run")
    for k, v in {"DIR": "inspect", "LOG": "log/forms.log", "OUTPUT": "log/inspect.log", "AGENTS": "agents"}.items():
        monkeypatch.setattr(formbox, k, tmp_path / "forms" / v)
    monkeypatch.setattr(formbox, "lc", lambda *a: subprocess.CompletedProcess(a, 1, "", "blocked in tests"))


@pytest.fixture(autouse=True)
def _isolate_old_name(tmp_path, monkeypatch):
    """Every command makes the link of the new name when it is missing, and `macpanel setup upgrade` moves the LaunchAgents to it: never those of this machine."""
    from labcli import core, oldname, phpdefault

    monkeypatch.setattr(phpdefault, "SHIM_DIR", tmp_path / "no-shims")
    for mod in (core, oldname):
        monkeypatch.setattr(mod, "LABBIN", str(tmp_path / "no-scripts/macpanel"))
        monkeypatch.setattr(mod, "OLDBIN", str(tmp_path / "no-scripts/lab"))
    monkeypatch.setattr(oldname, "LINK", str(tmp_path / "no-scripts/bin/lab"))


@pytest.fixture(autouse=True)
def _isolate_panel_binary(tmp_path, monkeypatch):
    """Tests must not depend on whether the panel binary exists on this machine."""
    from labcli import launchd

    monkeypatch.setattr(launchd, "panel_bin", lambda: tmp_path / "tidak-ada" / "panel")


@pytest.fixture(autouse=True)
def _isolate_tun(tmp_path, monkeypatch):
    """Tests must not read the state of, or write requests to, the root part of "All apps" coverage that may be installed on this machine."""
    from labcli import tun, warpfull

    monkeypatch.setattr(tun, "DIR", tmp_path / "Library" / "MacPanelTun")
    monkeypatch.setattr(tun, "NOTE", tmp_path / "wf" / "tun-setup.json")
    monkeypatch.setattr(warpfull, "REC", tmp_path / "wf" / "warp-full.json")
    monkeypatch.setattr(warpfull, "PLIST", tmp_path / "wf" / "guard.plist")
    monkeypatch.setattr(warpfull, "LOG", tmp_path / "wf" / "guard.log")
    monkeypatch.setattr(warpfull, "_ask", lambda *a, **k: {})


@pytest.fixture(autouse=True)
def _isolate_dns_lock(tmp_path, monkeypatch):
    """dnsmasq on this machine may already be locked. Tests always start unlocked and never read the real /Library or Tailscale address."""
    from labcli import dnslock

    monkeypatch.setattr(dnslock, "DIR", tmp_path / "Library" / "MacPanelDNS")
    monkeypatch.setattr(dnslock, "DAEMONS", tmp_path / "Library" / "LaunchDaemons")
    monkeypatch.setattr(dnslock, "TS_EXES", ())


@pytest.fixture(autouse=True)
def _isolate_test_copies(tmp_path, monkeypatch):
    """An update of PHP starts the test copies of sites again: a test must not find those of this machine."""
    from labcli import previewrec

    monkeypatch.setattr(previewrec, "DIR", tmp_path / "server-preview")


@pytest.fixture(autouse=True)
def _isolate_catalog(tmp_path, monkeypatch):
    """Tests must not read or write the Docker catalog sources of this machine."""
    from labcli import catalogsrc

    monkeypatch.setattr(catalogsrc, "DIR", tmp_path / "cat")
    monkeypatch.setattr(catalogsrc, "REG", tmp_path / "cat" / "sources.json")
    monkeypatch.setattr(catalogsrc, "CLONES", tmp_path / "cat" / "clones")


@pytest.fixture(autouse=True)
def _isolate_clean_state(tmp_path, monkeypatch):
    """Tests must not read or write the analysis results, protection list, history, large file results, or Purge results of this machine."""
    from labcli import clean

    monkeypatch.setattr(clean, "SCAN_FILE", tmp_path / "cl" / "scan.json")
    monkeypatch.setattr(clean, "WHITELIST_FILE", tmp_path / "cl" / "whitelist.json")
    monkeypatch.setattr(clean, "HISTORY_FILE", tmp_path / "cl" / "history.jsonl")
    from labcli import cleanapps, cleanlarge, cleanpurge

    monkeypatch.setattr(cleanlarge, "LARGE_FILE", tmp_path / "cl" / "large.json")
    monkeypatch.setattr(cleanpurge, "PURGE_FILE", tmp_path / "cl" / "purge.json")
    monkeypatch.setattr(cleanapps, "APPS_FILE", tmp_path / "cl" / "apps.json")


@pytest.fixture(autouse=True)
def _isolate_docker_datadisk(tmp_path, monkeypatch):
    """The Docker start guard reads the symlink of Colima's data disk; tests must not depend on the external disks of this machine."""
    from labcli import dockerloc

    monkeypatch.setattr(dockerloc, "LINK", tmp_path / "dk-disks" / "colima")


@pytest.fixture(autouse=True)
def _no_real_launchctl(request, monkeypatch):
    """Linux has no /bin/launchctl; this makes a Mac feel the same. Without it, a test that forgets to replace launchctl passes on a Mac while it queries, or
    worse changes, the services of this machine, and only turns red in CI."""
    if request.node.get_closest_marker("macos") or request.node.get_closest_marker("live"):
        return
    real = subprocess.Popen

    class Popen(real):
        def __init__(self, args, *a, **k):
            first = args if isinstance(args, (str, bytes)) else next(iter(args), "")
            if str(first) == "/bin/launchctl":
                raise FileNotFoundError(2, "No such file or directory", "/bin/launchctl")
            super().__init__(args, *a, **k)

    monkeypatch.setattr(subprocess, "Popen", Popen)


@pytest.fixture(autouse=True)
def _no_launchd_wait(monkeypatch):
    """The LaunchAgent reload helper waits/retries with real pauses; in tests the pauses are removed to stay fast."""
    from labcli import launchd

    monkeypatch.setattr(launchd, "_sleep", lambda s: None)


@pytest.fixture(autouse=True)
def _isolate_locks(tmp_path, monkeypatch):
    """A test that holds a real lock makes a real deploy or restore on this machine wait, or fail."""
    from labcli import deploy, deployhist, restoreplan

    monkeypatch.setattr(deploy, "LOCKS", tmp_path / "deploy-locks")
    monkeypatch.setattr(deployhist, "DIR", tmp_path / "deploy-history")
    monkeypatch.setattr(restoreplan, "STATE", tmp_path / "restore-state")


@pytest.fixture(autouse=True)
def _isolate_backup_catchup(tmp_path, monkeypatch):
    """Tests must not write the record or install the LaunchAgent of the backup catch-up on this machine."""
    from labcli import backupcatch

    monkeypatch.setattr(backupcatch, "STATE", tmp_path / "bc" / "catchup.json")
    monkeypatch.setattr(backupcatch, "ATTEMPT", tmp_path / "bc" / "attempt")
    monkeypatch.setattr(backupcatch, "PLIST", tmp_path / "bc" / "agent.plist")


@pytest.fixture(autouse=True)
def _isolate_backup_records(tmp_path, monkeypatch):
    """An update goes by a backup from the last hour. Whether this machine has one must not decide what a test does."""
    from labcli import update

    monkeypatch.setattr(update, "RECORDS", tmp_path / ".config/macminiops", raising=False)


@pytest.fixture(autouse=True)
def _isolate_auto_update(tmp_path, monkeypatch):
    """Tests must not hold the package lock, read the settings, or install the LaunchAgent of automatic updates on this machine."""
    from labcli import autoupdate, pkglock

    d = tmp_path / "au"
    monkeypatch.setattr(pkglock, "PATH", d / "update.lock")
    monkeypatch.setattr(autoupdate, "CONF", d / "auto-update.json")
    monkeypatch.setattr(autoupdate, "STATE", d / "auto-update-state.json")
    monkeypatch.setattr(autoupdate, "AGENTS", d / "agents")
    monkeypatch.setattr(autoupdate, "LOG", d / "auto-update.log")
    monkeypatch.setattr(autoupdate, "PANEL_DB", d / "panel.db")
    monkeypatch.setattr(autoupdate, "SU_PLIST", d / "su.plist")
    monkeypatch.setattr(autoupdate, "_launchctl", lambda *a: subprocess.CompletedProcess(a, 1, "", "blocked in tests"))
