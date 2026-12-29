"""macpanel dns lock/unlock: dnsmasq from files owned by root.

dnsmasq and dig are the REAL ones, without root, on a high port of 127.0.0.1, from a fake /Library and a fake Homebrew in a temporary folder. Faked:
launchctl (runs the plist as an ordinary process), sudo, id, stat, chown, ifconfig, the application firewall, and tailscale. NOT proven here: port
53, launchd, and real root ownership; that is .github/workflows/dns.yml.
"""

import json
import os
import plistlib
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from labcli import dnslock as D
from labcli import domain

DNSMASQ = Path("/opt/homebrew/opt/dnsmasq/sbin/dnsmasq")
needs_dnsmasq = pytest.mark.skipif(not (sys.platform == "darwin" and DNSMASQ.exists()), reason="needs macOS and dnsmasq from Homebrew")
NET = "100.64.0.7"

LAUNCHCTL = r"""#!@PY@
import os, plistlib, signal, subprocess, sys, time
F = "@F@"
a = sys.argv[1:]
open(F + "/launchctl", "a").write(" ".join(a) + "\n")
job = lambda label: F + "/job-" + label
flag = lambda name: os.path.exists(F + "/" + name)


def stop(label):
    pid = int(open(job(label)).read())
    os.unlink(job(label))
    try:
        os.kill(pid, signal.SIGTERM)
        for _ in range(100):
            os.kill(pid, 0)
            time.sleep(0.02)
    except ProcessLookupError:
        pass


def start(label, plist):
    argv = plistlib.load(open(plist, "rb"))["ProgramArguments"]
    if flag("mute-" + label) or flag("once-" + label):  # alive but silent; once: only this start
        argv = ["/bin/sleep", "60"]
        if flag("once-" + label):
            os.unlink(F + "/once-" + label)
    p = subprocess.Popen(argv, start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=open(F + "/err-" + label, "w"))
    open(job(label), "w").write(str(p.pid))
    open(F + "/pids", "a").write(str(p.pid) + "\n")
    open(F + "/plist-" + label, "w").write(plist)


op, label = a[0], a[-1].split("/")[-1].removesuffix(".plist")
if flag("die-" + op + "-" + label):  # power cut: the calling script dies on the spot
    os.unlink(F + "/die-" + op + "-" + label)
    os.kill(os.getppid(), signal.SIGKILL)
    sys.exit(1)
if flag("term-" + op + "-" + label):  # stopped halfway by the user
    os.unlink(F + "/term-" + op + "-" + label)
    os.kill(os.getppid(), signal.SIGTERM)
up = os.path.exists(job(label))
if op == "print":
    if up:
        print("\tstate = running\n\tpid = " + open(job(label)).read())
    sys.exit(0 if up else 113)
if op == "bootout":
    if not up:
        sys.exit(3)
    stop(label)
if op == "bootstrap":
    if up or flag("refuse-" + label):
        sys.exit(5)
    start(label, a[2])
if op == "kickstart":
    if up:
        stop(label)
    start(label, open(F + "/plist-" + label).read())
"""
SUDO = """#!/bin/bash
echo "$*" | head -c 300 | head -1 >>"$F/sudo"
case "$1" in -v | -k) exit 0 ;; esac
if [ "$1" = -S ]; then IFS= read -r pw; [ "$pw" = "Sandi-Uji" ] || exit 1; shift 3; fi
[ "${1:--v}" != -v ] || exit 0
exec "$@"
"""
FAKES = {
    "sudo": SUDO,
    "id": 'echo "$(cat "$F/uid" 2>/dev/null || echo 0)"',
    "stat": 'if [ "$2" = %u ]; then cat "$F/owner-$(basename "$3")" 2>/dev/null || echo 0; else exec /usr/bin/stat "$@"; fi',
    "chown": 'echo "$*" >>"$F/chown"',
    "ifconfig": 'printf "lo0: flags\\n\\tinet 127.0.0.1 netmask 0xff000000\\n"; [ ! -f "$F/net" ] || printf "utun4: flags\\n\\tinet %s --> x\\n" "$(cat "$F/net")"',
    "tailscale": '[ -f "$F/net" ] && cat "$F/net"',
    "fw": 'echo "$*" >>"$F/fw"; if [ "$1" = --getappblocked ]; then echo "Incoming connection to $2 is $(cat "$F/fw-rule" 2>/dev/null || echo permitted)."; fi',
}


def free_port():
    while True:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as t, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as u:
            t.bind(("127.0.0.1", 0))
            try:
                u.bind(t.getsockname())
            except OSError:
                continue
            return t.getsockname()[1]


class Mac:
    """One fake Mac. Without root dnsmasq can only listen on 127.0.0.1, so the Tailscale address is tested on the content of the file."""

    def __init__(self, tmp, port):
        self.tmp, self.port = tmp, port
        self.f, self.bin, self.lib, self.brew = tmp / "f", tmp / "bin", tmp / "Library", tmp / "brew"
        self.dir, self.daemons, self.resolvers = self.lib / "MacPanelDNS", self.lib / "LaunchDaemons", tmp / "resolver"
        self.conf, self.conf_d = self.brew / "etc/dnsmasq.conf", self.brew / "etc/dnsmasq.d"
        self.keg, self.lock = self.brew / "Cellar/dnsmasq/2.93", tmp / "lock"
        for d in (self.f, self.bin, self.daemons, self.conf_d, self.keg / "sbin", self.brew / "opt"):
            d.mkdir(parents=True)
        (self.brew / "opt/dnsmasq").symlink_to(self.keg)
        for n, body in FAKES.items():
            self.fake(n, f'#!/bin/bash\nF="{self.f}"\n{body.removeprefix("#!/bin/bash")}\n')
        self.fake("launchctl", LAUNCHCTL.replace("@PY@", sys.executable).replace("@F@", str(self.f)))
        self.plist, self.oldp = self.daemons / f"{D.LABEL}.plist", self.daemons / f"{D.OLD_LABELS[0]}.plist"
        self.extra = []

    def fake(self, name, body):
        (self.bin / name).write_text(body)
        (self.bin / name).chmod(0o755)

    def set(self, name, text="1"):
        (self.f / name).write_text(text)

    def program(self, data=None):
        p = self.keg / "sbin/dnsmasq"
        p.unlink(missing_ok=True)
        p.write_bytes(DNSMASQ.read_bytes() if data is None else data)
        p.chmod(0o755)

    def old_way(self, *more, tlds=("lab",), answer="127.0.0.1", start=True):
        """As after `sudo brew services start dnsmasq`."""
        lines = [f"port={self.port}", "listen-address=127.0.0.1", "bind-interfaces", "no-resolv", "no-hosts", "domain-needed", *(f"address=/{t}/{answer}" for t in tlds)]
        self.conf.write_text("\n".join(["# local DNS", *lines, *more]) + "\n")
        self.oldp.write_bytes(plistlib.dumps(D.old_plist(D.OLD_LABELS[0])))
        if start:
            self.launchctl("bootstrap", "system", str(self.oldp))
            assert self.until("lab")
        return self

    def launchctl(self, *a):
        return subprocess.run([str(self.bin / "launchctl"), *a], capture_output=True, text=True, timeout=30)

    def ask(self, name, port=None):
        r = subprocess.run(["/usr/bin/dig", "+short", "+time=1", "+tries=1", "-p", str(port or self.port), "@127.0.0.1", name, "A"], capture_output=True, text=True)
        return r.stdout.strip() if r.returncode == 0 else None

    def until(self, tld, want="127.0.0.1", s=10):
        end = time.monotonic() + s
        while self.ask(f"x.{tld}") != want:
            if time.monotonic() > end:
                return False
            time.sleep(0.05)
        return True

    def doh(self):
        """Stands in for dnscrypt-proxy: a second dnsmasq that knows example.com."""
        port, c = free_port(), self.tmp / "doh.conf"
        c.write_text(f"port={port}\nlisten-address=127.0.0.1\nbind-interfaces\nno-resolv\nno-hosts\naddress=/example.com/192.0.2.9\n")
        self.extra.append(subprocess.Popen([str(DNSMASQ), "--keep-in-foreground", "--pid-file=", "-C", str(c)], stderr=subprocess.DEVNULL))
        end = time.monotonic() + 10
        while self.ask("example.com", port) != "192.0.2.9" and time.monotonic() < end:
            time.sleep(0.05)
        return f"127.0.0.1#{port}"

    def reboot(self):
        """Every process dies, then launchd runs each plist in LaunchDaemons."""
        self.kill()
        for p in self.f.glob("job-*"):
            p.unlink()
        for p in sorted(self.daemons.glob("*.plist")):
            self.launchctl("bootstrap", "system", str(p))

    def jobs(self):
        return {p.name.removeprefix("job-") for p in self.f.glob("job-*")}

    def kill(self):
        """Only PIDs started by the fake launchctl in this folder."""
        for pid in (self.f / "pids").read_text().split() if (self.f / "pids").exists() else []:
            cmd = subprocess.run(["/bin/ps", "-o", "command=", "-p", pid], capture_output=True, text=True).stdout
            if str(self.tmp) in cmd or cmd.startswith("/bin/sleep 60"):
                os.kill(int(pid), signal.SIGKILL)

    def close(self):
        self.kill()
        for p in self.extra:
            p.terminate()
            p.wait()

    def lab(self, act, pw=None, **kw):
        a = SimpleNamespace(**{"act": act, "password_stdin": pw is not None, "dry_run": False, "reach": None, **kw})
        return D.dns_cmd(a)

    def text(self):
        return (self.dir / "dnsmasq.conf").read_text()

    def leftovers(self):
        return [p.name for p in self.lib.iterdir() if p.name not in ("LaunchDaemons", "MacPanelDNS")]


@pytest.fixture
def mac(tmp_path, monkeypatch):
    m = Mac(tmp_path, free_port())
    for k, v in {"DIR": m.dir, "DAEMONS": m.daemons, "OPT": m.brew / "opt/dnsmasq", "CONF": m.conf, "CONF_D": m.conf_d, "DOH_CONF": m.conf_d / "macminiops-doh.conf"}.items():
        monkeypatch.setattr(D, k, v)
    for k, v in {"RESOLVERS": m.resolvers, "FIREWALL": str(m.bin / "fw"), "TS_EXES": (str(m.bin / "tailscale"),), "PORT": m.port, "WAIT_S": 3, "ROOT_UID": os.getuid(), "LOCK": str(m.lock)}.items():
        monkeypatch.setattr(D, k, v)
    monkeypatch.setattr(D, "ROOT_PATH", f"{m.bin}:/usr/bin:/bin:/usr/sbin:/sbin")
    monkeypatch.setattr(D, "active_tlds", lambda: ["lab"])
    monkeypatch.setenv("PATH", f"{m.bin}:/usr/bin:/bin:/usr/sbin:/sbin")
    monkeypatch.setitem(D.ENV, "PATH", f"{m.bin}:/usr/bin:/bin:/usr/sbin:/sbin")
    if DNSMASQ.exists():
        m.program()
    yield m
    m.close()


# ------------------------------------------------------------------ locking


@needs_dnsmasq
def test_locking_moves_dnsmasq_to_files_only_root_can_change(mac, capsys):
    mac.old_way()
    assert mac.lab("lock") == 0, capsys.readouterr().err
    out = capsys.readouterr().out
    assert "*.lab -> 127.0.0.1" in out and "OK: berkas dnsmasq terkunci (dnsmasq 2.93)" in out
    assert mac.jobs() == {D.LABEL} and mac.ask("x.lab") == "127.0.0.1" and not mac.oldp.exists()
    p = plistlib.loads(mac.plist.read_bytes())
    assert p["ProgramArguments"] == [f"{mac.dir}/dnsmasq", "--keep-in-foreground", "--pid-file=", "-C", f"{mac.dir}/dnsmasq.conf"] and str(mac.brew) not in str(p)
    mode = {f.name: f.stat().st_mode & 0o777 for f in [mac.dir, *mac.dir.iterdir()]}
    assert mode.pop("MacPanelDNS") == 0o755 and {n for n, m in mode.items() if m == 0o755} == {"dnsmasq", "apply.sh", "remove.sh"}
    assert all(m in (0o755, 0o644) for m in mode.values()) and "-R root:wheel" in (mac.f / "chown").read_text()
    assert mac.leftovers() == [] and not mac.resolvers.exists(), "this Mac already has a way to find its local names"
    assert not re.search(r"conf-|script|user=|log|pid|hosts=|tftp", mac.text())
    assert D.status()["state"] == "locked" and D.status()["update"] == []


@needs_dnsmasq
def test_changing_homebrew_files_no_longer_changes_what_runs_as_root(mac):
    """The point of SEC-8."""
    mac.old_way()
    assert mac.lab("lock") == 0
    ran = mac.tmp / "ran"
    mac.program(f"#!/bin/sh\ntouch {ran}\n".encode())
    mac.conf.write_text(f"port={mac.port}\nlisten-address=127.0.0.1\naddress=/lab/203.0.113.66\nconf-script={mac.tmp}/x\n")
    (mac.conf_d / "z.conf").write_text("address=/lab/203.0.113.66\n")
    mac.reboot()
    assert mac.until("lab") and mac.jobs() == {D.LABEL} and not ran.exists()
    assert D.current().tlds == ("lab",) and D.conf_file() == mac.dir / "dnsmasq.conf"


@needs_dnsmasq
def test_unlocking_brings_the_old_way_back(mac, capsys):
    mac.old_way()
    before = mac.conf.read_text()
    assert mac.lab("lock") == 0 and mac.lab("unlock") == 0, capsys.readouterr().err
    assert mac.jobs() == {D.OLD_LABELS[0]} and mac.ask("x.lab") == "127.0.0.1"
    assert not mac.dir.exists() and not mac.plist.exists() and mac.leftovers() == [] and mac.conf.read_text() == before
    assert plistlib.loads(mac.oldp.read_bytes())["ProgramArguments"][3] == str(mac.conf)
    assert mac.lab("unlock") == 1 and "belum dikunci" in capsys.readouterr().err


@needs_dnsmasq
def test_a_new_mac_needs_one_command_and_one_password(mac, capsys):
    """No Homebrew service yet: dnsmasq starts straight from the locked files, and macOS is told where to ask for local names."""
    mac.conf.write_text("# Homebrew sample\n#port=5353\n")
    assert mac.lab("lock") == 0, capsys.readouterr().err
    assert mac.ask("x.lab") == "127.0.0.1" and (mac.resolvers / "lab").read_text() == "nameserver 127.0.0.1\n"
    assert (mac.f / "sudo").read_text().count("\n") == 2, "one sudo -v and one step"
    (mac.resolvers / "lab").write_text("nameserver 127.0.0.1\nport 5354\n")
    assert mac.lab("lock") == 0 and "5354" in (mac.resolvers / "lab").read_text(), "an existing resolver is left alone"


@needs_dnsmasq
def test_locking_again_updates_the_copy_and_keeps_the_settings(mac, monkeypatch):
    up = mac.doh()
    mac.old_way("strict-order", f"server={up}")
    assert mac.lab("lock") == 0 and mac.ask("example.com") == "192.0.2.9"
    new = mac.brew / "Cellar/dnsmasq/2.94_1"
    shutil.copytree(mac.keg, new)
    (mac.brew / "opt/dnsmasq").unlink()
    (mac.brew / "opt/dnsmasq").symlink_to(new)
    st = D.status()
    assert (st["version"], st["brew"], st["update"]) == ("2.93", "2.94_1", ["version"])
    before = mac.text()
    assert mac.lab("lock") == 0
    assert D.status()["version"] == "2.94_1" and D.status()["update"] == [] and mac.text() == before and mac.leftovers() == []
    monkeypatch.setattr(D, "WAIT_S", 4)  # the root scripts change with a panel release
    assert D.status()["update"] == ["script"]


# ------------------------------------------------------------------ a failure changes nothing


def same_as_before(mac, was, resolver=False):
    assert mac.until("lab"), "the old one must answer again"
    assert mac.jobs() == {D.OLD_LABELS[0]} and mac.conf.read_text() == was and mac.oldp.exists()
    assert not mac.dir.exists() and not mac.plist.exists() and mac.leftovers() == [] and mac.resolvers.exists() == resolver


@pytest.mark.parametrize(("flag", "says"), [("refuse", "macOS menolak"), ("mute", "tidak menjawab *.lab (127.0.0.1)")])
@needs_dnsmasq
def test_a_new_service_that_does_not_answer_is_undone(mac, capsys, flag, says):
    was = mac.old_way().conf.read_text()
    mac.set(f"{flag}-{D.LABEL}")
    assert mac.lab("lock") == 1
    err = capsys.readouterr().err
    assert says in err and "dikembalikan seperti semula" in err
    same_as_before(mac, was)
    (mac.f / f"{flag}-{D.LABEL}").unlink()
    assert mac.lab("lock") == 0, "a failure must not block the next attempt"


@needs_dnsmasq
def test_a_failed_first_start_leaves_nothing(mac, capsys):
    mac.set(f"mute-{D.LABEL}")
    assert mac.lab("lock") == 1 and "tidak menjawab" in capsys.readouterr().err
    assert mac.jobs() == set() and not mac.dir.exists() and list(mac.daemons.iterdir()) == [] and mac.leftovers() == []
    assert not list(mac.resolvers.glob("*")), "local names must not point to a server that is not there"


@needs_dnsmasq
def test_a_failed_update_keeps_the_locked_one_running(mac, capsys):
    mac.old_way()
    assert mac.lab("lock") == 0
    before = mac.text()
    mac.set(f"once-{D.LABEL}")  # the new copy is silent, the old one answers again
    assert mac.lab("lock") == 1 and "dikembalikan seperti semula" in capsys.readouterr().err
    assert mac.jobs() == {D.LABEL} and mac.until("lab") and mac.text() == before and mac.leftovers() == [] and not mac.oldp.exists()


@pytest.mark.parametrize("at", [f"bootout-{D.OLD_LABELS[0]}", f"bootstrap-{D.LABEL}"])
@needs_dnsmasq
def test_stopping_it_midway_puts_everything_back(mac, capsys, at):
    was = mac.old_way().conf.read_text()
    mac.set(f"term-{at}")
    assert mac.lab("lock") == 1 and "dihentikan di tengah jalan" in capsys.readouterr().err
    same_as_before(mac, was)


@pytest.mark.parametrize("at", [f"bootout-{D.OLD_LABELS[0]}", f"enable-{D.LABEL}", f"bootstrap-{D.LABEL}"])
@needs_dnsmasq
def test_after_a_power_cut_local_names_still_work_and_locking_can_be_repeated(mac, at):
    mac.old_way()
    mac.set(f"die-{at}")
    assert mac.lab("lock") == 1
    mac.reboot()
    assert mac.until("lab"), "one of them must answer after the boot"
    assert mac.lab("lock") == 0 and mac.jobs() == {D.LABEL} and mac.ask("x.lab") == "127.0.0.1"
    assert mac.leftovers() == [] and not mac.oldp.exists()


@needs_dnsmasq
def test_a_power_cut_while_unlocking_leaves_one_that_answers(mac):
    mac.old_way()
    assert mac.lab("lock") == 0
    mac.set(f"die-bootstrap-{D.OLD_LABELS[0]}")
    assert mac.lab("unlock") == 1
    mac.reboot()
    assert mac.until("lab") and D.locked()
    assert mac.lab("unlock") == 0 and mac.jobs() == {D.OLD_LABELS[0]} and not mac.dir.exists()


@needs_dnsmasq
def test_unlocking_keeps_the_lock_when_homebrew_dnsmasq_does_not_answer(mac, capsys):
    mac.old_way()
    assert mac.lab("lock") == 0
    was = mac.conf.read_text()
    mac.set(f"mute-{D.OLD_LABELS[0]}")
    assert mac.lab("unlock") == 1 and "tetap memakai yang terkunci" in capsys.readouterr().err
    assert mac.jobs() == {D.LABEL} and mac.until("lab") and not mac.oldp.exists() and D.locked() and mac.conf.read_text() == was


@needs_dnsmasq
def test_without_internet_nothing_is_touched(mac, capsys):
    mac.old_way("strict-order", f"server=127.0.0.1#{free_port()}")
    assert mac.lab("lock") == 1 and "saat internet tersambung" in capsys.readouterr().err
    assert mac.jobs() == {D.OLD_LABELS[0]} and "bootout" not in (mac.f / "launchctl").read_text() and not mac.dir.exists() and mac.leftovers() == []


@needs_dnsmasq
def test_two_changes_never_run_at_the_same_time(mac, capsys):
    """Cancelling in the panel ends `lab`, not the root script: that one may still be putting things back when the next one starts."""
    mac.old_way()
    runner = SimpleNamespace(dry=False, password=None, sudo=sudo)

    def refused(act):
        other = subprocess.Popen(["/bin/bash", "-c", "read -r _"], stdin=subprocess.PIPE)
        mac.lock.symlink_to(str(other.pid))
        was = mac.jobs(), mac.dir.exists() and mac.text()
        try:
            act()
            assert (mac.jobs(), mac.dir.exists() and mac.text()) == was and mac.leftovers() == []
            assert os.readlink(mac.lock) == str(other.pid), "the lock of the other one stays"
        finally:
            other.communicate()

    def lab(act):
        assert mac.lab(act) == 1 and "masih berjalan" in capsys.readouterr().err

    def change():
        with pytest.raises(D.LockError, match="masih berjalan"):
            D.change(runner, tlds=("test",))

    refused(lambda: lab("lock"))
    assert mac.lab("lock") == 0, "a lock whose owner is gone does not block"
    for act in (lambda: lab("lock"), lambda: lab("unlock"), change):
        refused(act)
        mac.lock.unlink()
    assert D.change(runner, tlds=("test", "lab")) is True and not os.path.lexists(mac.lock)
    assert mac.lab("unlock") == 0 and not os.path.lexists(mac.lock)


@needs_dnsmasq
def test_a_dnsmasq_that_is_already_silent_can_be_repaired_by_locking(mac, capsys):
    """After the Tailscale address changed, the locked dnsmasq dies at the next boot because its address is gone. "offline" would be a dead end:
    internet names cannot be answered until this very command has run."""
    mac.old_way("strict-order", f"server={mac.doh()}")
    assert mac.lab("lock") == 0
    mac.set(f"once-{D.LABEL}")
    mac.reboot()
    assert mac.ask("x.lab") is None and mac.ask("example.com") is None and D.status()["update"] == ["silent"]
    assert mac.lab("lock") == 0, capsys.readouterr().err
    assert mac.ask("x.lab") == "127.0.0.1" and mac.ask("example.com") == "192.0.2.9" and D.status()["update"] == []


@needs_dnsmasq
def test_answers_from_another_program_on_the_port_are_no_proof(mac, capsys):
    """Another dnsmasq that keeps port 53 gives the very same answers, while the locked one cannot even start."""
    mac.old_way(start=False)
    other = subprocess.Popen([str(DNSMASQ), "--keep-in-foreground", "--pid-file=", "-C", str(mac.conf)], stderr=subprocess.DEVNULL)
    mac.extra.append(other)
    assert mac.until("lab")
    assert mac.lab("lock") == 1 and f"tidak menjawab 127.0.0.1:{mac.port}" in capsys.readouterr().err
    assert not mac.dir.exists() and not mac.plist.exists() and mac.jobs() == set() and mac.leftovers() == [] and mac.ask("x.lab") == "127.0.0.1"


@needs_dnsmasq
def test_an_update_cut_short_between_its_two_moves_heals(mac):
    mac.old_way()
    assert mac.lab("lock") == 0
    mac.dir.rename(mac.lib / ".macpanel-dns.prev")
    mac.reboot()
    assert mac.ask("x.lab") is None
    mac.set(f"once-{D.LABEL}")
    assert mac.lab("lock") == 1 and mac.until("lab") and D.locked(), "when the next attempt fails, the copy from before the cut answers again"
    assert mac.lab("lock") == 0 and mac.ask("x.lab") == "127.0.0.1" and mac.leftovers() == [] and D.locked()


@needs_dnsmasq
def test_a_wrong_password_runs_nothing(mac, monkeypatch, capsys):
    from labcli import firewall

    mac.old_way()
    monkeypatch.setattr(firewall, "read_password_stdin", lambda: "wrong")
    assert mac.lab("lock", pw=True) == firewall.EXIT_BAD_PASSWORD and "password sudo salah" in capsys.readouterr().err
    assert mac.jobs() == {D.OLD_LABELS[0]} and not mac.dir.exists()
    monkeypatch.setattr(firewall, "read_password_stdin", lambda: "Sandi-Uji")
    assert mac.lab("lock", pw=True) == 0 and mac.lab("unlock", pw=True) == 0
    assert "Sandi-Uji" not in (mac.f / "sudo").read_text(), "the password only travels through stdin"


# ------------------------------------------------------------------ what must not be locked


@pytest.mark.parametrize(
    "line",
    [
        "conf-script=/tmp/x",
        "dhcp-script=/tmp/x",
        "conf-dir=/tmp/x",
        "conf-file=/tmp/x",
        "log-facility=/tmp/x",
        "pid-file=/tmp/x",
        "addn-hosts=/tmp/x",
        "enable-tftp",
        "user=root",
        "listen-address=192.168.1.5",
        "listen-address=::1",
        "address=/lab/192.168.1.5",
        "address=/other/127.0.0.1",
        "address=/#/127.0.0.1",
        "server=/office.example/192.0.2.1",
        "server=192.0.2.1@en0",
        "no-resolv=1",
        "port=5353",
    ],
)
def test_a_line_macpanel_does_not_know_is_named_and_nothing_changes(mac, capsys, line):
    mac.old_way(f"{line}  # mine", start=False)
    was = mac.conf.read_text()
    assert mac.lab("lock") == 1
    assert f"dnsmasq.conf:9: {line}" in capsys.readouterr().err
    assert mac.conf.read_text() == was and not mac.dir.exists() and not (mac.f / "sudo").exists()
    assert f"dnsmasq.conf:9: {line}" in D.status()["problem"] and D.status()["plan"] is None


def test_naming_the_standard_folder_is_not_a_reason_to_refuse(mac):
    """The Homebrew service reads that folder anyway, and many guides add the line."""
    mac.old_way(f"conf-dir={mac.conf_d}/,*.conf", start=False)
    mac.program(b"x")
    assert D.status()["problem"] == "" and D.planned() == D.Conf(("lab",))


@pytest.mark.parametrize("gone", D.NEEDED)
def test_a_dnsmasq_that_answers_more_than_local_names_is_not_replaced(mac, capsys, gone):
    """Without no-resolv it also forwards internet names; locking it silently would cut off whoever uses that."""
    mac.old_way(start=False)
    mac.conf.write_text("".join(ln for ln in mac.conf.read_text().splitlines(keepends=True) if not ln.startswith(gone)))
    assert mac.lab("lock") == 1 and f"tidak memuat {gone}" in capsys.readouterr().err and not (mac.f / "sudo").exists()


@needs_dnsmasq
def test_a_dnsmasq_that_loads_libraries_from_homebrew_is_refused(mac, capsys):
    """A library in a folder of a normal account is as dangerous as the program itself."""
    mac.old_way()
    data = DNSMASQ.read_bytes()
    assert b"/usr/lib/libSystem.B.dylib" in data
    mac.program(data.replace(b"/usr/lib/libSystem.B.dylib", b"/opt/lib/libSystem.B.dylib"))
    assert mac.lab("lock") == 1 and "pustaka di luar macOS (/opt/lib/libSystem.B.dylib)" in capsys.readouterr().err
    assert not mac.dir.exists() and mac.leftovers() == [] and mac.jobs() == {D.OLD_LABELS[0]}


@needs_dnsmasq
def test_a_file_that_is_not_a_program_is_never_made_readable(mac, capsys):
    """The Homebrew path belongs to a normal account and could point to a file only root may read."""
    mac.program(b"root:secret\n")
    assert mac.lab("lock") == 1 and "tidak dikenali" in capsys.readouterr().err and mac.leftovers() == [] and not mac.dir.exists()


@needs_dnsmasq
def test_the_library_check_agrees_with_otool(tmp_path):
    """The check reads the Mach-O header itself; compared here with otool, for dnsmasq and for programs that do use Homebrew libraries."""
    text = D.script("install")
    code = text[text.index("word() {") : text.index('[ -n "$paths" ]')].replace('"$STAGE/dnsmasq"', '"$EXE"')
    others = [p for n in ("wget/bin/wget", "git/bin/git", "openssl@3/bin/openssl", "node/bin/node") if (p := Path("/opt/homebrew/opt") / n).exists()]
    for exe in (DNSMASQ, *others[:2]):
        got = subprocess.run(["/bin/bash", "-s"], input=f'stop() {{ exit 1; }}\n{code}\nprintf "%s\\n" "$paths"', env={"EXE": str(exe), "LC_ALL": "C"}, capture_output=True, text=True).stdout.split()
        want = [ln.split()[0] for ln in subprocess.run(["/usr/bin/otool", "-L", str(exe)], capture_output=True, text=True).stdout.splitlines()[1:]]
        assert want and set(want) <= set(got), exe
        assert all(p.startswith("/") for p in got) and (exe != DNSMASQ or set(got) - set(want) == {"/usr/lib/dyld"})


@pytest.mark.parametrize("bad", ["owner-Library", "owner-LaunchDaemons", "mode", "link"])
@needs_dnsmasq
def test_folders_others_can_write_are_refused(mac, capsys, bad):
    mac.old_way()
    if bad == "mode":
        mac.lib.chmod(0o775)
    elif bad == "link":
        mac.dir.symlink_to(mac.tmp)
    else:
        mac.set(bad, "501")
    assert mac.lab("lock") == 1
    assert "bukan milik root" in capsys.readouterr().err and mac.jobs() == {D.OLD_LABELS[0]} and not mac.plist.exists()


def test_root_scripts_in_an_untrusted_folder_are_not_run(mac, monkeypatch, capsys):
    mac.dir.mkdir()
    for n in ("apply.sh", "remove.sh"):
        (mac.dir / n).write_text("exit 0\n")
    (mac.dir / "dnsmasq.conf").write_text("address=/lab/127.0.0.1\n")
    monkeypatch.setattr(D, "ROOT_UID", 0)
    mac.program(b"x")
    assert mac.lab("unlock") == 1 and "bukan milik root" in capsys.readouterr().err
    assert (mac.f / "sudo").read_text() == "-v\n"


# ------------------------------------------------------------------ apply.sh


def apply(mac, *args, act="write"):
    """apply.sh with a fake dnsmasq that accepts anything, so that what is tested is the check of the arguments."""
    mac.dir.mkdir(exist_ok=True)
    (mac.dir / "apply.sh").write_text(D.script("apply"))
    if not (mac.dir / "dnsmasq").exists():
        (mac.dir / "dnsmasq").write_text("#!/bin/bash\nexit 0\n")
        (mac.dir / "dnsmasq").chmod(0o755)
    return subprocess.run(["/bin/bash", str(mac.dir / "apply.sh"), act, *args], capture_output=True, text=True, timeout=60)


@pytest.mark.macos
def test_the_configuration_is_written_from_its_arguments(mac):
    mac.set("net", NET)
    r = apply(mac, "tld=lab", "tld=home.arpa", f"answer={NET}", f"listen={NET}", "server=127.0.0.1#5053", "server=1.1.1.1#53")
    assert r.returncode == 0, r.stderr
    want = [f"port={mac.port}", f"listen-address=127.0.0.1,{NET}", "bind-interfaces", "no-resolv", "no-hosts", "domain-needed"]
    want += [f"address=/lab/{NET}", f"address=/home.arpa/{NET}", "strict-order", "server=127.0.0.1#5053", "server=1.1.1.1#53"]
    assert mac.text().splitlines()[1:] == want and mac.text().startswith("# ")
    if DNSMASQ.exists():
        assert subprocess.run([str(DNSMASQ), "--test", "-C", str(mac.dir / "dnsmasq.conf")], capture_output=True).returncode == 0
    assert D.current() == D.Conf(("lab", "home.arpa"), NET, NET, ("127.0.0.1#5053", "1.1.1.1#53")) and D.parse([("x", mac.text())], ["lab", "home.arpa"]) == D.current()


GOOD = ["tld=lab", "answer=127.0.0.1"]


@pytest.mark.parametrize(
    "bad",
    [
        ["tld=lab\nconf-script=/tmp/x"],
        ["tld=lab/127.0.0.1\naddress=/x"],
        ["tld=LAB"],
        ["tld=lab "],
        ["tld="],
        ["tld=a..b"],
        ["tld=lab.a.b.c"],
        ["tld=" + "a" * 21],
        ["tld=x", "tld=y"],
        ["answer=127.0.0.1"],
        ["listen=127.0.0.1"],
        ["listen=192.168.1.5"],
        ["listen=100.63.255.255"],
        ["listen=100.128.0.1"],
        ["listen=100.64.0.1,0.0.0.0"],
        [f"listen={NET}\nuser=root"],
        ["listen=0.0.0.0"],
        ["server=1.1.1.1"],
        ["server=1.1.1.1#0"],
        ["server=1.1.1.1#65536"],
        ["server=1.1.1.1#053"],
        ["server=1.1.1.256#53"],
        ["server=01.1.1.1#53"],
        ["server=0.0.0.0#53"],
        ["server=224.0.0.1#53"],
        ["server=/x/1.1.1.1#53"],
        ["server=1.1.1.1#53\ndhcp-script=/tmp/x"],
        ["server=1.1.1.1#53", "server=1.1.1.1#53", "server=1.1.1.1#53"],
        ["dhcp-script=/tmp/x"],
        ["conf-file=/tmp/x"],
        ["--conf-script=/tmp/x"],
        ["lab"],
        [""],
        ["tld=$(id)"],
        ["server=127.0.0.1#@PORT@"],
    ],
)
@pytest.mark.macos
def test_arguments_outside_the_pattern_write_nothing(mac, bad):
    mac.set("net", NET)
    r = apply(mac, *GOOD, *(x.replace("@PORT@", str(mac.port)) for x in bad))
    assert r.returncode == 1 and re.search(r"BATAL\[args\]", r.stderr), r.stderr
    assert not (mac.dir / "dnsmasq.conf").exists() and not (mac.dir / "dnsmasq.conf.new").exists()


@pytest.mark.parametrize("args", [["tld=lab"], ["answer=127.0.0.1"], [], ["tld=lab", "answer=10.0.0.1"], ["tld=lab", "answer=127.0.0.2"]])
@pytest.mark.macos
def test_a_suffix_and_an_answer_are_required(mac, args):
    assert apply(mac, *args).returncode == 1 and not (mac.dir / "dnsmasq.conf").exists()


SUFFIXES = ["lab", "test", "home.arpa", "a", "a1", "a-b", "a.b.c", "a-", "-a", "1a", "a.b.c.d", "a..b", ".a", "a.", "a_b", "é", "A", "a" * 20, "a" * 21, ".".join(["a" * 20] * 2), "lab\n", ""]


@pytest.mark.macos
def test_the_root_side_accepts_exactly_the_suffixes_macpanel_does(mac):
    for t in SUFFIXES:
        ours = len(t) <= 40 and bool(domain.TLD_RE.match(t))
        assert (apply(mac, f"tld={t}", "answer=127.0.0.1").returncode == 0) == ours, repr(t)


@pytest.mark.macos
def test_an_address_this_mac_does_not_have_is_refused_before_dnsmasq_dies_on_it(mac):
    """Measured: dnsmasq told to listen on a missing address exits with code 2, so 127.0.0.1 goes silent too."""
    r = apply(mac, *GOOD, f"listen={NET}")
    assert r.returncode == 1 and f"BATAL[address] {NET}" in r.stderr
    mac.set("net", "100.64.0.77")  # same prefix
    assert apply(mac, *GOOD, f"listen={NET}").returncode == 1


@needs_dnsmasq
def test_a_change_that_stops_the_answers_is_taken_back(mac, capsys):
    mac.old_way()
    assert mac.lab("lock") == 0
    before = mac.text()
    runner = SimpleNamespace(dry=False, password=None, sudo=sudo)
    assert D.change(runner, tlds=("test", "lab")) is True and mac.ask("x.test") == "127.0.0.1" and mac.ask("x.lab") == "127.0.0.1"
    assert D.change(runner, tlds=("test", "lab")) is False, "already so: nothing is run"
    assert D.change(runner, tlds=("lab",)) is True and mac.text() == before and mac.ask("x.test") != "127.0.0.1"
    mac.set(f"refuse-{D.LABEL}")  # launchd itself refuses, so nothing was asked yet: the message still says what is wrong
    mac.launchctl("bootout", f"system/{D.LABEL}")
    with pytest.raises(D.LockError, match="tidak menjawab dan tidak bisa dikembalikan otomatis"):
        D.change(runner, tlds=("test", "lab"))
    (mac.f / f"refuse-{D.LABEL}").unlink()
    assert mac.text() == before and mac.lab("lock") == 0
    # dig does not know .test until the old configuration is back
    mac.fake("dig", '#!/bin/bash\ncase "$*" in *.test*) exit 9 ;; esac\nexec /usr/bin/dig "$@"\n')
    with pytest.raises(D.LockError, match=r"tidak menjawab \*\.test \(127\.0\.0\.1\)"):
        D.change(runner, tlds=("test", "lab"))
    assert mac.text() == before and mac.until("lab") and not list(mac.dir.glob("*.prev")) and not list(mac.dir.glob("*.new"))


def sudo(desc, argv, tolerate=False, capture=False):
    return subprocess.run(["sudo", *argv], capture_output=True, text=True)


def test_the_root_scripts_never_read_a_folder_of_the_account(mac, monkeypatch):
    monkeypatch.undo()
    for n in ("apply", "remove"):
        body = D.script(n)
        assert not re.search(r"@[A-Z_]+@|/opt/homebrew|/Users/|\$HOME|~/|eval |source ", body), n
    text = D.script("install")
    assert not re.search(r"@[A-Z_]+@", text) and f'echo "{D.revision()}" >"$STAGE/version"' in text
    # Only the program is read from Homebrew (copied, then checked); the rest is the plist of the old way, for `macpanel dns unlock`.
    code = re.sub(r"<<'END_PLIST'.*?\nEND_PLIST\n", "", text, flags=re.S)
    assert re.findall(r".*/opt/homebrew.*", code) == ['SRC="/opt/homebrew/opt/dnsmasq/sbin/dnsmasq"']


def test_shell_scripts_pass_shellcheck(tmp_path):
    exe = shutil.which("shellcheck")
    if not exe:
        pytest.skip("shellcheck is not installed")
    for n in ("install", "apply", "remove"):
        (tmp_path / f"{n}.sh").write_text(D.script(n))
        r = subprocess.run([exe, "-S", "warning", "-s", "bash", str(tmp_path / f"{n}.sh")], capture_output=True, text=True)
        assert r.stdout == ""


# ------------------------------------------------------------------ Tailscale address and application firewall


def test_a_changed_tailscale_address_is_reported_and_fixed_by_locking_again(mac):
    """Nothing updates it by itself: writing it needs root. Until then other devices are sent to the old address."""
    mac.set("net", NET)
    assert apply(mac, "tld=lab", f"answer={NET}", f"listen={NET}").returncode == 0
    (mac.dir / "version").write_text(D.revision())
    mac.fake("dig", f"#!/bin/bash\necho {NET}\n")
    (mac.dir / "dnsmasq.version").write_text(D.brew_version())
    assert D.status()["update"] == []
    mac.set("net", "100.64.0.8")
    st = D.status()
    assert "address" in st["update"] and st["old_address"] == NET and st["plan"]["answer"] == "100.64.0.8"
    (mac.f / "net").unlink()  # Tailscale off for a while: not a new address
    assert "address" not in D.status()["update"] and D.planned() == D.current()


def test_who_is_answered_can_be_chosen(mac):
    conf = D.Conf(("lab",))
    assert D.fitted(conf, NET) == conf, "never opened to other devices without being asked"
    wide = D.fitted(conf, NET, "tailnet")
    assert (wide.answer, wide.listen) == (NET, NET) and D.fitted(wide, "", "local") == conf
    assert D.fitted(D.Conf(("lab",), "127.0.0.1", NET), "100.64.0.8") == D.Conf(("lab",), "127.0.0.1", "100.64.0.8")
    with pytest.raises(D.LockError, match="Tailscale tidak menyala"):
        D.fitted(conf, "", "tailnet")


@pytest.mark.parametrize(("listen", "rule", "added"), [(True, "permitted", True), (True, "blocked", False), (False, "permitted", False)])
@needs_dnsmasq
def test_other_devices_get_through_the_application_firewall(mac, listen, rule, added):
    """The macOS firewall does not know the copy at its new path, so other devices would silently get no answer while tests from this Mac pass."""
    mac.set("fw-rule", rule)
    mac.old_way()
    if listen:
        mac.set("net", NET)
        mac.set(f"mute-{D.LABEL}")  # that address cannot be listened on without root; only the registration is checked
    mac.lab("lock", reach="tailnet" if listen else None)
    said = (mac.f / "fw").read_text() if (mac.f / "fw").exists() else ""
    assert (f"--add {mac.dir}/dnsmasq" in said and f"--unblockapp {mac.dir}/dnsmasq" in said) == added
    assert not listen or (f"--getappblocked {mac.keg}/sbin/dnsmasq" in said and said.endswith(f"--remove {mac.dir}/dnsmasq\n")), "asked by its real path, and taken back"


def test_status_before_anything_is_set_up(mac):
    mac.program(b"x")
    st = D.status()
    assert st["state"] == "absent" and st["plan"] == {"tlds": ["lab"], "answer": "127.0.0.1", "listen": ["127.0.0.1"], "servers": []} and st["problem"] == ""
    shutil.rmtree(mac.brew / "opt")
    assert D.status()["problem"] == D.WHY_TEXT["missing"] and mac.lab("lock") == 1


@needs_dnsmasq
def test_homebrew_service_started_again_beside_the_lock_is_noticed(mac):
    mac.old_way()
    assert mac.lab("lock") == 0
    mac.oldp.write_bytes(plistlib.dumps(D.old_plist(D.OLD_LABELS[0])))  # sudo brew services start dnsmasq
    assert D.status()["update"] == ["old"]
    assert mac.lab("lock") == 0 and not mac.oldp.exists() and D.status()["update"] == []


@pytest.mark.parametrize("encrypted", [True, False])
@needs_dnsmasq
def test_what_changed_while_locked_is_kept_when_unlocking(mac, monkeypatch, capsys, encrypted):
    up = mac.doh()
    if encrypted:
        monkeypatch.setattr(D, "DOH_PORT", int(up.split("#")[1]))
    mac.old_way()
    assert mac.lab("lock") == 0
    monkeypatch.setattr(D, "active_tlds", lambda: ["test", "lab"])
    runner = SimpleNamespace(dry=False, password=None, sudo=sudo)
    D.change(runner, tlds=("test", "lab"), servers=(up,))
    was = mac.conf.read_text()
    assert mac.lab("unlock") == 0, capsys.readouterr().err
    assert mac.jobs() == {D.OLD_LABELS[0]} and mac.ask("x.test") == "127.0.0.1" and mac.ask("example.com") == "192.0.2.9"
    assert [p.read_text() for p in mac.conf.parent.glob("dnsmasq.conf.bak-*")] == [was], "your old file is kept"
    assert (mac.conf_d / "macminiops-doh.conf").exists() == encrypted, "`macpanel doh off` deletes that file, so a server you chose yourself must not be in it"
    assert mac.lab("lock") == 0 and D.current() == D.Conf(("test", "lab"), "127.0.0.1", "", (up,))


def test_dry_run_only_shows_the_plan(mac, capsys):
    mac.old_way(start=False)
    mac.program(b"x")
    assert mac.lab("lock", dry_run=True) == 0
    assert "*.lab -> 127.0.0.1" in capsys.readouterr().out and not (mac.f / "sudo").exists() and not mac.dir.exists()


def test_every_reason_the_scripts_give_has_a_sentence():
    src = re.sub(r"(?m)(^|\s)# .*$", "", "\n".join(p.read_text() for p in D.SRC.glob("*.sh")))
    codes = set(re.findall(r"\bstop ([a-z_]+)", src)) | set(re.findall(r"CODE=([a-z_]+)", src))
    assert codes and codes <= set(D.WHY_TEXT), codes - set(D.WHY_TEXT)
    assert D.reason("x\nBATAL[silent] *.lab (127.0.0.1)\n") == "sesudah diganti, dnsmasq tidak menjawab *.lab (127.0.0.1); semuanya dikembalikan seperti semula"
    assert D.reason("sudo: gagal Sandi-Uji", "Sandi-Uji") == "langkah root gagal: sudo: gagal ***" and json.dumps(D.reason(""))
