"""From `lab` to `macpanel`: the LaunchAgents of an older installation, every agent that the code can write, the tasks of the user, and the words that are left."""

import argparse
import ast
import contextlib
import fcntl
import json
import os
import plistlib
import re
import signal
import subprocess
import sys
import types
from pathlib import Path

import pytest
from labcli import (
    autoupdate,
    backupcatch,
    clean,
    cli,
    core,
    dockerapps,
    formbox,
    isolate,
    oldname,
    phpdefault,
    previewbox,
    public,
    publicdomain,
    publictunnel,
    regproxy,
    restorerun,
    securedns,
    uninstall,
    warp,
    warpfull,
    worker,
)
from labcli import setup as S
from test_uninstall import make_env

REPO = Path(__file__).resolve().parents[2]
LIB = REPO / "cli/labcli"
D = f"gui/{core.UID}"


@pytest.fixture
def bins(tmp_path, monkeypatch):
    """server/scripts with both names, as install.sh links them, and the link of `lab` in Homebrew."""
    ops = tmp_path / "mp/server"
    (ops / "panel/cli").mkdir(parents=True)
    (ops / "scripts").mkdir()
    (ops / "panel/cli/lab").write_text("")
    (ops / "panel/cli/lab").chmod(0o755)
    b = types.SimpleNamespace(ops=ops, old=str(ops / "scripts/lab"), new=str(ops / "scripts/macpanel"), brew=tmp_path / "brew/bin/lab")
    for n in (b.old, b.new):
        os.symlink("../panel/cli/lab", n)
    b.brew.parent.mkdir(parents=True)
    b.brew.symlink_to(b.old)
    for mod in (core, oldname, publicdomain, regproxy, securedns, warp, warpfull, autoupdate, backupcatch, public):
        monkeypatch.setattr(mod, "LABBIN", b.new)
        monkeypatch.setattr(mod, "OLDBIN", b.old, raising=False)
    monkeypatch.setattr(oldname, "LINK", str(b.brew))
    return b


OURS = {
    publictunnel.LABEL: lambda: plistlib.loads(publicdomain.job(publictunnel.LABEL, "_tunnel", "tunnel.log", KeepAlive=True)),
    securedns.GUARD_LABEL: securedns.guard_plist,
    regproxy.LABEL: regproxy._plist,
    warp.LABEL: warp.guard_plist,
    warpfull.LABEL: warpfull.guard_plist,
}


class Launchd:
    """launchd with files. A job starts when it is loaded; what it does follows from the program in its file.
    dead: labels that stop with this code under the new name, after so many looks; refuse: labels that launchd does not take under the new name; mute: they run and do not answer."""

    def __init__(self, folder):
        self.folder, self.jobs, self.calls = folder, {}, []
        self.dead, self.refuse, self.mute, self.busy, self.off, self.looks = {}, set(), set(), {}, set(), {}
        self.on_load = lambda label: None

    def load(self, path):
        d = plistlib.loads(Path(path).read_bytes())
        self.jobs[d["Label"]] = d
        return d

    def new(self, label):
        return any(str(a).endswith("/macpanel") for a in self.jobs[label]["ProgramArguments"])

    def __call__(self, verb, target, *rest):
        label = Path(rest[0]).stem if rest else target.rsplit("/", 1)[-1]
        done = lambda rc, out="", err="": subprocess.CompletedProcess([verb], rc, out, err)
        if verb != "print":
            self.calls.append((verb, label))
        if verb == "bootstrap":
            assert label not in self.jobs, "loaded twice"
            self.on_load(label)
            self.load(rest[0])
            if label in self.refuse and self.new(label):
                del self.jobs[label]
                return done(5, "", "Bootstrap failed: 5: Input/output error")
            return done(0)
        if label not in self.jobs:
            return done(113, "", "Could not find service")
        if verb == "bootout":
            del self.jobs[label]
            return done(0)
        d = self.jobs[label]
        code = self.dead.get(label) if self.new(label) and not self.looks.get(label) else None
        if self.new(label) and self.looks.get(label):
            self.looks[label] -= 1
        state = "running" if d.get("KeepAlive") and code is None else "not running"
        if self.busy.get(label):
            self.busy[label] -= 1
            state = "running"
        last = code if code is not None else "(never exited)" if d.get("KeepAlive") else 0
        args = "".join(f"\t\t{a}\n" for a in d["ProgramArguments"])
        return done(0, f"{D}/{label} = {{\n\tstate = {state}\n\n\targuments = {{\n{args}\t}}\n\n\tjob state = {state}\n\truns = 1\n\tlast exit code = {last}\n}}\n")

    def did(self, label):
        return [v for v, n in self.calls if n == label]


@pytest.fixture
def mac(bins, tmp_path, monkeypatch):
    """A Mac with 1.9.1: every agent of MacPanel that calls the CLI, exactly as that version wrote it, and all of them loaded."""
    la = tmp_path / "LaunchAgents"
    la.mkdir()
    m = types.SimpleNamespace(folder=la, lc=Launchd(la), old={}, bins=bins)
    for label, make in OURS.items():
        d = make()
        d["ProgramArguments"] = [bins.old if a == bins.new else a for a in d["ProgramArguments"]]
        m.old[label] = plistlib.dumps(d)
        (la / f"{label}.plist").write_bytes(m.old[label])
        (la / f"{label}.plist").chmod(0o600)
        m.lc.load(la / f"{label}.plist")
    m.file = lambda label: la / f"{label}.plist"
    m.args = lambda label: plistlib.loads(m.file(label).read_bytes())["ProgramArguments"]
    m.run = lambda: oldname.Agents(m.lc, lambda label: label in m.lc.off, lambda id_, en: id_).all(la)
    answers = lambda label: lambda: label in m.lc.jobs and not (label in m.lc.mute and m.lc.new(label))
    monkeypatch.setattr(oldname, "SERVES", {label: answers(label) for label in (regproxy.LABEL, publictunnel.LABEL)})
    return m


# ---------------------------------------------------------------- the agents of MacPanel


def test_every_agent_moves_to_the_new_name_one_by_one_and_only_once(mac):
    assert mac.run() == (sorted(OURS), [])
    for label, make in OURS.items():
        d = plistlib.loads(mac.file(label).read_bytes())
        assert mac.bins.new in d["ProgramArguments"] and mac.bins.old not in d["ProgramArguments"], label
        assert d == make(), "the same as a new installation writes"
        assert mac.lc.jobs[label] == d and mac.lc.did(label) == ["bootout", "bootstrap"]
        assert mac.file(label).stat().st_mode & 0o777 == 0o600
    order = [label for verb, label in mac.lc.calls]
    assert order == sorted(order), "one is finished before the next one is touched"
    # The panel opens the permanent addresses again every few minutes; a file with other bytes would cut them off once more.
    assert mac.file(publictunnel.LABEL).read_bytes() == publicdomain.job(publictunnel.LABEL, "_tunnel", "tunnel.log", KeepAlive=True)
    mac.lc.calls.clear()
    before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in mac.folder.iterdir()}
    assert mac.run() == ([], [])
    assert mac.lc.calls == [] and before == {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in mac.folder.iterdir()}


def test_whatever_else_is_in_the_file_stays(mac):
    label = warp.LABEL
    d = plistlib.loads(mac.old[label]) | {"StartInterval": 77, "EnvironmentVariables": {"PATH": "/x", "MACPANEL_HOME": "/Volumes/a b"}}
    mac.file(label).write_bytes(plistlib.dumps(d))
    mac.run()
    assert plistlib.loads(mac.file(label).read_bytes()) == d | {"ProgramArguments": [mac.bins.new if a == mac.bins.old else a for a in d["ProgramArguments"]]}


def test_the_link_in_homebrew_counts_only_when_it_is_ours(mac, tmp_path):
    label, d = "com.macminiops.lama", {"Label": "com.macminiops.lama", "ProgramArguments": [str(mac.bins.brew), "doh", "guard"], "StartInterval": 60}
    mac.file(label).write_bytes(plistlib.dumps(d))
    gitlab = tmp_path / "Cellar/lab/bin/lab"
    gitlab.parent.mkdir(parents=True)
    gitlab.write_text("")
    mac.bins.brew.unlink()
    mac.bins.brew.symlink_to(gitlab)
    mac.run()
    assert mac.args(label) == d["ProgramArguments"], "the program of GitLab"
    mac.bins.brew.unlink()
    mac.bins.brew.symlink_to(mac.bins.old)
    mac.run()
    assert mac.args(label) == [mac.bins.new, "doh", "guard"]


def test_what_is_turned_off_stays_off(mac):
    off, unloaded = warp.LABEL, regproxy.LABEL
    mac.lc.off.add(off)
    del mac.lc.jobs[unloaded]
    mac.run()
    assert not mac.lc.did(off) and not mac.lc.did(unloaded) and unloaded not in mac.lc.jobs
    assert mac.bins.new in mac.args(off) and mac.bins.new in mac.args(unloaded), "with the right name for the day it is turned on"
    mac.lc.calls.clear()
    assert mac.run() == ([], []) and not mac.lc.calls


@pytest.mark.parametrize("label", OURS)
@pytest.mark.parametrize("how", ["dead", "refuse"])
def test_one_that_does_not_run_gets_its_old_file_back(mac, label, how):
    if how == "dead":
        mac.lc.dead[label] = 78
    else:
        mac.lc.refuse.add(label)
    done, failed = mac.run()
    assert [x for x, _ in failed] == [label] and ("78" if how == "dead" else "Input/output error") in failed[0][1]
    assert mac.file(label).read_bytes() == mac.old[label] and mac.lc.jobs[label] == plistlib.loads(mac.old[label])
    assert done == sorted(set(OURS) - {label}), "the others go on"
    assert not [p for p in mac.folder.iterdir() if p.suffix != ".plist"]
    mac.lc.dead.clear()
    mac.lc.refuse.clear()
    assert mac.run() == ([label], []), "the next upgrade tries again"


@pytest.mark.parametrize("label", [regproxy.LABEL, publictunnel.LABEL])
def test_running_is_not_enough_for_a_service_that_answered_before(mac, monkeypatch, label):
    mac.lc.mute.add(label)
    _, failed = mac.run()
    assert failed == [(label, "berjalan, tetapi tidak menjawab")]
    assert mac.file(label).read_bytes() == mac.old[label] and label in mac.lc.jobs
    monkeypatch.setattr(oldname, "SERVES", {label: lambda: False})  # without internet it did not answer before either
    assert mac.run() == ([label], [])


def test_a_guard_that_failed_before_for_a_reason_of_its_own(mac, monkeypatch):
    plain = mac.lc.__call__

    def lc(verb, target, *rest):
        r = plain(verb, target, *rest)
        r.stdout = r.stdout.replace("last exit code = 0", "last exit code = 1")
        return r

    done, failed = oldname.Agents(lc, lambda label: False, lambda id_, en: id_).all(mac.folder)
    assert done == sorted(OURS) and not failed


def test_a_service_that_falls_over_after_a_moment(mac):
    label = publictunnel.LABEL
    mac.lc.dead[label], mac.lc.looks[label] = 1, oldname.STEADY - 1
    _, failed = mac.run()
    assert failed == [(label, "berhenti dengan kode 1")] and mac.file(label).read_bytes() == mac.old[label]


def test_the_permanent_addresses_wait_for_a_command_that_is_changing_them(mac, monkeypatch, tmp_path):
    """The panel opens them again by itself every few minutes. Two at once would load the tunnel twice."""
    monkeypatch.setattr(publicdomain, "DIR", tmp_path / "cfg/public-domain")
    monkeypatch.setattr(publicdomain, "WAIT_S", 0)
    (tmp_path / "cfg").mkdir()
    with open(tmp_path / "cfg/domain.lock", "w") as other:
        fcntl.flock(other, fcntl.LOCK_EX)
        done, failed = mac.run()
    assert [x for x, _ in failed] == [publictunnel.LABEL] and not mac.lc.did(publictunnel.LABEL) and done == sorted(set(OURS) - {publictunnel.LABEL})
    assert mac.run() == ([publictunnel.LABEL], [])


@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGINT, signal.SIGHUP])
def test_stopped_halfway_leaves_nothing_half_done(mac, sig, capsys):
    label = regproxy.LABEL

    def stop(x):
        if x == label:
            mac.lc.on_load = lambda x: None
            os.kill(os.getpid(), sig)

    mac.lc.on_load = stop
    with pytest.raises((SystemExit, KeyboardInterrupt)):
        mac.run()
    assert mac.file(label).read_bytes() == mac.old[label] and mac.lc.jobs[label] == plistlib.loads(mac.old[label])
    assert f"{label}: dihentikan sebelum selesai; berkas lamanya dikembalikan" in capsys.readouterr().out
    assert set(mac.lc.jobs) == set(OURS)
    assert mac.run()[1] == [] and all(mac.bins.new in mac.args(x) for x in OURS)


def test_killed_after_the_file_was_written(mac):
    """SIGKILL or a power cut leaves no time to put anything back: the file has the new name, launchd still runs the old one."""
    label = regproxy.LABEL
    mac.file(label).write_bytes(mac.old[label].replace(mac.bins.old.encode(), mac.bins.new.encode()))
    assert label in mac.run()[0]
    assert mac.lc.did(label) == ["bootout", "bootstrap"] and mac.lc.new(label)


def test_a_guard_in_the_middle_of_a_run_is_waited_for_and_never_cut_off(mac):
    a, b = securedns.GUARD_LABEL, warp.LABEL
    mac.lc.busy = {a: 5, b: 10**9}
    done, failed = mac.run()
    assert a in done and failed == [(b, "sedang berjalan")]
    assert not mac.lc.did(b) and mac.file(b).read_bytes() == mac.old[b]


def test_without_our_program_under_the_new_name_nothing_moves(mac, tmp_path):
    theirs = tmp_path / "theirs"
    theirs.write_text("a program of somebody else")
    theirs.chmod(0o755)
    for make in (lambda: None, lambda: Path(mac.bins.new).symlink_to("/x/gone"), lambda: Path(mac.bins.new).symlink_to(theirs)):
        Path(mac.bins.new).unlink(missing_ok=True)
        make()
        done, failed = mac.run()
        assert not done and [x for x, _ in failed] == [mac.bins.new] and not mac.lc.calls
        assert all(mac.file(x).read_bytes() == raw for x, raw in mac.old.items())


def test_a_broken_file_and_agents_of_others_are_left_alone(mac):
    mac.file("com.macminiops.rusak").write_bytes(b"<plist")
    mine = plistlib.dumps({"Label": "com.lab.job.cek", "ProgramArguments": [mac.bins.old, "backup", "run"]})
    mac.file("com.lab.job.cek").write_bytes(mine)
    assert mac.run() == (sorted(OURS), [])
    assert mac.file("com.lab.job.cek").read_bytes() == mine, "a task of the user is never changed"


def test_the_upgrade_moves_them_and_says_what_is_left(mac, monkeypatch, capsys):
    monkeypatch.setattr(S, "LAUNCH", mac.folder)
    monkeypatch.setattr(S, "lc", mac.lc)
    monkeypatch.setattr(S, "disabled", lambda label: False)
    for mod, name in ((S, "panel_site"), (S, "jobs_via_panel"), (S, "refresh_panel_jobs"), (S.waf, "install"), (S.public, "renew"), (worker, "record_all")):
        monkeypatch.setattr(mod, name, lambda: None)
    monkeypatch.setattr(S.backup, "BK_PLIST", mac.folder / "none")
    monkeypatch.setattr(S.menubar, "refresh", lambda: "")
    mac.lc.dead[warp.LABEL] = 1
    worker.AGENTS.mkdir(parents=True, exist_ok=True)
    (worker.AGENTS / "com.lab.job.cadang.plist").write_bytes(plistlib.dumps({"Label": "com.lab.job.cadang", "ProgramArguments": [mac.bins.old, "backup", "run"]}))
    for lang, words in {
        "id": ("masih memakai nama lama dan tetap berjalan", "PERINGATAN: job 'cadang' gagal: masih memanggil lab (perintahnya)", "macpanel job edit cadang --cmd"),
        "en": ("still uses the old name and keeps running", "PERINGATAN: job 'cadang' fails: it still calls lab (its command)", "macpanel job edit cadang --cmd"),
    }.items():
        monkeypatch.setattr(S, "LANG", lang)
        S.upgrade()
        out = capsys.readouterr().out
        assert all(w in out for w in words) and warp.LABEL in out, out


def test_the_link_is_made_when_only_the_old_one_is_there(bins, tmp_path):
    """1.9.x links only `lab`. deploy.sh of the new version runs cli/lab, before anybody made the new link."""
    os.unlink(bins.new)
    core.link_command()
    assert os.readlink(bins.new) == os.readlink(bins.old) and os.path.samefile(bins.new, bins.old)
    os.unlink(bins.new)
    Path(bins.new).write_text("mine")
    core.link_command()
    assert Path(bins.new).read_text() == "mine", "whatever is there stays"
    os.unlink(bins.new)
    os.unlink(bins.old)
    core.link_command()
    assert not os.path.lexists(bins.new), "without an installation there is nothing to link"


# ---------------------------------------------------------------- every agent that the code can write

# function that writes ProgramArguments -> its arguments, or why it cannot call the CLI
CALLS = {
    "isolate.agent": lambda: isolate.agent("toko")["ProgramArguments"],
    "autoupdate.agent_plist": lambda: autoupdate.agent_plist()["ProgramArguments"],
    "backupcatch.agent_plist": lambda: backupcatch.agent_plist()["ProgramArguments"],
    "formbox.agent": lambda: formbox.agent()["ProgramArguments"],
    "previewbox._agent": lambda: previewbox._agent("toko-b")["ProgramArguments"],
    "public.plist_for": lambda: plistlib.loads(public.plist_for("toko", 4000).read_bytes())["ProgramArguments"],
    "publicdomain.job": lambda: plistlib.loads(publicdomain.job("x", "_login", "x.log"))["ProgramArguments"],
    "regproxy._plist": lambda: regproxy._plist()["ProgramArguments"],
    "securedns.guard_plist": lambda: securedns.guard_plist()["ProgramArguments"],
    "warp.guard_plist": lambda: warp.guard_plist()["ProgramArguments"],
    "warpfull.guard_plist": lambda: warpfull.guard_plist()["ProgramArguments"],
}
OTHERS = {
    "backup.bk_default_plist": "backup.sh, through the panel",
    "backuploc.sync_mount_agent": "backup.sh, through the panel",
    "dbcutdrv.mysql_plist": "the database itself",
    "dbcutdrv.rewrite_mariadb_plist": "the database itself",
    "dnslock.daemon_plist": "dnsmasq, owned by root",
    "dnslock.old_plist": "dnsmasq of Homebrew, for the way back",
    "firewall.render_helper_plist": "the firewall helper, owned by root",
    "firewall.render_plist": "the pf loader, owned by root",
    "launchd.plain": "changes nothing on disk",
    "launchd.unwrapped": "changes nothing on disk",
    "menubar.agent_plist": "the menu bar app",
    "mihomo.agent_plist": "mihomo itself",
    "oldname.one": "this migration",
    "proxysrc.launchd_plist": "gost, tor or ssh",
    "restorerun.safe_plist": "a task of the user from a backup",
    "securedns.agent_plist": "dnscrypt-proxy itself",
    "selfupdate.start": "a copy of updater/run.py",
    "services.dk_guard_plist": "Colima",
    "services.dk_plist": "Colima",
    "services.httpd_plist": "Apache itself",
    "services.mailpit_plist": "Mailpit itself",
    "services.nr_plist": "9router itself",
    "setup.jobs_via_panel": "the panel (cmd/panel/job.go)",
    "setup.script_agent": "a script in server/scripts, given by its name",
    "setup.start_db": "the database itself",
    "taskhist.with_env": "the app of a site",
    "taskhist.wrapped": "a task of the user",
    "tun.daemon_plist": "tun.sh, owned by root",
    "worker.build": "a task of the user",
}


def writers():
    is_key = lambda n: isinstance(n, ast.Constant) and n.value == "ProgramArguments"
    for f in sorted(LIB.glob("*.py")):
        for fn in ast.walk(ast.parse(f.read_text())):
            if not isinstance(fn, ast.FunctionDef):
                continue
            for n in ast.walk(fn):
                if (
                    (isinstance(n, ast.Dict) and any(is_key(k) for k in n.keys))
                    or (isinstance(n, ast.Assign) and any(isinstance(t, ast.Subscript) and is_key(t.slice) for t in n.targets))
                    or (isinstance(n, ast.keyword) and n.arg == "ProgramArguments")
                    or (isinstance(n, ast.Constant) and "<key>ProgramArguments" in str(n.value))
                ):
                    yield f"{f.stem}.{fn.name}", ast.unparse(fn)


def test_no_agent_is_written_with_the_old_name(bins, monkeypatch, tmp_path):
    found = dict(writers())
    assert set(found) == set(CALLS) | set(OTHERS), "a new writer of a LaunchAgent: add it to CALLS when it runs the CLI, or to OTHERS with the reason"
    monkeypatch.setattr(public, "PUBLIC_DIR", tmp_path / "public")
    for name, args in CALLS.items():
        assert bins.new in args() and not [a for a in args() if os.path.basename(str(a)) == "lab"], name
    for name in OTHERS:
        assert name == "oldname.one" or not re.search(r"\b(LABBIN|OLDBIN)\b|scripts/(lab|macpanel)\b", found[name]), f"{name} does run the CLI"


def test_nothing_inside_calls_the_old_name():
    files = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=REPO, capture_output=True, text=True, check=True).stdout.splitlines()
    seen = {}
    for f in files:
        if "/tests/" in f or f.endswith(("_test.go", ".test.ts", ".test.tsx", ".md")) or not f.startswith(("cli/", "cmd/", "internal/", "scripts/", "menubar/", "install.sh", "get.sh")):
            continue
        try:
            text = "" if (REPO / f).is_symlink() else (REPO / f).read_text()  # cli/macpanel is the same file as cli/lab
        except (UnicodeDecodeError, FileNotFoundError):
            continue
        code = [ln for ln in text.splitlines() if not ln.lstrip().startswith(("#", "//")) and '"""' not in ln]
        n = sum(len(re.findall(r'(?:scripts|homebrew/bin)/lab(?![\w.-])|scripts, "lab"', ln.split("  # ")[0])) for ln in code)
        if n:
            seen[f] = n
    assert seen == {
        "cli/labcli/core.py": 1,  # OLDBIN
        "cli/labcli/oldname.py": 2,  # LINK, and what the module says about the file that stays
        "cli/addsite.sh": 1,  # for the moment in which this script is newer than the link
        "internal/core/cliname.go": 1,  # the same for the panel
        "install.sh": 1,  # whoever has our link in Homebrew keeps it
    }


@pytest.mark.parametrize("name", ["lab", "macpanel"])
@pytest.mark.parametrize("label", [*OURS, autoupdate.LABEL, backupcatch.LABEL])
def test_every_agent_runs_under_both_names(tmp_path, bins, label, name):
    """Also one that could not be moved and still starts as `lab`. launchd starts a job in a process group of its own, without a terminal, and gives it its label."""
    args = {autoupdate.LABEL: autoupdate.agent_plist, backupcatch.LABEL: backupcatch.agent_plist, **OURS}[label]()["ProgramArguments"]
    at = args.index(bins.new)
    (tmp_path / name).symlink_to(REPO / "cli/lab")
    env = {"HOME": str(tmp_path / "home"), "PATH": "/usr/bin:/bin", "MACPANEL_LANG": "id", "XPC_SERVICE_NAME": label}
    with open(tmp_path / "log", "wb") as log:
        r = subprocess.run([sys.executable, tmp_path / name, *args[at + 1 :], "--help"], stdin=subprocess.DEVNULL, stdout=log, stderr=log, env=env, start_new_session=True, timeout=60)
    out = (tmp_path / "log").read_text()
    assert r.returncode == 0 and out.startswith(f"usage: {name} {args[at + 1]}") and "berhenti" not in out


# ---------------------------------------------------------------- other callers


def test_sites_of_docker_apps_and_the_memory_page_call_the_new_name(monkeypatch):
    ran = []
    monkeypatch.setattr(subprocess, "run", lambda cmd, **k: ran.append([str(x) for x in cmd]) or subprocess.CompletedProcess(cmd, 0, "[]", ""))
    monkeypatch.setattr(dockerapps, "own_site", lambda m: None)
    dockerapps.site_add({"site": "toko", "port": 4000})
    monkeypatch.setattr(dockerapps, "own_site", lambda m: True)
    monkeypatch.setattr(dockerapps, "core_site_exists", lambda n: True)
    dockerapps.site_remove({"site": "toko"})
    with contextlib.suppress(Exception):  # the answers of ps and sysctl are empty here
        clean.mem_top()
    mine = [c for c in ran if "/server/scripts/" in c[0]]
    assert [c[1:] for c in mine] == [["site", "add", "toko", "4000"], ["site", "remove", "toko"], ["service", "list", "--json"]]
    assert {os.path.basename(c[0]) for c in mine} == {"macpanel"}


def test_uninstall_calls_the_new_name_and_takes_both_links_away(tmp_path, monkeypatch):
    env = make_env(tmp_path, net=True)
    own = [s["argv"][0] for s in uninstall.build_plan(env, 3, str(tmp_path / "out")) if s["op"] == "exec" and "server/scripts" in s["argv"][0]]
    assert own and set(own) == {str(env.mp / "server/scripts/macpanel")}
    (env.brew / "bin/macpanel").symlink_to(env.mp / "server/scripts/macpanel")
    monkeypatch.setattr(uninstall, "BREW", str(env.brew))
    monkeypatch.setattr(uninstall, "detect_extra", lambda *a: {})
    monkeypatch.setattr(uninstall.subprocess, "run", lambda cmd, **k: subprocess.CompletedProcess(cmd, 1, "", ""))
    links = lambda: {p.name for p in uninstall.detect(env.home, env.mp).cli_links}
    assert links() == {"lab", "macpanel"}
    (env.brew / "Cellar/lab/bin").mkdir(parents=True)
    for n in ("lab", "macpanel"):  # GitLab has a `lab` in Homebrew
        (env.brew / "bin" / n).unlink()
        (env.brew / "bin" / n).symlink_to(f"../Cellar/lab/bin/{n}")
    assert links() == set()


def test_the_command_in_the_terminal_follows_our_own_lab(bins, monkeypatch, capsys):
    """`make deploy` does not run install.sh, and from then on every message says macpanel."""
    monkeypatch.setattr(S, "PREFIX", bins.brew.parents[1])
    monkeypatch.setattr(S, "LABBIN", bins.new)
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    new = bins.brew.with_name("macpanel")
    theirs = bins.brew.parents[2] / "own/bin/macpanel"
    theirs.parent.mkdir(parents=True)
    theirs.write_text("")
    theirs.chmod(0o755)
    monkeypatch.setenv("PATH", f"{theirs.parent}:/usr/bin:/bin")
    S.shell_link()
    assert not os.path.lexists(new), "a command of somebody else is not hidden"
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    new.symlink_to("/x/gone")
    S.shell_link()
    assert os.readlink(new) == "/x/gone"
    new.unlink()
    S.shell_link()
    assert os.readlink(new) == bins.new
    new.unlink()
    bins.brew.unlink()
    bins.brew.write_text("gitlab")
    S.shell_link()
    assert not os.path.lexists(new), "MacPanel has no command in this folder"
    bins.brew.unlink()
    bins.brew.symlink_to(bins.old)
    os.unlink(bins.new)
    Path(bins.new).write_text("a program of somebody else")
    S.shell_link()
    assert not os.path.lexists(new), "nothing to link to"


def test_the_upgrade_writes_the_php_shims_again(mac, monkeypatch, tmp_path):
    """Only a comment in them says the name. sh reads a script while it runs it, so the file is replaced and never written over."""
    d = tmp_path / "shims"
    monkeypatch.setattr(phpdefault, "SHIM_DIR", d)
    for name in ("LAUNCH", "lc"):
        monkeypatch.setattr(S, name, {"LAUNCH": mac.folder, "lc": mac.lc}[name])
    monkeypatch.setattr(S, "disabled", lambda label: False)
    S.new_name()
    assert not d.exists(), "who does not use them does not get them"
    phpdefault.write_shims()
    fresh = {p.name: p.read_text() for p in d.iterdir()}
    code = lambda text: [ln for ln in text.splitlines() if not ln.startswith("# ")]
    for p in d.iterdir():
        p.write_text(p.read_text().replace("macpanel php", "lab php"))
        assert code(p.read_text()) == code(fresh[p.name])
    (d / "phpunit").write_text("mine")
    running = (d / "php").open()
    S.new_name()
    assert {p.name: p.read_text() for p in d.iterdir()} == fresh | {"phpunit": "mine"}
    assert "lab php shims" in running.read() and all(os.access(d / n, os.X_OK) for n in fresh)
    before = {p: p.stat().st_mtime_ns for p in d.iterdir()}
    S.new_name()
    assert before == {p: p.stat().st_mtime_ns for p in d.iterdir()}


def test_what_comes_back_from_an_old_backup_or_an_uninstall_keeps_running(mac, monkeypatch, tmp_path):
    """The definition of a task is put back as it was, with the old path, and named afterwards. An agent of MacPanel from that backup moves with the next upgrade."""
    task = {"Label": "com.lab.job.cadang", "ProgramArguments": [mac.bins.old, "backup", "run"], "StartInterval": 3600, "WorkingDirectory": str(tmp_path)}
    raw = plistlib.dumps(task)
    for name, v in {"LAUNCH": mac.folder, "lc": mac.lc, "LOGS": tmp_path / "logs", "SAVED": tmp_path / "saved-agents", "disabled": lambda label: False}.items():
        monkeypatch.setattr(S, name, v)
    monkeypatch.setattr(worker, "AGENTS", mac.folder)
    S.SAVED.mkdir()
    (S.SAVED / "com.lab.job.cadang.plist").write_bytes(raw)
    S.workers()
    assert mac.file("com.lab.job.cadang").read_bytes() == raw and mac.lc.jobs["com.lab.job.cadang"] == task and os.access(mac.bins.old, os.X_OK)
    assert worker.old_name("job") == {"cadang": [0]}
    mac.lc.calls.clear()
    S.new_name()
    assert mac.file("com.lab.job.cadang").read_bytes() == raw and not mac.lc.did("com.lab.job.cadang")
    assert mac.bins.new in mac.args(regproxy.LABEL)
    # the page Restore: the same task, stored switched off
    box = types.SimpleNamespace(paths=types.SimpleNamespace(deep=lambda p: p, swap=lambda x: x), raw={"scripts": {}})
    kept, _ = restorerun.Restore.safe_plist(box, {"id": task["Label"], "name": "cadang"}, task | {"WorkingDirectory": f"{restorerun.APPS_DIR}/toko"})
    assert kept["ProgramArguments"] == task["ProgramArguments"] and oldname.in_task(kept) == [0]


@pytest.mark.parametrize("script", ["backup.sh", "addsite.sh"])
@pytest.mark.parametrize("there", [("lab", "macpanel"), ("lab",)])
def test_the_scripts_prefer_the_new_name_and_live_with_the_old_one(tmp_path, script, there):
    line = next(ln for ln in (REPO / "cli" / script).read_text().splitlines() if ln.startswith("LAB="))
    d = tmp_path / "server/scripts"
    d.mkdir(parents=True)
    for n in there:
        (d / n).write_text("")
    (d / script).write_text(f'#!/bin/bash\nW="{tmp_path}/server"\n{line}\necho "$LAB"\n')
    out = subprocess.run(["/bin/bash", d / script], capture_output=True, text=True).stdout.strip()
    assert out == str(d / there[-1])


# ---------------------------------------------------------------- the tasks of the user


@pytest.mark.parametrize(
    ("line", "ours"),
    [
        ("/opt/homebrew/bin/lab backup run", True),
        ('"/opt/homebrew/bin/lab" sys disks', True),
        ("LAB=/opt/homebrew/bin/lab", True),
        ("lab site list", True),
        ("  out=$(lab service list --json)", True),
        ("sleep 5; lab nginx reload && echo ok", True),
        ("command -v lab >/dev/null || exit 0", True),
        ('"$HOME/MacPanel/server/scripts/lab" db dump toko', True),
        ("python3 ~/MacPanel/server/panel/cli/lab waf status", True),
        ("macpanel site list", False),
        ("/opt/homebrew/bin/macpanel backup run", False),
        ("# lab site list", False),
        ("curl https://panel.lab/api", False),
        ("curl https://toko.lab", False),
        ("cd ~/lab && ls", False),
        ("cat ~/Library/Logs/lab/cek.log", False),
        ("cp a /srv/lab/", False),
        ("echo lab rapi", False),
        ("ssh lab uptime", False),
        ("ssh -i kunci lab status", True),  # cannot be told apart from our command; it is only shown
        ("collab site list", False),
        ("lab mr list", False),  # GitLab
        ("lab-site list", False),
        ("matlab setup", False),
    ],
)
def test_lines_that_call_lab(bins, monkeypatch, line, ours):
    monkeypatch.setattr(oldname, "LINK", "/opt/homebrew/bin/lab")
    monkeypatch.setattr(oldname, "is_ours", lambda p: True)
    assert oldname.lines(f"#!/bin/zsh\n\n{line}\necho selesai\n") == ([3] if ours else [])


def test_the_name_of_gitlab_is_not_ours(bins, monkeypatch):
    """With the `lab` of GitLab in Homebrew, the bare name and that link run GitLab, and only our own path is ours."""
    bins.brew.unlink()
    bins.brew.write_text("gitlab")
    assert oldname.lines(f"lab site list\n{bins.brew} status\n/x/server/scripts/lab site list\n") == [3]
    bins.brew.unlink()
    bins.brew.symlink_to(bins.old)
    assert oldname.lines(f"lab site list\n{bins.brew} status\n/x/server/scripts/lab site list\n") == [1, 2, 3]


def test_the_commands_are_those_of_the_parser():
    subs = next(a for a in cli.build_parser()._actions if isinstance(a, argparse._SubParsersAction)).choices
    assert oldname.COMMANDS.split("|") == sorted(subs)


def test_the_list_names_the_tasks_and_changes_nothing(bins, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(worker, "info", lambda kind, n: ("terjadwal", "-", "0", "1"))
    monkeypatch.setattr(worker, "SCRIPTS", tmp_path / "tasks")
    monkeypatch.setattr(worker, "DISABLED", tmp_path / "off")
    worker.AGENTS.mkdir(parents=True)
    worker.SCRIPTS.mkdir()
    sh = worker.SCRIPTS / "cek.sh"
    sh.write_text(f"#!/bin/zsh\n{bins.brew} sys disks\n\necho x\nlab site list\n")

    def put(path, name, **kw):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(plistlib.dumps({"Label": f"com.lab.job.{name}", "StartInterval": 300, "LabSchedule": "every 5m", **kw}))

    put(worker.plist_path("job", "cek"), "cek", ProgramArguments=["/bin/zsh", str(sh)], LabScript=str(sh))
    put(worker.plist_path("job", "cadang"), "cadang", ProgramArguments=[bins.old, "backup", "run"])
    put(worker.plist_path("job", "bersih"), "bersih", ProgramArguments=[bins.new, "clean", "scan"])
    put(worker.disabled_path("job", "mati"), "mati", ProgramArguments=["/bin/zsh", "/x/mati.sh"], LabScript="/x/mati.sh", _script_text="lab site list\n")
    before = {p: p.read_bytes() for p in [sh, *worker.AGENTS.rglob("*.plist"), worker.disabled_path("job", "mati")]}
    worker.run("job", argparse.Namespace(act="list"))
    rows = {ln.split()[0]: ln.split("\t") for ln in capsys.readouterr().out.splitlines()[1:]}
    assert rows["cek"][2] == "GAGAL, masih memanggil lab: baris 2, 5" and rows["mati"][2] == "GAGAL, masih memanggil lab: baris 1"
    assert rows["cadang"][2] == "GAGAL, masih memanggil lab: perintahnya" and len(rows["bersih"]) == 2
    assert worker.old_name("job") == {"cadang": [0], "cek": [2, 5], "mati": [1]}
    worker.health()
    assert {t["name"]: t["old"] for t in json.loads(capsys.readouterr().out)["tasks"]} == {"cadang": True, "cek": True, "bersih": False}, "one that is switched off does not fail"
    assert before == {p: p.read_bytes() for p in before}


def test_what_is_left_to_do_after_an_update(bins, tmp_path, monkeypatch, capsys):
    """`macpanel setup old-name`: install.sh puts these lines in its last list, and nothing when there are none."""
    monkeypatch.setattr(worker, "DISABLED", tmp_path / "off")
    monkeypatch.setattr(S, "LANG", "id")  # setup_cmd changes it for the whole process
    worker.AGENTS.mkdir(parents=True)
    a = argparse.Namespace(act="old-name", lang="en")
    assert S.setup_cmd(a) == 0 and capsys.readouterr().out == ""
    for name, args in {"cadang": [bins.old, "backup", "run"], "bersih": [bins.new, "clean", "scan"]}.items():
        (worker.AGENTS / f"com.lab.job.{name}.plist").write_bytes(plistlib.dumps({"Label": f"com.lab.job.{name}", "ProgramArguments": args}))
    sh = tmp_path / "antre.sh"
    sh.write_text("lab site list\n")
    (worker.AGENTS / "com.lab.worker.antre.plist").write_bytes(plistlib.dumps({"Label": "com.lab.worker.antre", "ProgramArguments": ["/bin/zsh", str(sh)], "LabScript": str(sh)}))
    S.setup_cmd(a)
    assert capsys.readouterr().out.splitlines() == [
        "worker 'antre' fails: it still calls lab (line 1), a name that ended in 1.13.0. Change lab to macpanel: the page Workers and cron of the panel, button Edit",
        "job 'cadang' fails: it still calls lab (its command), a name that ended in 1.13.0. Change lab to macpanel: macpanel job edit cadang --cmd \"...\"",
    ]


# ---------------------------------------------------------------- the words

SUBS = oldname.COMMANDS + r"|_\w+|-{1,2}\w[\w-]*|<\w+>|\.\.\."
SAID = re.compile(rf"(?<![\w./~$-])lab[`'\"]? +(?:{SUBS})(?![\w-])")
KEEP = {
    "CHANGELOG.md": "releases before 1.10.0 are history",
    "CHANGELOG.id.md": "the same",
    "cli/labcli/dnsroot/": "scripts of root: other words change their revision, and the panel would ask for the password of the Mac to install them again",
    "cli/labcli/tunroot/": "the same",
    "cli/labcli/oldname.py": "about the old name",
    "nginx/": "files the user can have changed: other words make every installer run say that there is a new version of them",
    "cli/tests/": "the tests name both",
}
LINES = {  # one line that stands word for word in nginx files that are already on a Mac; the WAF looks for exactly that line
    "cli/labcli/waf.py": 2,
    "internal/panelaccess/panelaccess.go": 1,
}


def test_no_text_tells_anybody_to_type_lab():
    files = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=REPO, capture_output=True, text=True, check=True).stdout.splitlines()
    read, seen = 0, {}
    for f in files:
        if f.startswith(tuple(KEEP)) or "_test.go" in f or ".test.ts" in f or not (REPO / f).is_file():
            continue
        try:
            text = (REPO / f).read_text()
        except UnicodeDecodeError:
            continue
        read += 1
        hits = [f"{f}:{i}: {ln.strip()[:120]}" for i, ln in enumerate(text.splitlines(), 1) if SAID.search(ln)]
        if hits and len(hits) != LINES.get(f, 0):
            seen[f] = hits
    assert read > 700, "the files are no longer found"
    assert not seen, "write macpanel instead:\n" + "\n".join(x for v in seen.values() for x in v)
    for f, n in LINES.items():
        assert len([1 for ln in (REPO / f).read_text().splitlines() if SAID.search(ln)]) == n, f


NAMED = {  # the only places that tell people about the old name
    "docs/guide/09-perintah-lab.md": 1,
    "docs/guide/en/09-perintah-lab.md": 1,
    "docs/USAGE.md": 1,
    "docs/USAGE.en.md": 1,
    "README.md": 2,
    "ui/src/i18n/locales/parts/dev.id.ts": 1,
    "ui/src/i18n/locales/parts/dev.en.ts": 1,
    "ui/src/i18n/locales/parts/server.id.ts": 1,  # the alert about such a task
    "ui/src/i18n/locales/parts/server.en.ts": 1,
}


def test_the_word_itself_is_only_where_the_old_name_is_explained():
    """`lab` without a command after it: in the guide, the documents, the dictionaries of the interface, and the errors of the panel. .lab is the domain suffix."""
    word, seen = re.compile(r"(?<![\w./~$*-])lab(?![\w-]|\.\w)"), {}
    texts = [p for d in ("docs/guide", "docs/guide/en", "ui/src/i18n/locales", "ui/src/i18n/locales/parts") for p in sorted((REPO / d).glob("*.*"))]
    texts += [REPO / x for x in ("docs/USAGE.md", "docs/USAGE.en.md", "docs/DESIGN.md", "docs/DESIGN.en.md", "README.md", "SECURITY.md", "CONTRIBUTING.md", "internal/core/errtexts.go")]
    assert len(texts) > 80
    for p in texts:
        lines = p.read_text().splitlines()
        if p.suffix == ".ts":
            lines = [m[1] for ln in lines if (m := re.match(r'\s*"[\w.-]+": (.*)', ln))]
        if p.suffix == ".go":
            lines = [ln for ln in lines if not ln.lstrip().startswith("//")]
        if n := sum(bool(word.search(ln)) for ln in lines):
            seen[str(p.relative_to(REPO))] = n
    assert seen == NAMED


def test_the_runs_on_github_only_call_a_name_that_is_there():
    """The job that starts from the last release has a version without `macpanel` until its update is done; dns.sh has no installation at all and brings its own."""
    job = (REPO / ".github/workflows/selfupdate.yml").read_text().split("from-last-release:")[1]
    before, after = job.split("- name: The service runs under the new name")
    assert not re.search(r"^\s*(?:.*\| *)?(?:macpanel|lab) ", before, re.M) and before.count('"$CMD" ') == 4
    assert "macpanel setup upgrade" in after
    text = (REPO / ".github/e2e/dns.sh").read_text()
    assert 'macpanel() { python3 cli/macpanel "$@"; }' in text and not re.search(r"^\s*lab\b", text, re.M)
    assert '["lab"' not in (REPO / ".github/e2e/crud.py").read_text() and "cli/lab " not in (REPO / "scripts/deploy.sh").read_text()


def test_the_chapter_kept_its_address():
    """Links to #/dokumen/09-perintah-lab are in bookmarks and in older answers of the panel."""
    for folder, title in (("docs/guide", "# Perintah macpanel"), ("docs/guide/en", "# macpanel commands")):
        assert (REPO / folder / "09-perintah-lab.md").read_text().startswith(title + "\n")
