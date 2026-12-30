"""The "All apps" coverage (TUN). The root scripts are really run by /bin/bash, but as a normal account in a temporary folder, with a fake route,
netstat, sudo, launchctl and mihomo core: no route, DNS or service of this machine is touched."""

import contextlib
import hashlib
import json
import os
import plistlib
import re
import shutil
import signal
import subprocess
import tarfile
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from labcli import mihomo, proxyacct, tun, warp, warpfull
from labcli import proxysrc as P

FAKES = {
    "id": "echo 0",
    "chown": 'echo "$*" >>"$F/chown"',
    "sw_vers": "echo 27.3",
    "uname": "echo arm64",
    # Like `pkill -KILL -U 0 -x macpanel-tun` on a real machine, but only for the fake core of this test.
    "pkill": '[ "$*" != "-KILL -U 0 -x macpanel-tun" ] || /usr/bin/pkill -KILL -f "^/bin/bash ${F%/f}/Library/MacPanelTun/macpanel-tun "; :',
    "sudo": 'shift 3; exec "$@"',  # -n -u nobody <command>
    "stat": 'if [ "$2" = %u ]; then n=$(basename "$3"); [ -f "$F/owner-$n" ] && cat "$F/owner-$n" || echo 0; else /usr/bin/stat "$@"; fi',
    "pgrep": '[ "$*" = "-x dnscrypt-proxy" ] && [ -f "$F/doh" ] && echo 77',
    "ps": 'case "$*" in *"uid= -p 77"*) echo "  501" ;; *) exec /bin/ps "$@" ;; esac',
    "launchctl": 'echo "$*" >>"$F/launchctl"; [ "$1" != print ]',
    "netstat": '[ "$3" = inet ] && { echo "default 10.9.9.9 UGScIg en1"; [ -f "$F/gw" ] && echo "default $(cat "$F/gw") UGScg en1"; }; exit 0',
    "scutil": 'sed "s/^/  nameserver[0] : /" "$F/dns"',
    "curl": """case "$*" in
  *--socks5-hostname*) cat "$F/conn" ;;
  *40399*) cat "$F/seen" ;;
  *ghcr.io*) while [ "$1" != -o ]; do shift; done; cp "$F/bottle" "$2" ;;
  *) n=$(cat "$F/late" 2>/dev/null || echo 0)
    if [ "$n" -gt 0 ]; then echo $((n - 1)) >"$F/late"; echo 000; exit 7; fi
    [ -s "$F/tun" ] || [ -f "$F/warpif" ] && cat "$F/inet" || echo 000 ;;
esac""",
    "route": """shift; op=$1; shift
if [ "$op" = get ] && [ -f "$F/hang" ]; then
  n=$(cat "$F/hang"); [ "$n" = 1 ] && rm -f "$F/hang" || echo $((n - 1)) >"$F/hang"
  exec sleep 60
fi
up() { [ -s "$F/tun" ] && kill -0 "$(cat "$F/tun")" 2>/dev/null; }
case $op in
  add) if grep -qxF -e "$*" "$F/routes"; then echo "route: writing to routing socket: File exists"; else echo "$*" >>"$F/routes"; echo "add net $*"; fi ;;
  delete) grep -vxF -e "$*" -e "-reject $*" "$F/routes" >"$F/r.new"; mv "$F/r.new" "$F/routes" ;;
  get)
    case "$*" in
      100.100.100.100) up && [ -f "$F/tsif-after" ] && i=$(cat "$F/tsif-after") || i=$(cat "$F/tsif" 2>/dev/null || echo utun0) ;;
      -inet6*) if [ -f "$F/six" ]; then i=$(cat "$F/six"); else i=lo0; fi ;;
      *) if [ -f "$F/warpif" ]; then i=$(cat "$F/warpif"); elif up; then i=utun233; elif grep -q -- "-reject" "$F/routes"; then i=lo0; else i=$(cat "$F/iface"); fi ;;
    esac
    echo "  interface: $i" ;;
esac""",
}
CORE = """#!/bin/bash
F="@F@"
case "$*" in *check/config.json*) exec sleep 30 ;; esac
[ -f "$F/nostart" ] && exit 1
echo $$ >"$F/tun"
trap 'rm -f "$F/tun"; exit 0' TERM
while :; do sleep 0.1; done
"""
WNET = "-inet -net 162.159.192.0/21 192.168.0.1"  # the WARP entry point
SIX = "-reject -inet6 -net 2000::/3 ::1"  # apps must know at once that there is no IPv6, so that they fall back to IPv4
PATIENCE = 4  # multiplier for time limits: it only decides when a test gives up, not how long a passing test takes. A busy Mac needs more than 15 seconds
FENCE = ["-reject -inet -net 0.0.0.0/1 127.0.0.1", "-reject -inet -net 128.0.0.0/1 127.0.0.1", "-reject -inet6 -net ::/1 ::1", "-reject -inet6 -net 8000::/1 ::1"]


class Root:
    """The root side in a temporary folder."""

    def __init__(self, tmp):
        self.f, self.dir, self.bin = tmp / "f", tmp / "Library" / "MacPanelTun", tmp / "bin"
        for d in (self.f, self.bin, self.dir.parent):
            d.mkdir(parents=True)
        for n, body in FAKES.items():
            (self.bin / n).write_text(f'#!/bin/bash\nF="{self.f}"\n{body}\n')
            (self.bin / n).chmod(0o755)
        self.set(conn="204", seen="400", inet="204", gw="192.168.0.1", dns="1.1.1.1", iface="en1", routes="")
        self.core = CORE.replace("@F@", str(self.f)).encode()
        self.over = {"PATH": f"{self.bin}:/usr/bin:/bin:/usr/sbin:/sbin", "DIR": str(self.dir), "PLIST": str(tmp / "daemon.plist"), "LOCAL": str(tmp / "mihomo")}
        self.over |= {"TRIAL": "5", "GRACE": "2", "PROBE": "1", "SETTLE": "1", "FUSE": "2", "HANG": "60"}
        self.proc, self.procs = None, []

    def set(self, **kw):
        for k, v in kw.items():
            (self.f / k.replace("_", "-")).write_text(v + "\n" if v else "")

    def put(self):
        """The folder contents as they are after installation."""
        for d in ("run", "box"):
            (self.dir / d).mkdir(parents=True)
        for n in ("tun", "stop", "remove"):
            (self.dir / f"{n}.sh").write_text(tun._part(f"{n}.sh", self.over))
        (self.dir / "macpanel-tun").write_bytes(self.core)
        (self.dir / "macpanel-tun").chmod(0o755)
        (self.dir / "core.sha256").write_text(hashlib.sha256(self.core).hexdigest() + "\n")
        (self.dir / "events.log").write_text("")
        (self.dir / "box" / "request").write_text("")
        return self

    def ask(self, act, port=40300, strict=False, eps=(), **kw):
        (self.dir / "box" / "request").write_text(tun.request_text(act, port, strict, eps, **kw))

    def start(self):
        self.proc = subprocess.Popen(["/bin/bash", str(self.dir / "tun.sh"), "run"], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        self.procs.append(self.proc)
        return self

    def trial(self, **kw):
        self.ask("trial", **kw)
        return self.start().wait("trial")

    def status(self):
        try:
            return json.loads((self.dir / "box" / "status.json").read_text())
        except (OSError, ValueError):
            return {}

    def wait(self, state, reason=None, s=15):
        end = time.monotonic() + s * PATIENCE
        while time.monotonic() < end:
            st = self.status()
            if st.get("state") == state and reason in (None, st["reason"]):
                return self
            time.sleep(0.05)
        raise AssertionError(f"menunggu {state}/{reason}, dapat {self.status()}; log: {(self.dir / 'events.log').read_text()}")

    def routes(self):
        return (self.f / "routes").read_text().split("\n")[:-1]

    def tun_pid(self):
        f = self.f / "tun"
        return int(f.read_text()) if f.exists() and f.read_text().strip() else 0

    def clean(self):
        """The network is as it was and no core process is left behind."""
        pid = self.tun_pid()
        if pid:  # dead, or only waiting to be reaped by its stuck parent
            assert subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()[:1] in ("", "Z")
        assert self.routes() == []
        return True

    def ended(self, s=10):
        assert self.proc.wait(s * PATIENCE) == 0, self.proc.stderr.read()
        return self

    def kill(self):
        """Like launchd when a job dies: its whole process group is killed. Also when the supervisor died earlier: the core and other children still live in
        the same group (regression 2026-12-24: every test with a frozen service left one fake core process behind)."""
        for p in self.procs:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(p.pid, signal.SIGKILL)
            p.wait()

    def left(self, s=3):
        """Processes that still use the folder of this test; "" when clean."""
        end = time.monotonic() + s * PATIENCE
        while True:
            out = subprocess.run(["pgrep", "-fl", str(self.dir.parent.parent)], capture_output=True, text=True).stdout.strip()
            if not out or time.monotonic() > end:
                return out
            time.sleep(0.1)

    @staticmethod
    def alive(pid):
        return subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()[:1] not in ("", "Z")


@pytest.fixture
def root(tmp_path):
    r = Root(tmp_path)
    yield r
    r.kill()
    assert r.left() == "", "the test left processes behind"


# ---- the trial


@pytest.mark.macos
def test_nothing_starts_without_a_request_or_a_confirmed_trial(root):
    root.put().start().ended()
    assert root.clean() and root.status()["state"] == "off" and not root.tun_pid()


@pytest.mark.macos
def test_an_unconfirmed_trial_ends_by_itself_and_never_returns_at_boot(root):
    root.put().trial()
    assert root.tun_pid() and 0 < root.status()["left"] <= 5
    root.wait("off", "timeout").ended()
    assert root.clean() and root.status()["changed"] == ""
    root.start().ended()  # the Mac restarted
    assert root.clean() and root.status()["state"] == "off"


@pytest.mark.macos
def test_the_trial_ends_even_when_the_supervisor_hangs(root):
    root.put().trial(strict=True)
    # Regression 2026-12-23: without routes specific to an interface, the fence also rejected Tailscale, VPNs and the core itself.
    assert {*FENCE, SIX, WNET, "-inet -ifscope en1 default 192.168.0.1"} <= set(root.routes())
    root.proc.send_signal(signal.SIGSTOP)
    end = time.monotonic() + 15 * PATIENCE
    while root.routes() and time.monotonic() < end:
        time.sleep(0.1)
    time.sleep(0.2)
    assert root.clean()


@pytest.mark.macos
def test_a_killed_supervisor_leaves_nothing_after_launchd_restarts_it(root):
    root.put().trial(strict=True)
    root.kill()
    assert root.routes()  # the fence still stands: traffic is held, not leaked
    root.start().ended()
    assert root.clean() and root.status()["reason"] == "interrupted"


@pytest.mark.macos
def test_a_crash_during_the_trial_restores_everything(root):
    root.put().trial(strict=True)
    os.kill(root.tun_pid(), signal.SIGKILL)
    root.wait("failed", "crash").ended()
    assert root.clean()


@pytest.mark.parametrize(
    "why,world",
    [
        ("health", {"conn": "000"}),
        ("other_vpn", {"iface": "utun9"}),
        ("no_network", {"gw": ""}),
        ("process_unseen", {"seen": "000"}),
        ("tun_failed", {"nostart": "1"}),
        ("tailscale_moved", {"tsif_after": "utun233"}),
        ("no_internet", {"inet": "000"}),
        ("untrusted", {"owner_macpanel-tun": "501"}),
    ],
)
@pytest.mark.macos
def test_a_trial_that_cannot_work_changes_nothing(root, why, world):
    root.put().set(**world)
    if why == "no_network":
        (root.f / "gw").unlink()
    root.ask("trial", strict=True)
    root.start().wait("failed", why).ended()
    assert root.clean() and not (root.dir / "run" / "kept").exists()


@pytest.mark.macos
def test_connections_refused_right_after_the_routes_move_do_not_end_the_trial(root):
    """Regression 2026-12-23: the first two tests were refused within 0.02 seconds and the trial was declared failed at once."""
    root.put().set(late="3")
    root.trial()
    assert "gagal" not in (root.dir / "events.log").read_text()
    root.wait("off", "timeout").ended()
    assert root.clean()


@pytest.mark.macos
def test_a_mac_without_tailscale_can_use_strict_mode(root):
    root.put().set(tsif="en1", tsif_after="lo0")
    root.trial(strict=True)
    root.wait("off", "timeout").ended()
    assert root.clean()


@pytest.mark.macos
def test_a_mac_without_ipv6_can_use_it_but_an_ipv6_way_out_is_refused(root):
    root.put().set(six="")
    root.trial()
    root.wait("off", "timeout").ended()
    assert root.clean()
    root.set(six="en1")
    root.ask("trial")
    root.start().wait("failed", "tun_failed", s=40).ended()
    assert root.clean()


@pytest.mark.macos
def test_the_reason_the_internet_test_failed_is_logged(root):
    root.put().set(late="999")
    root.ask("trial")
    root.start().wait("failed", "no_internet").ended()
    assert "curl 7, HTTP 000" in (root.dir / "events.log").read_text() and root.clean() and root.status()["kept"] is False


@pytest.mark.macos
def test_a_changed_core_is_never_run(root):
    root.put()
    (root.dir / "macpanel-tun").write_bytes(root.core + b"# lain\n")
    root.ask("trial")
    root.start().wait("failed", "untrusted").ended()
    assert not (root.f / "tun").exists()


@pytest.mark.macos
def test_what_differs_afterwards_is_reported(root):
    root.put().trial()
    root.set(dns="8.8.8.8")
    root.ask("off")
    root.wait("off", "stopped").ended()
    assert root.status()["changed"] == "dns"


# ---- after it is confirmed


def kept(root, **kw):
    root.put().trial(**kw)
    root.ask("confirm")
    return root.wait("on")


@pytest.mark.macos
def test_confirmed_mode_survives_a_restart_until_turned_off(root):
    kept(root)
    root.proc.send_signal(signal.SIGTERM)  # shutdown
    root.ended()
    assert root.clean() and root.status()["reason"] == "interrupted"
    root.start().wait("on")
    root.ask("off")
    root.wait("off", "stopped").ended()
    root.start().ended()
    assert root.clean() and root.status()["state"] == "off"


@pytest.mark.macos
def test_without_strict_mode_a_dead_connection_pauses_and_comes_back(root):
    kept(root)
    root.set(conn="000")
    root.wait("waiting", "dead")
    assert root.clean()
    root.set(conn="204")
    root.wait("on")
    assert root.tun_pid()


@pytest.mark.macos
def test_strict_mode_holds_when_the_connection_dies(root):
    kept(root, strict=True, eps=["203.0.113.9"])
    root.set(conn="000")
    root.wait("held", "dead")
    time.sleep(3)  # far past the limit of 2 seconds: still held
    assert root.status()["state"] == "held" and root.tun_pid()
    assert set(FENCE) <= set(root.routes()) and "-inet -host 203.0.113.9 192.168.0.1" in root.routes() and "-inet -net 10.0.0.0/8 192.168.0.1" in root.routes()
    root.set(conn="204")
    root.wait("on")
    root.ask("off")
    root.wait("off").ended()
    assert root.clean()


@pytest.mark.macos
def test_strict_mode_holds_through_a_crash_with_no_gap(root):
    kept(root, strict=True)
    root.set(nostart="1")
    os.kill(root.tun_pid(), signal.SIGKILL)
    assert {x for x in root.routes() if "-reject" in x} == {*FENCE, SIX}  # already up before the supervisor had a chance to react
    root.wait("held", "crash")
    time.sleep(6)
    assert root.status()["state"] == "held" and {x for x in root.routes() if "-reject" in x} == {*FENCE, SIX}
    (root.f / "nostart").unlink()
    root.wait("on")


@pytest.mark.macos
def test_a_power_cut_does_not_leave_a_fence_that_exists_only_on_paper(root):
    kept(root, strict=True)
    os.kill(root.tun_pid(), signal.SIGKILL)
    root.kill()
    root.set(routes="", nostart="1")  # the routes are gone with the reboot, their record is not
    (root.dir / "run" / "boot").write_text("boot-lama\n")
    root.start().wait("held", "tun_failed", s=30)
    assert root.routes()[:4] == FENCE


@pytest.mark.macos
def test_after_boot_strict_mode_holds_before_anything_else(root):
    kept(root, strict=True)
    root.proc.send_signal(signal.SIGTERM)
    root.ended()
    (root.f / "gw").unlink()  # the network is not ready yet
    root.start().wait("held", "no_network")
    assert root.routes() == FENCE
    root.set(gw="192.168.0.1")
    root.wait("on", s=20)


@pytest.mark.macos
def test_direct_paths_return_when_the_same_network_returns(root):
    kept(root, eps=["203.0.113.9"])
    (root.f / "gw").unlink()
    root.set(routes="")  # macOS removes the routes of an interface that goes away
    time.sleep(6)
    root.set(gw="192.168.0.1")
    end = time.monotonic() + 10 * PATIENCE
    want = [SIX, WNET, "-inet -host 203.0.113.9 192.168.0.1"]
    while root.routes() != want and time.monotonic() < end:
        time.sleep(0.1)
    assert root.routes() == want


@pytest.mark.macos
def test_without_strict_mode_repeated_crashes_give_up(root):
    kept(root)
    root.set(nostart="1")
    os.kill(root.tun_pid(), signal.SIGKILL)
    root.wait("waiting", "crash")
    root.wait("failed", s=25).ended(15)
    assert root.clean() and not (root.dir / "run" / "kept").exists() and root.status()["kept"] is True


@pytest.mark.macos
def test_changing_connection_in_strict_mode_never_lowers_the_fence(root):
    kept(root, strict=True)
    root.ask("set", port=40010, strict=True)
    seen = []
    end = time.monotonic() + 10 * PATIENCE
    while time.monotonic() < end and root.status()["port"] != 40010:
        seen.append([x for x in root.routes() if x in FENCE])
    assert root.wait("on").status()["port"] == 40010 and seen and all(x == FENCE for x in seen)
    assert json.loads((root.dir / "run" / "config.json").read_text())["proxies"][0]["port"] == 40010


@pytest.mark.macos
def test_direct_paths_follow_a_new_router(root):
    kept(root, eps=["203.0.113.9"])
    root.set(gw="10.1.1.1")
    end = time.monotonic() + 10 * PATIENCE
    while "-inet -host 203.0.113.9 10.1.1.1" not in root.routes() and time.monotonic() < end:
        time.sleep(0.1)
    assert root.routes() == [SIX, WNET.replace("192.168.0.1", "10.1.1.1"), "-inet -host 203.0.113.9 10.1.1.1"]


# ---- requests from a normal account


def parse(root, text):
    """Only parse_request, from exactly the same script."""
    f = root.f / "req"
    f.write_bytes(text if isinstance(text, bytes) else text.encode())
    src = tun._part("tun.sh", root.over)
    src = src[: src.index("take_request()")]
    r = subprocess.run(["/bin/bash", "-c", src + f'\nparse_request "{f}" && echo "$R_ACT $R_PORT $R_STRICT $R_LINK ${{R_EP[*]:-}}"'], capture_output=True, text=True, cwd=root.f)
    return r.stdout.strip()


H = "v2 0123456789abcdef 1700000000 trial 40300 1 1\n"


def test_a_valid_request_is_read_whole(root):
    ip6 = "2606:4700:4700:0000:0000:0000:0000:1111"
    assert parse(root, H + f"ep 203.0.113.9\nep {ip6}\nend\n") == f"trial 40300 1 1 203.0.113.9 {ip6}"
    assert parse(root, tun.request_text("off")) == "off 0 0 0"
    public = "1.1.1.1 11.0.0.1 100.63.0.1 100.128.0.1 172.15.0.1 172.32.0.1 192.167.0.1 198.17.0.1 198.20.0.1 223.1.1.1"
    assert parse(root, H + "".join(f"ep {ip}\n" for ip in public.split()) + "end\n") == f"trial 40300 1 1 {public}"


@pytest.mark.parametrize(
    "text",
    [
        "",
        H,  # cut off in the middle
        H + "end",  # without a newline: cut off too
        H + "end\nep 1.1.1.1\n",
        H.replace("40300", "22") + "end\n",
        H.replace("40300", "40399") + "end\n",
        H.replace("40300", "99999") + "end\n",
        H.replace("trial", "run") + "end\n",
        H.replace("v2", "v1") + "end\n",
        H.replace(" 1 1\n", " 1 3\n") + "end\n",
        H.replace(" 1 1\n", " 1\n") + "end\n",
        H.replace(" 1 1\n", " 1 2\n") + "end\n",  # the WARP tunnel is only for the WARP port
        H.replace("trial", "set $(touch pwned)") + "end\n",
        H + "ep $(touch pwned)\nend\n",
        H + "ep 1.1.1.1;touch pwned\nend\n",
        H + "ep 0.0.0.0\nend\n",
        H + "ep 0.0.0.0/0\nend\n",
        H + "ep 127.0.0.1\nend\n",
        *(H + f"ep {ip}\nend\n" for ip in ("10.0.0.1", "100.64.0.1", "100.100.100.100", "100.127.255.254", "169.254.169.254", "172.16.0.1", "172.31.0.1", "192.168.1.1", "198.18.0.1")),
        H + "ep 224.0.0.1\nend\n",
        H + "ep 1.1.1.256\nend\n",
        H + "ep 01.1.1.1\nend\n",
        H + "ep ::\nend\n",
        H + "ep fd7a:115c:a1e0:0000:0000:0000:0000:0001\nend\n",
        H + "ep -reject\nend\n",
        H + 'ep 1.1.1.1","x":"\nend\n',
        H + "ep 1.1.1.1\n" * 33 + "end\n",
        (H + "end\n").encode() + b"\0",
        H + "end\n" + "a" * 5000,
    ],
)
def test_hostile_requests_are_refused_whole(root, text):
    assert parse(root, text) == "" and not (root.f / "pwned").exists()


@pytest.mark.macos
def test_old_and_replayed_requests_do_nothing(root):
    root.put().ask("trial", now=time.time() - 3600)
    root.start().ended()
    assert root.clean() and not (root.f / "tun").exists()
    root.trial()
    root.wait("off", "timeout").ended()
    root.start().ended()  # the same request is still in its file
    assert root.clean() and root.status()["reason"] == "timeout"


@pytest.mark.macos
def test_the_core_gets_only_the_port_and_excludes_what_must_stay_out(root):
    root.put().trial(eps=["203.0.113.9"])
    raw = (root.dir / "run" / "config.json").read_text()
    c = json.loads(raw)
    assert "203.0.113.9" not in raw and c["proxies"][0] == {"name": "chosen", "type": "socks5", "server": "127.0.0.1", "port": 40300, "udp": False}
    assert {"100.64.0.0/10", "192.168.0.0/16", "127.0.0.0/8", "224.0.0.0/3"} <= set(c["tun"]["route-exclude-address"])
    assert c["tun"]["dns-mode"] == "disabled" and c["tun"]["dns-hijack"] == [] and c["ipv6"] is False and "inet6-address" not in c["tun"]
    rules = c["rules"]
    stop = rules.index("NETWORK,UDP,REJECT")
    for name in ("tailscaled", "mihomo", "tor", "gost", "CloudflareWARP", "mDNSResponder", "timed"):
        assert rules.index(f"PROCESS-NAME,{name},DIRECT") < stop
    # Regression 2026-12-24: macOS DNS went out directly and was redirected by the network operator.
    assert "dnsmasq" not in raw and "dnscrypt" not in raw
    assert rules.index("AND,((NETWORK,UDP),(DST-PORT,53)),dns-out") < rules.index("PROCESS-NAME,mDNSResponder,DIRECT")
    assert rules.index("PROCESS-NAME,tailscaled,DIRECT") < rules.index("AND,((NETWORK,UDP),(DST-PORT,53)),dns-out")
    assert rules[stop + 1 :] == ["MATCH,chosen"]
    assert not any(k in raw for k in ("external-controller", "listeners", "secret"))


@pytest.mark.skipif(not os.access(mihomo.BIN, os.X_OK), reason="mihomo is not installed")
def test_real_mihomo_accepts_the_configuration(root, tmp_path):
    root.put().trial()
    d = tmp_path / "mh"
    d.mkdir()
    r = subprocess.run([mihomo.BIN, "-t", "-d", str(d), "-f", str(root.dir / "run" / "config.json")], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stdout[-300:]


# ---- emergency stop, install, remove


def sh(root, path, **env):
    return subprocess.run(["/bin/bash", str(path)], capture_output=True, text=True, timeout=60, env={"PATH": "/usr/bin:/bin", **env})


@pytest.mark.macos
def test_emergency_stop_works_without_the_supervisor(root):
    kept(root, strict=True)
    os.kill(root.tun_pid(), signal.SIGKILL)
    root.kill()
    assert root.routes()
    r = sh(root, root.dir / "stop.sh")
    assert r.returncode == 0 and "OK:" in r.stdout, r.stdout + r.stderr
    assert root.clean() and root.status()["reason"] == "emergency" and not (root.dir / "run" / "kept").exists()
    assert f"bootout system/{tun.LABEL}" in (root.f / "launchctl").read_text()


def bottle(root, content):
    p = root.f / "x" / "mihomo" / tun.VERSION / "bin"
    p.mkdir(parents=True)
    (p / "mihomo").write_bytes(content)
    with tarfile.open(root.f / "bottle", "w:gz") as t:
        t.add(root.f / "x" / "mihomo", "mihomo")
    return hashlib.sha256((root.f / "bottle").read_bytes()).hexdigest()


def install(root, monkeypatch, local=None, pin=None, **env):
    monkeypatch.setattr(tun, "PINS", {"27": (pin or "0" * 64, hashlib.sha256(root.core).hexdigest())})
    if local is not None:
        Path(root.over["LOCAL"]).write_bytes(local)
    f = root.f / "install.sh"
    f.write_text(tun.script("install", **root.over))
    return sh(root, f, **{"SUDO_UID": "501", **env})


@pytest.mark.macos
def test_install_puts_everything_in_place_but_starts_nothing(root, monkeypatch):
    r = install(root, monkeypatch, local=root.core)
    assert r.returncode == 0 and "masih MATI" in r.stdout, r.stdout + r.stderr
    mode = lambda p: oct((root.dir / p).stat().st_mode & 0o777)  # noqa: E731
    assert [mode(p) for p in (".", "run", "box", "box/request", "macpanel-tun", "tun.sh", "core.sha256")] == ["0o755", "0o700", "0o755", "0o600", "0o755", "0o755", "0o644"]
    owners = (root.f / "chown").read_text().split("\n")
    assert owners[0].startswith("-R root:wheel ") and re.fullmatch(r"501 .*/box/request", owners[1]) and len(owners) == 3
    pl = plistlib.loads(Path(root.over["PLIST"]).read_bytes())
    assert pl["ProgramArguments"] == ["/bin/bash", f"{root.dir}/tun.sh", "run"] and pl["Label"] == tun.LABEL
    assert (root.dir / "tun.sh").read_text() == tun._part("tun.sh", root.over) + "\n"
    assert root.routes() == [] and not (root.f / "tun").exists() and root.status()["state"] == "off"
    assert not list(root.dir.parent.glob(".macpanel-tun.*"))
    r = sh(root, root.dir / "remove.sh")
    assert r.returncode == 0 and not root.dir.exists() and not Path(root.over["PLIST"]).exists(), r.stdout + r.stderr


@pytest.mark.macos
def test_install_takes_the_official_package_when_the_local_binary_differs(root, monkeypatch):
    r = install(root, monkeypatch, local=b"diubah", pin=bottle(root, root.core))
    assert r.returncode == 0 and (root.dir / "macpanel-tun").read_bytes() == root.core, r.stdout + r.stderr


@pytest.mark.parametrize("bad", ["bottle", "binary"])
@pytest.mark.macos
def test_install_refuses_anything_that_does_not_match_its_fingerprint(root, monkeypatch, bad):
    pin = bottle(root, b"jahat")
    r = install(root, monkeypatch, local=b"diubah", pin=pin if bad == "binary" else "1" * 64)
    assert r.returncode == 1 and "tidak cocok" in r.stderr
    assert list(root.dir.parent.iterdir()) == [] and not Path(root.over["PLIST"]).exists()


@pytest.mark.parametrize("env", [{"SUDO_UID": ""}, {"SUDO_UID": "0"}, {"SUDO_UID": "501;id"}, {"SUDO_UID": "200"}])
def test_install_needs_a_real_account(root, monkeypatch, env):
    assert install(root, monkeypatch, local=root.core, **env).returncode == 1 and not root.dir.exists()


def test_install_refuses_a_parent_folder_others_can_write(root, monkeypatch):
    root.dir.parent.chmod(0o777)
    assert install(root, monkeypatch, local=root.core).returncode == 1 and not root.dir.exists()
    root.dir.parent.chmod(0o755)
    root.set(owner_Library="501")
    assert install(root, monkeypatch, local=root.core).returncode == 1 and not root.dir.exists()


def test_install_undoes_itself_when_apps_cannot_be_recognised(root, monkeypatch):
    root.set(seen="000")
    r = install(root, monkeypatch, local=root.core)
    assert r.returncode == 1 and not root.dir.exists() and not Path(root.over["PLIST"]).exists()
    assert not (root.f / "launchctl").exists()


def test_scripts_are_complete_and_change_their_revision_with_their_content(monkeypatch):
    text = tun.script("install")
    assert not re.search(r"@[A-Z_]+@", text + tun.script("remove")) and str(tun.DIR) in text
    for end in ("AKHIR_TUN_SH", "AKHIR_STOP_SH", "AKHIR_REMOVE_SH", "AKHIR_PLIST"):
        assert text.count(f"\n{end}\n") == 1
    assert f'echo "{tun.revision()}" >"$STAGE/version"' in text
    before = tun.revision()
    monkeypatch.setattr(tun, "TRIAL_S", 60)
    assert tun.revision() != before


def test_the_words_of_the_installer_do_not_ask_for_the_password_again():
    """What 1.12.0 installed counts as up to date, although the installer names another command now."""
    text = tun.script("install")
    assert "atau: macpanel tun trial && macpanel tun keep" in text and not re.search(r"\blab tun\b", text)
    before = text.replace(tun.revision(), "@REV@").replace("macpanel tun trial && macpanel tun keep", "lab tun trial && lab tun keep")
    assert tun.revision() == hashlib.sha256(before.encode()).hexdigest()[:12]


def test_root_scripts_never_reach_into_user_folders():
    """The only path in the root scripts that belongs to a normal account is the copy of mihomo whose fingerprint is checked during installation."""
    for n in ("tun", "stop", "remove"):
        body = tun._part(f"{n}.sh", {"DIR": "/Library/MacPanelTun"})  # not tun.DIR: in tests that is a temporary folder, which can well be under /Users
        assert not re.search(r"/opt/homebrew|/Users/|\$HOME|~/|eval |source ", body), n
    assert tun.script("install").count("/opt/homebrew") == 1


def test_shell_scripts_pass_shellcheck(tmp_path):
    exe = shutil.which("shellcheck")
    if not exe:
        pytest.skip("shellcheck is not installed")
    for n in ("tun", "stop", "remove"):
        f = tmp_path / f"{n}.sh"
        f.write_text(tun._part(f"{n}.sh", {}) + "\n")
        assert subprocess.run([exe, str(f)], capture_output=True, text=True).stdout == ""


# ---- the lab side (without root)


def write_status(state="off", reason="", port=40300, strict=False, nonce="", beat=None, **more):
    b = tun.DIR / "box"
    b.mkdir(parents=True, exist_ok=True)
    d = {
        "v": 1,
        "state": state,
        "reason": reason,
        "port": port,
        "strict": strict,
        "answers": True,
        "left": 9,
        "since": 1,
        "beat": int(time.time() if beat is None else beat),
        "nonce": nonce,
        "changed": "",
        **more,
    }
    (b / "status.json").write_text(json.dumps(d))
    (b / "request").touch()
    (tun.DIR / "version").write_text(tun.revision() + "\n")


@pytest.fixture
def lab(monkeypatch):
    monkeypatch.setattr(tun, "ROOT_UID", os.getuid())
    monkeypatch.setattr(tun, "loaded", lambda: True)
    monkeypatch.setattr(tun, "_names_are_fake", lambda: False)
    monkeypatch.setattr(tun, "tailscale_hosts", lambda run=None: [])
    monkeypatch.setattr(warpfull, "carries_udp", lambda port, timeout=4: False)
    monkeypatch.setattr(warp, "warp_info", lambda run=None: {"cli": False, "installed": False, "mode": "unknown", "proxy_port": 40000, "proxy_alive": False})
    monkeypatch.setattr(warp, "_port_serving", lambda sid, port, probe=False: True)
    monkeypatch.setattr(P, "reaches", lambda port: True, raising=False)
    P.save({"active": "a", "sources": {"a": {"kind": "custom", "port": 40200, "scheme": "http", "host": "vpn.example", "up_port": 1, "user": ""}, "tor": {"kind": "tor", "port": 40010}}})
    monkeypatch.setattr(proxyacct, "resolve", lambda hosts, **kw: {h: ["93.184.216.34", "100.100.1.1", "10.0.0.2", "2606:4700::1", "fd7a:115c:a1e0::1"] for h in hosts})
    asked = []

    def answer(after):
        def write(text):
            head = text.split("\n")[0].split(" ")
            asked.append(text)
            write_status(*after.get(head[3], ("off", "stopped")), port=int(head[4]), strict=head[5] == "1", nonce=head[1], link=int(head[6]))

        monkeypatch.setattr(tun, "_write", write)
        return asked

    return answer


def test_the_message_of_a_trial_goes_away_by_itself_but_a_kept_mode_that_failed_stays(lab):
    now = int(time.time())
    for state, reason in (("failed", "no_internet"), ("off", "timeout")):
        write_status(state, reason, since=now - 60)
        assert tun.status()["reason"] == reason
        write_status(state, reason, since=now - tun.MESSAGE_S - 5)
        assert (tun.status()["state"], tun.status()["reason"]) == ("off", "")
    write_status("failed", "crash", since=now - 9999, kept=True)
    assert tun.status()["state"] == "failed"
    write_status("failed", "crash", since=now - 9999, changed="dns")
    assert tun.status()["state"] == "failed"


def test_off_clears_the_message_of_a_failed_or_expired_trial(lab, monkeypatch):
    """Regression 2026-12-23: the failure message and its warning could not be dismissed."""
    asked = lab({})
    for before in (("failed", "no_internet"), ("off", "timeout")):
        write_status(*before, port=40200, strict=False, nonce="0" * 16)
        assert tun.off()["reason"] == "stopped"
    assert len(asked) == 2
    assert tun.off()["reason"] == "stopped" and len(asked) == 2, "no message left: nothing should be sent"
    write_status("failed", "crash", port=40200, strict=False, nonce="0" * 16)
    monkeypatch.setattr(tun, "loaded", lambda: False)
    assert tun.off()["state"] == "failed" and len(asked) == 2


def test_turning_off_survives_another_request_written_over_it(lab):
    """There is only one request file. A subscription refresh or a switch of connections that wrote right after it used to swallow the off command."""
    write_status("on")
    turns = []

    def root(_):
        turns.append(1)
        if len(turns) == 1:  # another process, before the root service had a chance to read it
            tun._write(tun.request_text("set", 40300, nonce="f" * 16))
            return
        head = (tun.DIR / "box/request").read_text().split(" ")
        write_status(*(("off", "stopped") if head[3] == "off" else ("on", "")), nonce=head[1])

    assert tun.send("off", sleep=root)["state"] == "off" and len(turns) < 4


def test_everything_is_harmless_when_not_installed(lab, err_code):
    assert tun.status() == {"installed": False, "state": "absent", "trial": 180}
    assert tun.off() is None and tun.sync() is False and not tun.active()
    with pytest.raises(P.SourceError) as e:
        tun.trial()
    assert err_code(str(e.value))[0] == "err.tun.absent" and not tun.DIR.exists()


def test_a_trial_sends_the_port_and_public_server_addresses_only(lab):
    write_status()
    asked = lab({"trial": ("trial", "")})
    assert tun.trial()["state"] == "trial"
    lines = asked[0].split("\n")
    assert lines[0].split(" ")[3:] == ["trial", "40200", "0", "0"] and lines[1:] == ["ep 93.184.216.34", "ep 2606:4700:0000:0000:0000:0000:0000:0001", "end", ""]
    assert "vpn.example" not in asked[0]


@pytest.mark.parametrize("why", ["warp_mode", "fake_ip", "outdated", "unloaded", "dead"])
def test_a_trial_is_refused_before_root_is_asked(lab, monkeypatch, why, err_code):
    write_status()
    asked = lab({})
    if why == "warp_mode":
        monkeypatch.setattr(warp, "warp_info", lambda run=None: {"cli": True, "mode": "warp", "state": "connected", "proxy_port": 40000, "proxy_alive": False})
    elif why == "fake_ip":
        monkeypatch.setattr(tun, "_names_are_fake", lambda: True)
    elif why == "outdated":
        (tun.DIR / "version").write_text("lama\n")
    elif why == "unloaded":
        monkeypatch.setattr(tun, "loaded", lambda: False)
    else:
        monkeypatch.setattr(warp, "_port_serving", lambda sid, port, probe=False: False)
    with pytest.raises(P.SourceError) as e:
        tun.trial()
    assert err_code(str(e.value))[0] == f"err.tun.{why}" and asked == []


def test_a_failed_trial_says_why(lab, err_code):
    write_status()
    lab({"trial": ("failed", "tailscale_moved")})
    with pytest.raises(P.SourceError) as e:
        tun.trial()
    assert err_code(str(e.value))[0] == "err.tun.tailscale_moved"


def test_addresses_used_by_tailscale_go_out_directly(lab, monkeypatch):
    from labcli import tailscale

    st = {"Self": {"Relay": "sin"}, "Peer": {"a": {"CurAddr": "129.0.0.5:41641"}, "b": {"CurAddr": ""}, "c": {"CurAddr": "192.168.1.9:41641"}, "d": {"CurAddr": "[2606:4700::9]:1"}}}
    derp = {"Regions": {"3": {"RegionCode": "sin", "Nodes": [{"IPv4": "172.237.66.30", "IPv6": "none"}]}, "9": {"RegionCode": "dfw", "Nodes": [{"IPv4": "8.8.8.8"}]}}}
    monkeypatch.undo()
    monkeypatch.setattr(tailscale, "find_cli", lambda: "/x/tailscale")
    monkeypatch.setattr(tun.subprocess, "run", lambda argv, **kw: SimpleNamespace(stdout=json.dumps(st if argv[1] == "status" else derp)))
    assert tun.endpoints("warp", {"sources": {}}) == ["129.0.0.5", "2606:4700:0000:0000:0000:0000:0000:0009", "172.237.66.30"]
    monkeypatch.setattr(tun.subprocess, "run", lambda argv, **kw: SimpleNamespace(stdout="rusak"))
    assert tun.endpoints("warp", {"sources": {}}) == []


@pytest.mark.macos
def test_the_warp_servers_are_reached_directly_in_both_modes(root):
    root.put()
    for strict in (False, True):
        root.trial(port=tun.warp.PROXY_PORT, strict=strict)
        assert "-inet -net 162.159.192.0/21 192.168.0.1" in root.routes()
        root.wait("off", "timeout").ended()
        assert root.clean()


def test_choosing_another_connection_or_strict_mode_follows_only_a_confirmed_mode(lab, monkeypatch):
    asked = lab({"set": ("on", "")})
    write_status("trial", port=40200)
    P.save({**P.load(), "active": "tor"})
    assert tun.sync() is False
    write_status("on", port=40200)
    assert tun.sync() is True and " set 40010 0" in asked[0]
    assert tun.sync() is False
    monkeypatch.setattr(warp, "is_strict", lambda state_path=None: True)
    assert tun.sync() is True and " set 40010 1" in asked[1]


@pytest.mark.parametrize("state", ["on", "held", "trial", "waiting"])
def test_a_connection_in_use_by_all_apps_cannot_be_removed(lab, state, err_code):
    write_status(state, port=40200)
    with pytest.raises(P.SourceError) as e:
        P.remove_source("a")
    assert err_code(str(e.value))[0] == "err.tun.carries" and "a" in P.load()["sources"]


@pytest.mark.parametrize("state", ["on", "held", "trial", "waiting"])
def test_a_connection_in_use_by_all_apps_cannot_be_stopped(lab, monkeypatch, state, err_code):
    """The same as removing it: 45 seconds without internet, then all apps go out without a proxy, while the panel only says "stopped"."""
    stopped = []
    monkeypatch.setattr(P, "bootout", lambda sid, *a, **k: stopped.append(sid))
    write_status(state, port=40200)
    with pytest.raises(P.SourceError) as e:
        P.stop_source("a")
    assert err_code(str(e.value))[0] == "err.px.stop_in_use" and stopped == []
    P.stop_source("tor")
    write_status("off", port=40200)
    P.stop_source("a")
    assert stopped == ["tor", "a"]


@pytest.fixture
def moving(lab, monkeypatch):
    """Coverage that is on through port 40200. `bad` = {port: state} that the root side answers when it is pointed there."""
    s = SimpleNamespace(bad={}, asked=[])

    def write(text):
        _, nonce, _, act, port, strict, link = text.split("\n")[0].split(" ")
        s.asked.append(f"{act} {port}")
        write_status(*s.bad.get(int(port), ("on", "")), nonce=nonce, port=int(port), strict=strict == "1", link=int(link))

    monkeypatch.setattr(tun, "_write", write)
    monkeypatch.setattr(P, "alive", lambda port, timeout=2.0: True)
    monkeypatch.setattr(P, "tor_progress", lambda log=None: 100)
    write_status("on", port=40200)
    return s


@pytest.mark.parametrize("answer", [("waiting", "tun_failed"), ("held", "other_vpn"), ("waiting", "crash")])
def test_a_switch_that_does_not_come_up_goes_back_to_the_connection_that_worked(moving, answer, err_code):
    """The guide: "If that fails, it stays on the old one". It used to answer OK, and without strict mode all apps went out without a proxy."""
    moving.bad = {40010: answer}
    with pytest.raises(P.SourceError) as e:
        P.switch_to("tor")
    assert err_code(str(e.value))[0] == f"err.tun.{answer[1]}"
    assert P.active_id() == "a" and moving.asked == ["set 40010", "set 40200"]
    assert (tun.status()["state"], tun.status()["source"]) == ("on", "a")


@pytest.mark.parametrize("state", ["on", "held", "waiting"])
def test_all_apps_never_moves_to_a_connection_that_reaches_nothing(moving, monkeypatch, state, err_code):
    """Its local forwarder answers, so the root side used to be pointed there; 45 seconds later all apps went out without a proxy."""
    write_status(state, port=40200)
    asked = []
    monkeypatch.setattr(P, "reaches", lambda port: asked.append(port), raising=False)
    with pytest.raises(P.SourceError) as e:
        P.switch_to("tor")
    assert err_code(str(e.value))[0] == "err.px.switch_dead" and asked == [40010]
    assert P.active_id() == "a" and moving.asked == []


def test_choosing_while_nothing_is_on_needs_no_internet(moving, monkeypatch):
    write_status("off", port=0)
    monkeypatch.setattr(P, "reaches", lambda port: pytest.fail("nothing is going through a connection"), raising=False)
    assert P.switch_to("tor") is False and P.active_id() == "tor" and moving.asked == []


def test_a_switch_that_ended_all_apps_is_an_error(moving, err_code):
    """The root side gives up completely (its holding routes cannot be installed): there is nothing left to go back to, but it must not say OK."""
    moving.bad = {40010: ("failed", "fence")}
    with pytest.raises(P.SourceError) as e:
        P.switch_to("tor")
    assert err_code(str(e.value))[0] == "err.tun.fence" and P.active_id() == "a" and moving.asked == ["set 40010"]


def test_a_switch_the_root_side_never_answered_is_undone_there_too(moving, monkeypatch):
    real, seen = tun.send, []

    def send(act, port=0, *a, **k):
        st = real(act, port, *a, **k)
        seen.append(port)
        if port == 40010:
            raise tun.fail("no_answer")
        return st

    monkeypatch.setattr(tun, "send", send)
    with pytest.raises(P.SourceError):
        P.switch_to("tor")
    assert P.active_id() == "a" and tun.status()["source"] == "a", "the choice in the panel and the real path must not differ"


def test_a_silent_root_side_is_not_reported_as_running(lab):
    write_status("on", beat=time.time() - 60)
    assert tun.status()["state"] == "unknown"
    write_status("off", beat=0)
    assert tun.status()["state"] == "off"


def test_requests_are_only_written_into_the_file_root_prepared(tmp_path, monkeypatch):
    with pytest.raises(P.SourceError):
        tun._write("x")  # not installed: creates nothing
    assert not tun.DIR.exists()
    write_status()
    with pytest.raises(P.SourceError):
        tun._write("x")  # the folder does not belong to root
    monkeypatch.setattr(tun, "ROOT_UID", os.getuid())
    tun._write("halo")
    assert (tun.DIR / "box" / "request").read_text() == "halo"
    target = tmp_path / "lain"
    target.write_text("utuh")
    (tun.DIR / "box" / "request").unlink()
    (tun.DIR / "box" / "request").symlink_to(target)
    with pytest.raises(P.SourceError):
        tun._write("x")
    assert target.read_text() == "utuh"


def test_the_direct_ip_is_not_guessed_while_all_apps_are_covered(lab, monkeypatch):
    write_status("on", port=40200)
    runs = []

    def run(argv, timeout=20):
        runs.append(argv)
        return subprocess.CompletedProcess(argv, 0, "ip=203.0.113.7\ncolo=SIN\n", "")

    out = warp.ip_check(run)
    assert out["unknown"] and not out["hidden"] and out["direct"]["ip"] == "" and out["proxy"]["ip"] == "203.0.*.*"
    assert all("--socks5-hostname" in a for a in runs)


def test_every_reason_is_known_and_translated(err_code):
    src = (tun.SRC / "tun.sh").read_text()
    used = set(re.findall(r"WHY=([a-z_]+)", src)) | set(re.findall(r"(?:finish failed|retry|to waiting|to held) ([a-z_]+)", src))
    assert used <= set(tun.WHY_TEXT)
    assert [k for k, v in tun.WHY_TEXT.items() if err_code(v)[0] != f"err.tun.{k}"] == []


def _sudo(monkeypatch, state=None, good=True):
    from labcli import firewall

    monkeypatch.setattr(firewall, "read_password_stdin", lambda: "Sandi-Uji")
    monkeypatch.setattr(firewall, "check_sudo_password", lambda pw: good and pw == "Sandi-Uji")
    monkeypatch.setattr(tun, "raw_status", lambda: state)
    return firewall.EXIT_BAD_PASSWORD


def _never(*a, **k):
    raise AssertionError("sudo tidak boleh dipanggil")


@pytest.mark.parametrize("act,done", [("setup", "siap dan masih mati"), ("remove", "dihapus")])
def test_root_part_is_run_from_memory_with_the_password_only_on_stdin(monkeypatch, capsys, act, done):
    calls = []
    _sudo(monkeypatch)

    def run(argv, **kw):
        calls.append((argv, kw))
        return SimpleNamespace(returncode=0, stdout="OK")

    assert tun.root_cmd(SimpleNamespace(act=act, password_stdin=True), run) == 0 and done in capsys.readouterr().out
    argv, kw = calls[0]
    assert argv[:6] == ["sudo", "-S", "-p", "", "/bin/bash", "-c"] and argv[6].startswith("exec </dev/null\n")
    assert kw["input"] == "Sandi-Uji\n" and "Sandi-Uji" not in " ".join(argv)


def test_root_part_is_refused_with_a_wrong_password_or_while_on(monkeypatch):
    a = SimpleNamespace(act="remove", password_stdin=True)
    code = _sudo(monkeypatch, good=False)
    assert tun.root_cmd(a, _never) == code
    _sudo(monkeypatch, state={"state": "on"})
    with pytest.raises(tun.P.SourceError, match="sedang menyala"):
        tun.root_cmd(a, _never)


def test_a_failed_setup_says_why_without_the_password(monkeypatch):
    _sudo(monkeypatch)
    failed = SimpleNamespace(returncode=1, stdout="x\nBATAL: unduhan gagal Sandi-Uji")
    with pytest.raises(tun.P.SourceError) as e:
        tun.root_cmd(SimpleNamespace(act="setup", password_stdin=True), lambda *a, **k: failed)
    assert str(e.value) == "unduhan gagal ***"


# ---- UDP


@pytest.mark.macos
def test_udp_goes_through_only_when_the_connection_carries_it(root):
    root.put()
    for link, udp in ((0, False), (1, True)):
        root.trial(link=link)
        c = json.loads((root.dir / "run" / "config.json").read_text())
        assert c["proxies"][0]["udp"] is udp and ("NETWORK,UDP,REJECT" in c["rules"]) is not udp
        assert c["rules"][-1] == "MATCH,chosen" and "AND,((NETWORK,UDP),(DST-PORT,53)),dns-out" in c["rules"]
        assert root.status()["link"] == link
        root.wait("off", "timeout").ended()


@pytest.mark.skipif(not os.access(mihomo.BIN, os.X_OK), reason="mihomo is not installed")
def test_real_mihomo_accepts_the_configuration_with_udp(root, tmp_path):
    root.put().trial(link=1)
    d = tmp_path / "mh"
    d.mkdir()
    r = subprocess.run([mihomo.BIN, "-t", "-d", str(d), "-f", str(root.dir / "run" / "config.json")], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stdout[-300:]


# ---- WARP holds its own routes (link 2)


def warp_kept(root, strict):
    root.put().ask("trial", port=40000, strict=strict, link=2)
    root.start().wait("starting")
    root.set(warpif="utun6")
    root.wait("trial").ask("confirm")
    return root.wait("on")


@pytest.mark.macos
def test_warp_trial_waits_for_its_routes_and_runs_no_core(root):
    root.put().ask("trial", port=40000, link=2)
    root.start().wait("starting")
    time.sleep(1)
    assert root.status()["state"] == "starting", "without its routes WARP is not on yet"
    root.set(warpif="utun6", inet="000")
    time.sleep(1.5)
    assert root.status()["state"] == "starting", "its routes exist but do not forward anything yet"
    root.set(inet="204")
    root.wait("trial")
    assert root.tun_pid() == 0 and SIX not in root.routes()
    root.wait("off", "timeout").ended()
    assert root.clean() and root.status()["changed"] == ""


@pytest.mark.macos
def test_strict_mode_holds_when_warp_drops_its_routes(root):
    warp_kept(root, True)
    assert set(FENCE) <= set(root.routes())
    (root.f / "warpif").unlink()
    root.wait("held", "dead")
    assert set(FENCE) <= set(root.routes())
    root.set(warpif="utun9")  # connected again, possibly on another interface
    root.wait("on")


@pytest.mark.macos
def test_without_strict_mode_a_dropped_warp_pauses_as_long_as_it_takes(root):
    warp_kept(root, False)
    (root.f / "warpif").unlink()
    root.wait("waiting", "dead")
    time.sleep(4)
    assert root.status()["state"] == "waiting" and root.routes() == [], "must not give up and must not leave routes behind"
    root.set(warpif="utun6")
    root.wait("on")


@pytest.mark.macos
def test_an_ipv6_way_around_warp_is_refused(root):
    root.put().ask("trial", port=40000, link=2)
    root.set(warpif="utun6", six="en1")
    root.start().wait("starting")
    time.sleep(3)
    assert root.status()["state"] == "starting"


@pytest.mark.macos
def test_strict_mode_never_opens_a_gap_when_moving_between_warp_and_a_vpn(root):
    warp_kept(root, True)
    root.ask("set", port=40300, strict=True, link=1)
    end = time.monotonic() + 3
    while time.monotonic() < end:
        assert set(FENCE) <= set(root.routes())
        time.sleep(0.05)
    (root.f / "warpif").unlink()
    root.wait("on")
    assert root.tun_pid() and root.status()["port"] == 40300
    root.ask("set", port=40000, strict=True, link=2)
    end = time.monotonic() + 3
    while time.monotonic() < end:
        assert set(FENCE) <= set(root.routes())
        time.sleep(0.05)
    root.set(warpif="utun6")
    root.wait("on")
    assert root.status()["link"] == 2


# ---- the lab side for full WARP


@pytest.fixture
def full(lab, monkeypatch, tmp_path):
    """Fake WARP: its mode and exclusions are remembered, no warp-cli or launchd is run."""
    s = SimpleNamespace(mode="proxy", ips=set(), calls=[], online=True, asked=None, sys=[])

    def cli(args, timeout=20, run=None):
        s.calls.append(args)
        out = ""
        if args[0] == "mode":
            s.mode = args[1]
        elif args[:2] == ["tunnel", "ip"] and args[2] in ("add", "add-range"):
            assert ("/" in args[3]) is (args[2] == "add-range")
            s.ips.add(args[3])
        elif args[:3] == ["tunnel", "ip", "remove"]:
            s.ips.discard(args[3])
        elif args[-1] == "list":
            out = "Excluded\n  10.0.0.0/8\n" + "".join(f"  {x}{'' if '/' in x else '/32'} (CLI exclude)\n" for x in s.ips)
        return subprocess.CompletedProcess(args, 0, out, "")

    monkeypatch.setattr(warp, "_warp", cli)
    monkeypatch.setattr(warp, "cli_path", lambda: "/x/warp-cli")
    monkeypatch.setattr(
        warp,
        "warp_info",
        lambda run=None: {"cli": True, "installed": True, "state": "connected", "mode": s.mode, "proxy_port": 40000, "proxy_alive": s.mode == "proxy", "full": s.mode == "warp" and warpfull.is_on()},
    )
    monkeypatch.setattr(warp, "_carries_sysproxy", lambda run: True)
    monkeypatch.setattr(warp, "sysproxy_off", lambda run=None, *a, **k: s.sys.append("off"))
    monkeypatch.setattr(warpfull, "REC", tmp_path / "wf.json")
    monkeypatch.setattr(warpfull, "PLIST", tmp_path / "wf.plist")
    monkeypatch.setattr(warpfull, "install_guard", lambda: warpfull.PLIST.write_text("x"))
    monkeypatch.setattr(warpfull, "servers", lambda nearby=True: ["203.0.113.1", "203.0.113.2"])
    monkeypatch.setattr(warpfull, "tailscale_online", lambda: s.online)
    monkeypatch.setattr(warpfull.time, "sleep", lambda x: None)
    P.save({**P.load(), "active": "warp"})
    write_status()
    s.answer = lab
    return s


def test_warp_moves_to_its_full_tunnel_and_back(full):
    asked = full.answer({"trial": ("trial", ""), "off": ("off", "stopped")})
    assert tun.trial()["state"] == "trial"
    assert asked[0].split("\n")[0].split(" ")[3:] == ["trial", "40000", "0", "2"]
    assert full.mode == "warp" and full.ips == {"203.0.113.1", "203.0.113.2"} and full.sys == ["off"] and warpfull.PLIST.exists()
    assert tun.status()["udp"] is True and warp.warp_info()["full"]
    tun.off()
    assert full.mode == "proxy" and not warpfull.is_on() and not warpfull.PLIST.exists()


def test_warp_the_owner_disconnected_stays_disconnected(full, monkeypatch):
    full.answer({"trial": ("trial", "")})
    tun.trial()
    info = warp.warp_info
    monkeypatch.setattr(warp, "warp_info", lambda run=None: {**info(run), "state": "disconnected", "proxy_alive": False})
    full.calls.clear()
    warpfull.restore()
    assert full.mode == "proxy" and ["connect"] not in full.calls


def test_a_short_disconnect_while_returning_is_waited_out(full, monkeypatch):
    full.answer({"trial": ("trial", "")})
    tun.trial()
    info, seen = warp.warp_info, []
    monkeypatch.setattr(warp, "warp_info", lambda run=None: seen.append(1) or {**info(run), **({"state": "disconnected", "proxy_alive": False} if 1 < len(seen) < 6 else {})})
    warpfull.restore()
    assert warp.warp_info()["proxy_alive"] and len(seen) >= 6


def test_exclusions_are_in_place_before_the_routes_move(full):
    full.answer({"trial": ("trial", "")})
    tun.trial()
    assert full.calls.index(["tunnel", "ip", "add", "203.0.113.2"]) < full.calls.index(["mode", "warp"])


@pytest.mark.parametrize("answer,online,why", [(("failed", "no_internet"), True, "no_internet"), (("trial", ""), False, "tailscale_lost")])
def test_a_failed_warp_trial_gives_the_old_mode_back(full, monkeypatch, answer, online, why, err_code):
    """A Tailscale that was connected must not disappear: it is the way in from outside."""
    asked = full.answer({"trial": answer})
    seen = iter([True])
    monkeypatch.setattr(warpfull, "tailscale_online", lambda: next(seen, online))
    with pytest.raises(P.SourceError) as e:
        tun.trial()
    assert err_code(str(e.value))[0] == f"err.tun.{why}" and full.mode == "proxy" and not warpfull.is_on()
    assert " off " in asked[-1]


def test_warp_returns_even_when_the_root_side_is_silent(full, monkeypatch):
    full.answer({"trial": ("trial", "")})
    tun.trial()
    monkeypatch.setattr(tun, "send", lambda *a, **k: (_ for _ in ()).throw(tun.fail("no_answer")))
    with pytest.raises(P.SourceError):
        tun.off()
    assert full.mode == "proxy"


def test_moving_between_connections_moves_warp_with_it(full, monkeypatch):
    asked = full.answer({"trial": ("on", ""), "set": ("on", "")})
    monkeypatch.setattr(warpfull, "carries_udp", lambda port, timeout=4: True)
    write_status("on", port=40200, link=1)
    assert tun.sync() is True and asked[-1].split("\n")[0].endswith(" set 40000 0 2") and full.mode == "warp"
    P.save({**P.load(), "active": "a"})
    assert tun.sync() is True and asked[-1].split("\n")[0].endswith(" set 40200 0 1") and full.mode == "proxy"
    n = len(asked)
    assert tun.sync(udp=True) is False and len(asked) == n
    monkeypatch.setattr(warpfull, "carries_udp", lambda port, timeout=4: False)
    assert tun.sync() is False, "must not be tested again without a change of server"
    assert tun.sync(udp=True) is True and asked[-1].split("\n")[0].endswith(" set 40200 0 0")


@pytest.fixture
def leaving(full, monkeypatch):
    """All apps are on through a VPN and the system proxy is on as well; WARP is chosen next. `bad` = what the root side answers for WARP."""
    full.bad = ("on", "")

    def write(text):
        _, nonce, _, _, port, strict, link = text.split("\n")[0].split(" ")
        write_status(*(full.bad if port == "40000" else ("on", "")), nonce=nonce, port=int(port), strict=strict == "1", link=int(link))

    monkeypatch.setattr(tun, "_write", write)
    monkeypatch.setattr(tun.time, "sleep", lambda s: None)
    monkeypatch.setattr(P, "alive", lambda port, timeout=2.0: True)
    monkeypatch.setattr(warp, "sysproxy_info", lambda run=None: {"enabled": "off" not in full.sys, "services": []})
    monkeypatch.setattr(warp, "sysproxy_on", lambda run=None, *a, **k: full.sys.append(f"on {P.active_id()}"))
    P.save({**P.load(), "active": "a"})
    write_status("on", port=40200, link=1)
    return full


def test_moving_to_warp_turns_the_system_proxy_off_instead_of_pointing_it_at_a_port_that_goes_away(leaving):
    """2026-12-25: it was moved to port 40000, which closed a second later. Browsers hung until the guard gave up on it, or for good in strict mode."""
    assert P.switch_to("warp") is True
    assert leaving.sys == ["off"] and leaving.mode == "warp" and P.active_id() == "warp"


def test_a_move_to_warp_that_fails_leaves_the_system_proxy_on_the_old_connection(leaving):
    leaving.bad = ("waiting", "tun_failed")
    with pytest.raises(P.SourceError):
        P.switch_to("warp")
    assert leaving.sys[-1] == "on a" and "on warp" not in leaving.sys and P.active_id() == "a" and leaving.mode == "proxy"


def test_the_guard_returns_warp_when_nobody_else_does(full):
    now = time.time()
    warpfull.save({"on": True, "at": now - 300, "listed_at": now})
    full.mode = "warp"
    write_status("on", port=40000, link=2, beat=now)
    assert warpfull.guard_once(now=now) == "ok"
    write_status("on", port=40000, link=2, beat=now - 500)  # the root service gives no sign of life
    assert warpfull.guard_once(now=now) == "waiting" and full.mode == "warp"
    assert warpfull.guard_once(now=now + 30) == "waiting"
    assert warpfull.guard_once(now=now + warpfull.GONE_S + 1) == "restored" and full.mode == "proxy"
    warpfull.save({"on": True, "at": now - 300, "listed_at": now})
    full.mode = "warp"
    write_status("off", "timeout", port=40000, link=2, since=int(now))  # a trial that was not kept
    assert warpfull.guard_once(now=now) == "restored" and full.mode == "proxy"
    assert warpfull.guard_once(now=now) == "idle"


def test_the_guard_does_not_undo_a_start_that_has_not_reported_yet(full):
    now = time.time()
    warpfull.save({"on": True, "at": now, "listed_at": now})
    write_status("off", "stopped", since=int(now) - 900)  # state from an earlier use
    assert warpfull.guard_once(now=now + 1) == "waiting" and warpfull.is_on()


def test_the_guard_follows_new_tailscale_servers_and_keeps_the_owners_own_entries(full, monkeypatch):
    now = time.time()
    full.ips = {"203.0.113.1", "203.0.113.2", "198.51.100.7"}
    warpfull.save({"on": True, "at": now, "listed_at": now - 400, "added": ["203.0.113.1", "203.0.113.2"]})
    write_status("on", port=40000, link=2, beat=now)
    assert warpfull.guard_once(now=now) == "ok"
    full.online = False
    monkeypatch.setattr(warpfull, "servers", lambda nearby=True: ["203.0.113.2", "203.0.113.3"])
    assert warpfull.guard_once(now=now) == "refreshed" and full.ips == {"203.0.113.1", "203.0.113.2", "203.0.113.3", "198.51.100.7"}
    monkeypatch.setattr(warpfull, "servers", lambda nearby=True: [])
    warpfull.exclude()
    assert "203.0.113.2" in full.ips, "an unreadable list must not remove anything"


def test_losing_the_network_never_shortens_the_exclusion_list(full, monkeypatch):
    """Regression 2026-12-24: Wi-Fi dropped, the central server's name got no answer, 60 addresses were removed, and Tailscale was down for five minutes."""
    monkeypatch.setattr(warpfull, "servers", lambda nearby=True: ["203.0.113.1", "203.0.113.2"])
    warpfull.exclude()
    before = set(full.ips)
    monkeypatch.setattr(warpfull, "servers", lambda nearby=True: ["203.0.113.1"])
    warpfull.exclude(renew=True)
    assert full.ips == before and not [c for c in full.calls if c[:3] == ["tunnel", "ip", "remove"]]


def test_only_public_tailscale_servers_are_excluded(monkeypatch):
    nodes = lambda *ips: [{"IPv4": x, "IPv6": "none"} for x in ips]  # noqa: E731
    regions = {"1": {"RegionCode": "sin", "Nodes": nodes("172.237.66.30")}, "2": {"RegionCode": "dfw", "Nodes": nodes("8.8.8.8", "10.0.0.1")}, "3": {"RegionCode": "hkg", "Nodes": nodes("9.9.9.9")}}
    delay = {"3": 1}
    say = lambda *a, **k: {"debug": {"Regions": regions}, "status": {"Self": {"Relay": "sin"}}, "netcheck": {"RegionLatency": delay}}[a[0]]  # noqa: E731
    monkeypatch.setattr(warpfull, "_ask", say)
    monkeypatch.setattr(warpfull.socket, "getaddrinfo", lambda h, *a, **k: [(0, 0, 0, "", ("192.200.0.101", 443)), (0, 0, 0, "", ("100.100.100.100", 443))])
    assert warpfull.servers() == ["172.237.66.30", "9.9.9.9", *warpfull.CONTROL_NETS]
    monkeypatch.setattr(warpfull, "_ask", lambda *a, **k: {})
    assert warpfull.servers() == []


# ---- UDP test


@pytest.mark.parametrize("mood", ["echo", "silent", "refuse"])
def test_udp_support_is_measured_not_assumed(monkeypatch, mood):
    import socket
    import threading

    tcp, udp = socket.create_server(("127.0.0.1", 0)), socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp.bind(("127.0.0.1", 0))

    def serve():
        while True:
            try:
                c, _ = tcp.accept()
            except OSError:
                return
            c.recv(3)
            c.sendall(b"\x05\x00")
            c.recv(10)
            c.sendall(bytes([5, 7 if mood == "refuse" else 0, 0, 1, 0, 0, 0, 0]) + udp.getsockname()[1].to_bytes(2, "big"))
            if mood == "echo":
                data, who = udp.recvfrom(2048)
                assert data[:4] == b"\0\0\0\x01", "the target must be an IP address, not a name"
                udp.sendto(data, who)

    threading.Thread(target=serve, daemon=True).start()
    monkeypatch.setattr(warpfull.socket, "gethostbyname", lambda h: "203.0.113.9")
    try:
        assert warpfull.carries_udp(tcp.getsockname()[1], timeout=0.3) is (mood == "echo")
    finally:
        tcp.close()
        udp.close()
    assert warpfull.carries_udp(1, timeout=0.2) is False


def test_a_running_vpn_from_an_older_release_is_reloaded_before_udp_is_measured(lab, monkeypatch):
    lab({"trial": ("trial", "")})
    write_status()
    P.save({"active": "p", "sources": {"p": {"kind": "proxy", "port": 40301, "enabled": True}}})
    order = []
    monkeypatch.setattr(mihomo, "apply", lambda reg, *a, **k: order.append("apply"))
    monkeypatch.setattr(warpfull, "carries_udp", lambda port, timeout=4: order.append(port) or True)
    monkeypatch.setattr(tun, "endpoints", lambda sid, reg: [])
    tun.trial()
    assert order == ["apply", 40301] and tun.status()["udp"] is True


@pytest.mark.macos
def test_paths_still_in_use_are_never_taken_away_when_moving(root):
    """Regression 2026-12-24 (GitHub test): WARP's path was removed briefly during a connection switch, and WARP needed more than 40 seconds to recover."""
    root.put().trial(strict=True, eps=["203.0.113.9"])
    root.ask("confirm")
    root.wait("on")
    keep = {WNET, "-inet -ifscope en1 default 192.168.0.1", "-inet -net 10.0.0.0/8 192.168.0.1"}
    assert keep <= set(root.routes())
    (root.bin / "route").write_text((root.bin / "route").read_text().replace("case $op in", 'echo "$op $*" >>"$F/route-log"\ncase $op in', 1))
    root.ask("set", port=40000, strict=True, link=2)
    root.set(warpif="utun6")
    end = time.monotonic() + 15 * PATIENCE
    while not (root.status().get("link") == 2 and root.status()["state"] == "on") and time.monotonic() < end:
        time.sleep(0.05)
    log = (root.f / "route-log").read_text()
    gone = {x.removeprefix("delete ") for x in log.split("\n") if x.startswith("delete ")}
    assert root.status()["link"] == 2 and not keep & gone and "-inet -host 203.0.113.9 192.168.0.1" in gone and SIX not in root.routes()


@pytest.mark.parametrize("server", [True, False])
def test_a_process_that_lags_behind_its_file_is_reloaded_once(lab, monkeypatch, server):
    """Regression 2026-12-24 (real test): VLESS and Trojan carry UDP, but mihomo never loaded the file that allows it."""
    lab({"trial": ("trial", "")})
    write_status()
    P.save({"active": "p", "sources": {"p": {"kind": "proxy", "port": 40301, "enabled": True}}})
    loads = []
    monkeypatch.setattr(mihomo, "apply", lambda reg, *a, **k: None)
    monkeypatch.setattr(mihomo, "reload", lambda: loads.append(1))
    monkeypatch.setattr(warpfull, "carries_udp", lambda port, timeout=4: server and bool(loads))
    monkeypatch.setattr(tun, "endpoints", lambda sid, reg: [])
    tun.trial()
    assert loads == [1] and tun.status()["udp"] is server


# ---- system commands that hang


@pytest.mark.macos
def test_a_route_command_that_never_answers_does_not_stop_the_service(root):
    """Regression 2026-12-24: one `route -n get` hung while moving to WARP; the status froze and all later requests were ignored."""
    root.put().trial()
    root.ask("confirm")
    root.wait("on")
    root.set(warpif="utun6", hang="2")
    root.ask("set", port=40000, link=2)
    root.wait("on", s=25)
    end = time.monotonic() + 20 * PATIENCE
    while root.status()["link"] != 2 and time.monotonic() < end:
        time.sleep(0.1)
    root.wait("on", s=25)
    assert root.status()["link"] == 2 and not (root.f / "hang").exists()


@pytest.mark.macos
def test_an_unanswered_route_question_is_not_taken_for_no_ipv6(root):
    src = (tun.SRC / "tun.sh").read_text()
    parts = src[src.index("lim() {") : src.index("\nlog() {")] + "\n" + src[src.index("via() {") : src.index("\non_tun() {")]
    root.set(hang="9")
    r = subprocess.run(["/bin/bash", "-c", parts + "\nvia -inet6 2606:4700:4700::1111"], env={"PATH": root.over["PATH"]}, capture_output=True, text=True, timeout=30)
    assert r.stdout.strip() == "?"


@pytest.mark.macos
def test_a_frozen_service_is_killed_so_launchd_can_start_it_again(root):
    root.over["HANG"] = "8"  # a busy Mac can stop the whole test for a few seconds: with 2 that was a stuck service too
    root.put().trial()
    root.ask("confirm")
    root.wait("on")
    old = root.tun_pid()
    os.kill(root.proc.pid, signal.SIGSTOP)
    assert root.proc.wait(60) == -9
    assert "macet lebih dari 8 detik" in (root.dir / "events.log").read_text() and (root.dir / "run" / "kept").exists()
    # The supervisor is killed by force, so its core is left without a parent. launchd kills what remains of the process group of a dead job; that is not
    # imitated here on purpose, to prove that a service that is started again discards the old core itself before it continues the mode that was already kept.
    assert root.alive(old)
    root.over["HANG"] = "60"
    (root.dir / "tun.sh").write_text(tun._part("tun.sh", root.over))
    root.start().wait("waiting", "dead").wait("on", s=30)
    assert not root.alive(old) and root.tun_pid() not in (0, old)


def test_choosing_a_connection_while_the_service_is_stuck_is_an_error_not_silence(lab, err_code):
    lab({})
    write_status("starting", port=40200, beat=time.time() - 500)
    with pytest.raises(P.SourceError) as e:
        tun.sync()
    assert err_code(str(e.value))[0] == "err.tun.no_answer"


def test_a_stuck_service_can_be_set_up_again(lab, monkeypatch):
    lab({})
    runs = []
    done = lambda *a, **k: runs.append(1) or subprocess.CompletedProcess(a, 0, "OK", "")  # noqa: E731
    a = SimpleNamespace(act="setup", password_stdin=False)
    write_status("starting", port=40200, beat=time.time())
    with pytest.raises(P.SourceError):
        tun.root_cmd(a, run=done)
    write_status("starting", port=40200, beat=time.time() - 500)
    assert tun.root_cmd(a, run=done) == 0 and runs == [1]


# ---- setting up again while on


@pytest.fixture
def setup(lab, monkeypatch):
    """Fake root side for `macpanel tun setup`. Like install.sh, what it installs is always off; `during` runs after the old one is stopped."""
    quiet = lambda: None  # noqa: E731
    s = SimpleNamespace(installs=0, fail="", stopped=True, trial=("trial", ""), asked=[], during=quiet, sent=quiet, nap=quiet, at={"port": 0, "strict": False, "link": 0})

    def before(state="on", reason="", **kw):
        write_status(state, reason, **{"port": 40200, "kept": True, "link": 0, **kw})
        (tun.DIR / "version").write_text("lama\n")

    def write(text):
        _, nonce, _, act, port, strict, link = text.split("\n")[0].split(" ")
        s.asked.append(act)
        if act in ("trial", "set"):
            s.at = {"port": int(port), "strict": strict == "1", "link": int(link)}
        if act == "trial":
            s.sent()
        write_status(*{"trial": s.trial, "off": ("off", "stopped")}.get(act, ("on", "")), nonce=nonce, kept=act in ("confirm", "set"), **s.at)

    def sudo(argv, **kw):
        s.installs += 1
        if s.stopped:
            write_status("off", "emergency", port=0)
        s.during()
        if s.fail:
            return subprocess.CompletedProcess(argv, 1, f"BATAL: {s.fail}\n", "")
        write_status(port=0, beat=0)
        return subprocess.CompletedProcess(argv, 0, "OK\n", "")

    monkeypatch.setattr(tun, "_write", write)
    monkeypatch.setattr(tun, "_calm", lambda: None)
    monkeypatch.setattr(tun.time, "sleep", lambda n: s.nap())
    s.before, s.run = before, lambda: tun.root_cmd(SimpleNamespace(act="setup", password_stdin=False), run=sudo)
    return s


@pytest.mark.parametrize("strict", [False, True])
@pytest.mark.parametrize("stuck", [False, True])
def test_setting_up_again_while_on_turns_the_same_connection_back_on(setup, monkeypatch, capsys, strict, stuck):
    """Regression 2026-12-24: setting up again while on turned the VPN off without saying anything, and the real IP was visible again."""
    monkeypatch.setattr(warp, "is_strict", lambda *a: strict)
    setup.before(strict=strict, beat=time.time() - (500 if stuck else 0))
    assert setup.run() == 0 and setup.installs == 1
    st = tun.status()
    assert (st["state"], st["source"], st["strict"], st["outdated"]) == ("on", "a", strict, False)
    assert setup.asked == ["trial", "confirm"]
    out = capsys.readouterr().out
    assert "menyala lagi" in out and "masih mati" not in out


@pytest.mark.parametrize("before", [None, ("off", ""), ("off", "stopped"), ("failed", "crash"), ("trial", ""), ("starting", "")])
def test_setting_up_turns_nothing_on_that_was_not_on(setup, capsys, before):
    """A first installation, which is off anyway, and a stuck trial that was never confirmed: all of them still end up off."""
    if before:
        setup.before(*before, beat=time.time() - 500)
    assert setup.run() == 0 and setup.asked == [] and tun.status()["state"] == "off"
    assert "masih mati" in capsys.readouterr().out


@pytest.mark.parametrize("why", ["held", "waiting", "answers", "dead", "warp_mode", "trial"])
def test_setup_is_refused_when_what_is_on_could_not_come_back(setup, monkeypatch, why, err_code):
    """Refused before anything is stopped: strict mode that is holding traffic would open, and apps would go out without a proxy."""
    setup.before(why if why in ("held", "waiting", "trial") else "on", answers=why != "answers")
    if why == "dead":
        monkeypatch.setattr(warp, "_port_serving", lambda sid, port, probe=False: False)
    elif why == "warp_mode":
        monkeypatch.setattr(warp, "warp_info", lambda run=None: {"cli": True, "mode": "warp", "state": "connected", "proxy_port": 40000, "proxy_alive": False})
    was = tun.raw_status()
    with pytest.raises(P.SourceError) as e:
        setup.run()
    code = {"trial": "busy", "warp_mode": "warp_mode"}.get(why, "setup_wait")
    assert err_code(str(e.value))[0] == f"err.tun.{code}" and setup.installs == 0 and tun.raw_status() == was


@pytest.mark.parametrize("then", ["off", "on"])
def test_a_vpn_that_does_not_come_back_is_reported_until_it_is_dealt_with(setup, err_code, then):
    """A browser on the same Mac is cut off when its routes move, so the error answer may never arrive: the state itself has to say it."""
    setup.before()
    setup.trial = ("failed", "no_internet")
    with pytest.raises(P.SourceError) as e:
        setup.run()
    code, args = err_code(str(e.value))
    assert code == "err.tun.now_off" and err_code(args["reason"])[0] == "err.tun.no_internet"
    st = tun.shown()
    assert (st["state"], st["reason"], st["kept"]) == ("failed", "no_internet", True) and st["since"] > time.time() - 60
    if then == "off":  # its message is dismissed
        tun.off()
    else:  # the user turns it on again
        setup.trial = ("trial", "")
        tun.trial(), tun.keep()
    assert tun.shown()["state"] == then and not tun.NOTE.exists()


@pytest.mark.parametrize("stopped", [False, True])
def test_a_failed_setup_says_whether_the_vpn_is_still_on(setup, stopped, err_code):
    setup.before()
    setup.stopped, setup.fail = stopped, "unduhan gagal"
    with pytest.raises(P.SourceError) as e:
        setup.run()
    code, args = err_code(str(e.value))
    if stopped:
        assert (code, args) == ("err.tun.now_off", {"reason": "unduhan gagal"}) and (tun.shown()["state"], tun.shown()["reason"]) == ("failed", "setup")
    else:
        assert str(e.value) == "unduhan gagal" and tun.shown()["state"] == "on", "the old one must never have been stopped"
    assert "trial" not in setup.asked and tun.NOTE.exists() is stopped


@pytest.mark.parametrize("when", ["during", "sent", "nap"])
def test_turning_it_off_during_setup_wins(setup, capsys, when):
    """While installing, right before its trial request arrives (the root side is still "off", so nothing is sent), or while it is being checked."""
    setup.before()
    setattr(setup, when, tun.off)
    assert setup.run() == 0 and "masih mati" in capsys.readouterr().out
    assert tun.shown()["state"] == "off" and "confirm" not in setup.asked


def test_the_trial_waits_for_launchd_and_dns_but_not_forever(monkeypatch):
    """launchd runs a newly loaded service once without a request; a request that arrives exactly when it finishes can be missed."""
    clock, runs, names = [0.0], iter(["\tpid = 77\n", "\tpid = 77\n"]), iter([set(), set()])
    monkeypatch.setattr(tun.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(tun.time, "sleep", lambda n: clock.__setitem__(0, clock[0] + n))
    monkeypatch.setattr(P, "_run", lambda argv, *a, **k: subprocess.CompletedProcess(argv, 0, next(runs, "\tstate = not running\n"), ""))
    monkeypatch.setattr(tun, "_looked_up", lambda: next(names, {"192.0.2.1"}))
    tun._calm()
    assert clock[0] == 4
    monkeypatch.setattr(tun, "_looked_up", set)
    tun._calm()
    assert 40 <= clock[0] <= 50


def test_a_connection_that_stops_answering_right_after_setup_is_not_kept(setup, err_code):
    setup.before()
    setup.nap = lambda: write_status("trial", port=40200, answers=False)
    with pytest.raises(P.SourceError) as e:
        setup.run()
    assert err_code(err_code(str(e.value))[1]["reason"])[0] == "err.tun.dead" and setup.asked == ["trial", "off"]


def test_a_setup_that_would_cut_remote_access_is_not_kept(setup, monkeypatch, err_code):
    """Normally the user's browser proves that the panel can still be reached. There is no browser here, so Tailscale is checked."""
    monkeypatch.setattr(warpfull, "tailscale_online", lambda: True)  # before setting up again
    monkeypatch.setattr(warpfull, "wait_tailscale", lambda: False)
    setup.before()
    with pytest.raises(P.SourceError) as e:
        setup.run()
    assert err_code(err_code(str(e.value))[1]["reason"])[0] == "err.tun.remote_lost" and setup.asked == ["trial", "off"]


def test_other_pages_see_it_starting_while_it_is_set_up_again(setup):
    seen = []
    setup.before()
    setup.during = lambda: seen.append((tun.shown()["state"], tun.status()["state"]))
    assert setup.run() == 0 and seen == [("starting", "off")] and tun.shown()["state"] == "on"


def test_a_setup_that_died_halfway_is_not_silent(setup):
    """The panel restarted or its time limit ran out halfway: nothing is left to turn it on again, so that has to be visible."""
    p = subprocess.Popen(["/usr/bin/true"])
    p.wait()
    setup.before("off", "emergency")
    tun.NOTE.parent.mkdir(parents=True, exist_ok=True)
    tun.NOTE.write_text(json.dumps({"pid": p.pid, "at": int(time.time())}))
    assert (tun.shown()["state"], tun.shown()["reason"], tun.shown()["kept"]) == ("failed", "interrupted", True)
    setup.before()
    assert tun.shown()["state"] == "on", "an old record must not overwrite what is really on"


@pytest.mark.parametrize("comes_back", [True, False])
def test_setting_up_again_takes_warp_along(full, setup, comes_back):
    """WARP as a full tunnel: its guard must not put it back into Proxy mode in the middle of setting up again, only after a failure."""
    seen = []
    full.mode = "warp"
    warpfull.save({"on": True, "at": 1})
    setup.before(port=40000, link=2)
    setup.during = lambda: seen.append((warpfull.guard_once(), full.mode))
    if comes_back:
        assert setup.run() == 0
        assert (tun.status()["state"], tun.status()["source"], tun.raw_status()["link"], full.mode, warpfull.is_on()) == ("on", "warp", 2, "warp", True)
    else:
        setup.trial = ("failed", "no_internet")
        with pytest.raises(P.SourceError):
            setup.run()
        assert full.mode == "proxy" and not warpfull.is_on()
    assert seen == [("waiting", "warp")]


@pytest.mark.macos
def test_the_real_scripts_bring_the_vpn_back_after_being_set_up_again(root, lab, monkeypatch, capsys):
    """The real tun.sh and install.sh, with a fake launchd: on, installed again, then on again at the same port."""
    kept(root, port=40200)
    script, write = tun.script, tun._write
    Path(root.over["LOCAL"]).write_bytes(root.core)
    monkeypatch.setattr(tun, "DIR", root.dir)
    monkeypatch.setattr(tun, "PINS", {"27": ("0" * 64, hashlib.sha256(root.core).hexdigest())})
    monkeypatch.setattr(tun, "script", lambda kind: script(kind, **root.over))
    monkeypatch.setattr(tun, "revision", lambda: tun._rev(root.over))
    monkeypatch.setattr(tun, "_calm", lambda: None)
    monkeypatch.setattr(tun, "LOOK_S", 0.2)
    monkeypatch.setattr(tun, "_write", lambda text: (write(text), root.proc.poll() is None or root.start()))  # WatchPaths

    def sudo(argv, **kw):
        root.proc.send_signal(signal.SIGTERM)  # launchctl bootout
        root.proc.wait(20)
        r = subprocess.run(["/bin/bash", "-c", argv[-1]], env={"PATH": "/usr/bin:/bin", "SUDO_UID": "501"}, **kw)
        assert root.status()["state"] == "off" and root.clean(), "install.sh must always end up off"
        root.start().ended()  # RunAtLoad
        return r

    assert tun.root_cmd(SimpleNamespace(act="setup", password_stdin=False), run=sudo) == 0
    st = root.wait("on").status()
    assert st["port"] == 40200 and (root.dir / "run" / "kept").exists() and "menyala lagi" in capsys.readouterr().out


def test_switching_back_to_warp_does_not_touch_an_exclusion_list_that_is_already_good(full, monkeypatch):
    """Regression 2026-12-24: every address added or removed made WARP reconnect, and the order of the nearest relays changes all the time."""
    asked = []
    monkeypatch.setattr(warpfull, "servers", lambda nearby=True: asked.append(nearby) or (["203.0.113.1", "203.0.113.2"] if nearby else ["203.0.113.1"]))
    warpfull.exclude()
    full.calls.clear()
    warpfull.exclude()
    assert asked == [True, False] and not [c for c in full.calls if c[2] in ("add", "remove")] and len(full.ips) == 2


def test_rotating_control_addresses_do_not_change_the_list(full, monkeypatch):
    """Regression 2026-12-24: DNS gives the central server's addresses in turns, and every new address made WARP reconnect."""
    monkeypatch.setattr(warpfull, "servers", lambda nearby=True: ["203.0.113.1", *warpfull.CONTROL_NETS])
    warpfull.exclude()
    assert set(warpfull.CONTROL_NETS) <= full.ips
    full.calls.clear()
    monkeypatch.setattr(warpfull, "servers", lambda nearby=True: ["203.0.113.1", "192.200.0.106", "2606:b740:49::114", *warpfull.CONTROL_NETS])
    assert warpfull.exclude() == 0 and not [c for c in full.calls if c[2].startswith("add")]


def test_the_list_is_not_changed_while_the_network_is_moving(full):
    warpfull.begin()
    now = int(time.time())
    warpfull.save({**warpfull.load(), "listed_at": now - warpfull.RETRY_S - 1})
    full.online = False
    write_status("held", port=40000, link=2, beat=now, since=now - 500)
    assert warpfull.guard_once(now=now) == "ok"
    write_status("on", port=40000, link=2, beat=now, since=now - 5)
    assert warpfull.guard_once(now=now) == "ok"
    write_status("on", port=40000, link=2, beat=now, since=now - 90)
    assert warpfull.guard_once(now=now) == "refreshed"


@pytest.mark.macos
def test_encrypted_dns_is_restarted_after_every_route_change(root):
    """Measured 2026-12-24: without this, encrypted DNS is silent for 10-20 seconds after a switch of connections."""
    root.set(doh="1")
    calls = lambda: (root.f / "launchctl").read_text().count("kickstart -k gui/501/com.macminiops.doh") if (root.f / "launchctl").exists() else 0  # noqa: E731
    root.put().trial()
    assert calls() == 1
    root.ask("confirm")
    root.wait("on")
    root.ask("set", port=40301, link=0)
    end = time.monotonic() + 20 * PATIENCE
    while calls() < 2 and time.monotonic() < end:
        time.sleep(0.1)
    assert calls() == 2
    root.ask("off")
    root.wait("off")
    assert calls() == 3
