"""Tests of `macpanel doh`: DNS packets, stamps, the order of installing with undo, back exactly as before, the guard, detection of interception.
A fake world: does not touch the network, networksetup, launchctl or a real dnsmasq."""

import base64
import json
import os
import socket
import struct
import subprocess
import threading
import time

import pytest
from labcli import launchd, tun
from labcli import securedns as D

LAB_IP = "100.64.0.9"


class World:
    """Fake state: the DNS of every service, who answers on (host, port), and a record of the commands."""

    def __init__(self):
        self.dns = {"Wi-Fi": ["1.1.1.1", "1.0.0.1"], "Ethernet": [], "Thunderbolt Bridge": []}
        self.up = set()
        self.lab_ok = True
        self.fail_set = None
        self.off = ["Dimatikan"]  # a service that is turned off in Network Settings
        self.brew_rc = 0
        self.calls = []
        self.launch = []
        self.sudo_calls = []
        self.agents = set()
        self.router = "192.0.2.1"  # the DNS that the network hands out

    def run(self, argv, timeout=30):
        self.calls.append(argv)
        exe, a = argv[0], argv[1:]
        ok = lambda out="": subprocess.CompletedProcess(argv, 0, out, "")  # noqa: E731
        if exe.endswith("networksetup"):
            if a[0] == "-listallnetworkservices":
                rows = [*self.dns, *(s for s in self.off if s not in self.dns)]
                return ok("An asterisk (*) denotes that a network service is disabled.\n" + "\n".join("*" * (s in self.off) + s for s in rows) + "\n")
            if a[1] not in self.dns:  # like macOS for a service that no longer exists
                return subprocess.CompletedProcess(argv, 4, f"{a[1]} is not a recognized network service.\n** Error: The parameters were not valid.\n", "")
            if a[0] == "-getdnsservers":
                v = self.dns[a[1]]
                return ok("\n".join(v) + "\n" if v else f"There aren't any DNS Servers set on {a[1]}.\n")
            if a[0] == "-setdnsservers":
                if a[1] == self.fail_set:
                    return subprocess.CompletedProcess(argv, 1, "", "ditolak")
                self.dns[a[1]] = [] if a[2:] == ["Empty"] else list(a[2:])
                return ok()
        if exe.endswith("ifconfig"):
            return ok("lo0 gif0 en0 en1 utun3\n")
        if exe.endswith("ipconfig"):
            return ok(self.router + "\n") if a[:2] == ["getoption", "en1"] else subprocess.CompletedProcess(argv, 1, "", "")
        if exe.endswith("scutil"):
            return ok(getattr(self, "scutil", "resolver #1\n  nameserver[0] : 127.0.0.1\n"))
        if exe.endswith("brew") and a[:2] == ["install", "dnscrypt-proxy"]:
            return subprocess.CompletedProcess(argv, self.brew_rc, "", "gagal" if self.brew_rc else "")
        raise AssertionError(f"perintah tak terduga: {argv}")

    def probe(self, host, port, name, timeout=2.5):
        if (host, port) not in self.up:
            return None
        if name.endswith(".lab"):
            return [LAB_IP] if self.lab_ok else None
        return ["93.184.216.34"]


class Runner:
    """Stand-in for firewall.Runner. Restarts the fake dnsmasq: it is up when the forwarding exists, so that undo is tested as well."""

    def __init__(self, world, dry=False, password="x", dnsmasq_comes_up=True):
        self.w, self.dry, self.password, self.said = world, dry, password, []
        self.dnsmasq_comes_up = dnsmasq_comes_up

    def say(self, *a):
        self.said.append(" ".join(map(str, a)))

    def sudo(self, desc, argv, tolerate=False, capture=False):
        self.w.sudo_calls.append(argv)
        if argv[:2] == ["/bin/launchctl", "kickstart"]:
            if D.SNIPPET.exists() and self.dnsmasq_comes_up:
                self.w.up.add((D.LISTEN_HOST, D.SYSTEM_PORT))
            else:
                self.w.up.discard((D.LISTEN_HOST, D.SYSTEM_PORT))
        return subprocess.CompletedProcess(argv, 0, "", "")

    def cleanup(self):
        pass


@pytest.fixture()
def env(tmp_path, monkeypatch):
    w = World()
    binary = tmp_path / "dnscrypt-proxy"
    binary.write_text("#!/bin/sh\n")
    binary.chmod(0o755)
    monkeypatch.setattr(D, "BINARY", str(binary))
    monkeypatch.setattr(D, "DIR", tmp_path / "doh")
    monkeypatch.setattr(D, "TOML", tmp_path / "doh" / "dnscrypt-proxy.toml")
    monkeypatch.setattr(D, "STATE", tmp_path / "doh" / "state.json")
    monkeypatch.setattr(D, "SNIPPET", tmp_path / "dnsmasq.d" / "macminiops-doh.conf")
    monkeypatch.setattr(D, "AGENTS", tmp_path / "agents")
    monkeypatch.setattr(D, "LOG", tmp_path / "log" / "doh.log")

    def launchctl(op, target="", plist=""):
        w.launch.append((op, target, plist))
        label = target.split("/")[-1]
        if op == "bootstrap":
            lbl = plist.rsplit("/", 1)[-1][: -len(".plist")]
            w.agents.add(lbl)
            if lbl == D.LABEL:
                w.up.add((D.LISTEN_HOST, D.UPSTREAM_PORT))
        elif op == "bootout":
            w.agents.discard(label)
            if label == D.LABEL:
                w.up.discard((D.LISTEN_HOST, D.UPSTREAM_PORT))
        rc = 0 if op != "print" or label in w.agents else 1
        return subprocess.CompletedProcess([op], rc, "", "")

    monkeypatch.setattr(D, "_launchctl", launchctl)
    return w


def on(w, **kw):
    return D.doh_on(kw.pop("runner", Runner(w)), kw.pop("provider", "cloudflare"), run=w.run, sleep=lambda s: None, probe=w.probe)


# ----------------------------------------------------------------- paket DNS


def reply(ident, ips, rcode=0, qname="example.com", compress=True):
    q = b"".join(bytes([len(p)]) + p.encode() for p in qname.split(".")) + b"\x00" + struct.pack(">HH", 1, 1)
    out = struct.pack(">HHHHHH", ident, 0x8180 | rcode, 1, len(ips), 0, 0) + q
    for ip in ips:
        name = b"\xc0\x0c" if compress else q[:-4]
        out += name + struct.pack(">HHIH", 1, 1, 60, 4) + bytes(int(x) for x in ip.split("."))
    return out


def test_build_query_and_parse_reply_roundtrip():
    q = D.build_query("example.com", 0x1234)
    assert q[:2] == b"\x12\x34" and q.endswith(struct.pack(">HH", 1, 1))
    assert D.parse_a(reply(0x1234, ["1.2.3.4", "5.6.7.8"]), 0x1234) == ["1.2.3.4", "5.6.7.8"]
    assert D.parse_a(reply(0x1234, ["9.9.9.9"], compress=False), 0x1234) == ["9.9.9.9"]


@pytest.mark.parametrize(
    "data,why", [(b"", "kosong"), (b"\x00" * 5, "terlalu pendek"), (reply(1, ["1.1.1.1"])[:-3], "terpotong"), (reply(1, ["1.1.1.1"], rcode=3), "NXDOMAIN"), (reply(2, ["1.1.1.1"]), "id beda")]
)
def test_parse_a_rejects_bad_packets(data, why):
    assert D.parse_a(data, 1) is None, why


def test_parse_a_rejects_a_query_packet_posing_as_reply():
    assert D.parse_a(D.build_query("example.com", 7), 7) is None


def test_stamp_decodes_to_the_requested_provider():
    s = D.make_stamp("1.1.1.1", "cloudflare-dns.com", "/dns-query")
    assert s.startswith("sdns://")
    raw = base64.urlsafe_b64decode(s[7:] + "=" * (-len(s[7:]) % 4))
    assert raw[0] == 0x02 and raw[1:9] == b"\x00" * 8
    n = raw[9]
    assert raw[10 : 10 + n] == b"1.1.1.1" and raw[10 + n] == 0
    rest = raw[11 + n :]
    h = rest[0]
    assert rest[1 : 1 + h] == b"cloudflare-dns.com"
    p = rest[1 + h :]
    assert p[1 : 1 + p[0]] == b"/dns-query"


@pytest.mark.parametrize("prov", sorted(D.PROVIDERS))
def test_toml_pins_listen_address_provider_and_bootstrap(prov):
    t = D.render_toml(prov)
    ip, host, _ = D.PROVIDERS[prov]
    assert "listen_addresses = ['127.0.0.1:5053']" in t
    assert f"bootstrap_resolvers = ['{ip}:53']" in t
    assert "ignore_system_dns = true" in t
    assert D.make_stamp(*D.PROVIDERS[prov]) in t
    assert "0.0.0.0" not in t  # never open to the network


@pytest.mark.parametrize("prov", sorted(D.PROVIDERS))
def test_snippet_tries_local_doh_first_and_falls_back_to_plain_dns_of_the_same_provider(prov):
    lines = [ln for ln in D.render_snippet(prov).splitlines() if ln and not ln.startswith("#")]
    assert lines == ["strict-order", "server=127.0.0.1#5053", f"server={D.PROVIDERS[prov][0]}"]


def test_snippet_never_forwards_to_a_provider_other_than_the_chosen_one():
    assert "9.9.9.9" not in D.render_snippet("cloudflare") and "8.8.8.8" not in D.render_snippet("cloudflare")


# ----------------------------------------------------------------- turning on


def test_on_happy_path_changes_dns_once_after_chain_is_proven(env):
    steps = on(env)
    assert steps == ["paket", "dnscrypt-proxy", "doh menjawab", "dnsmasq", "rantai ok", "dns sistem"]
    assert env.dns == {"Wi-Fi": ["127.0.0.1"], "Ethernet": ["127.0.0.1"], "Thunderbolt Bridge": ["127.0.0.1"]}
    assert env.sudo_calls == [["/bin/launchctl", "kickstart", "-k", "system/sh.brew.dnsmasq"]]  # the only sudo step
    st = D.load_state()
    assert st["enabled"] and st["provider"] == "cloudflare"
    assert st["services"]["Wi-Fi"] == ["1.1.1.1", "1.0.0.1"] and st["services"]["Ethernet"] == []
    assert D.SNIPPET.read_text() == D.render_snippet("cloudflare")
    assert {D.LABEL, D.GUARD_LABEL} <= env.agents


def test_on_state_and_config_files_are_private(env):
    on(env)
    assert oct(D.STATE.stat().st_mode & 0o777) == "0o600"
    assert oct(D.TOML.stat().st_mode & 0o777) == "0o600"
    assert oct(D.DIR.stat().st_mode & 0o777) == "0o700"


def test_on_never_touches_dns_before_the_chain_answers(env):
    order = []
    orig = env.run

    def spy(argv, timeout=30):
        if "-setdnsservers" in argv:
            order.append(("set", (D.LISTEN_HOST, D.SYSTEM_PORT) in env.up))
        return orig(argv, timeout)

    D.doh_on(Runner(env), "cloudflare", run=spy, sleep=lambda s: None, probe=env.probe)
    assert order and all(chain_up for _, chain_up in order)


def test_on_doh_that_never_answers_changes_nothing_and_asks_no_password(env, monkeypatch):
    monkeypatch.setattr(D, "_launchctl", lambda *a: subprocess.CompletedProcess(list(a), 0, "", ""))  # the agent never opens the port
    with pytest.raises(D.DohError, match="tidak menjawab lewat DoH"):
        on(env)
    assert env.sudo_calls == []
    assert env.dns["Wi-Fi"] == ["1.1.1.1", "1.0.0.1"]
    assert not D.SNIPPET.exists() and not D.load_state()["enabled"]


def test_on_dnsmasq_not_coming_back_rolls_everything_back(env):
    with pytest.raises(D.DohError, match="diurungkan"):
        on(env, runner=Runner(env, dnsmasq_comes_up=False))
    assert not D.SNIPPET.exists()
    assert env.dns["Wi-Fi"] == ["1.1.1.1", "1.0.0.1"] and env.dns["Ethernet"] == []
    assert D.LABEL not in env.agents and not D.load_state()["enabled"]
    assert len(env.sudo_calls) == 2  # a restart + another restart without the forwarding


def test_on_lab_names_that_stop_resolving_roll_back(env):
    env.lab_ok = False
    with pytest.raises(D.DohError, match=r"\*\.lab"):
        on(env)
    assert not D.SNIPPET.exists() and env.dns["Wi-Fi"] == ["1.1.1.1", "1.0.0.1"]


def test_on_failure_midway_restores_services_already_changed(env):
    env.fail_set = "Thunderbolt Bridge"  # order: Wi-Fi and Ethernet succeed first
    with pytest.raises(D.DohError, match="gagal mengatur DNS"):
        on(env)
    assert env.dns == {"Wi-Fi": ["1.1.1.1", "1.0.0.1"], "Ethernet": [], "Thunderbolt Bridge": []}
    assert not D.SNIPPET.exists() and not D.load_state()["enabled"]


def test_on_undoes_everything_when_sudo_or_dnsmasq_refuses(env, err_code):
    """The real runner raises FirewallError (e.g. dnsmasq is not registered as a system service). Regression 2026-12-24: the dnsmasq forwarding and
    dnscrypt-proxy were left behind, and the user saw a traceback."""
    from labcli.firewall import FirewallError

    class Refused(Runner):
        def sudo(self, desc, argv, tolerate=False, capture=False):
            super().sudo(desc, argv, tolerate, capture)
            if not tolerate:
                raise FirewallError(f"langkah gagal ({desc}), kode 113")
            return subprocess.CompletedProcess(argv, 113, "", "")

    with pytest.raises(D.DohError) as e:
        on(env, runner=Refused(env))
    assert err_code(str(e.value))[0] == "err.warp.dnsmasq_refused"
    assert not D.SNIPPET.exists() and D.LABEL not in env.agents and not D.load_state()["enabled"]
    assert env.dns["Wi-Fi"] == ["1.1.1.1", "1.0.0.1"]


@pytest.mark.parametrize("label", ["LABEL", "GUARD_LABEL"])
def test_on_undoes_everything_when_an_agent_cannot_be_installed(env, monkeypatch, label):
    """The guard is installed last, after the system DNS has been redirected. If that fails and is not undone, a chain that dies later (e.g. after a reboot)
    takes DNS down for good, because nothing switches to plain DNS for the time being."""
    bad, real = getattr(D, label), D.launchd.reload_job

    def reload_job(ctl, domain, name, plist, **kw):
        return subprocess.CompletedProcess([], 5, "", "Bootstrap failed: 5") if name == bad else real(ctl, domain, name, plist, **kw)

    monkeypatch.setattr(D.launchd, "reload_job", reload_job)
    with pytest.raises(D.DohError, match="gagal dipasang"):
        on(env)
    assert env.dns == {"Wi-Fi": ["1.1.1.1", "1.0.0.1"], "Ethernet": [], "Thunderbolt Bridge": []}
    assert not D.load_state()["enabled"] and not D.SNIPPET.exists()
    assert not env.agents and not list(D.AGENTS.glob("*.plist")), "a plist left behind starts again at login"


@pytest.mark.parametrize("why", ["unreadable", "none"])
def test_on_without_any_network_service_is_an_error_not_a_success(env, err_code, why):
    if why == "none":
        env.dns.clear()

    def run(argv, timeout=30):
        return subprocess.CompletedProcess(argv, 124, "", "timeout") if why == "unreadable" and "-listallnetworkservices" in argv else env.run(argv, timeout)

    with pytest.raises(D.DohError) as e:
        D.doh_on(Runner(env), "cloudflare", run=run, sleep=lambda s: None, probe=env.probe)
    assert err_code(str(e.value))[0], e.value
    assert not D.load_state()["enabled"] and not D.SNIPPET.exists() and D.LABEL not in env.agents


def test_ipv6_dns_servers_are_restored_too(env):
    env.dns["Wi-Fi"] = ["2606:4700:4700::1111", "1.1.1.1", "fd00::53"]
    on(env)
    assert env.dns["Wi-Fi"] == ["127.0.0.1"]
    D.doh_off(run=env.run)
    assert env.dns["Wi-Fi"] == ["2606:4700:4700::1111", "1.1.1.1", "fd00::53"]


@pytest.mark.parametrize("name", ["Thunderbolt Ethernet Slot 1, Port 2", "以太网", "Réseau du bureau", "Budi’s iPhone", "Kantor & Rumah + LTE"])
def test_every_active_service_is_covered_whatever_its_name(env, name):
    """Service names are free text and follow the macOS language. One that was skipped silently kept using plain DNS while the panel called it encrypted."""
    env.dns[name] = ["192.0.2.53"]
    on(env)
    assert env.dns[name] == ["127.0.0.1"] and name in {s["name"] for s in D.status(run=env.run, probe=env.probe)["services"]}
    D.doh_off(run=env.run)
    assert env.dns[name] == ["192.0.2.53"]


def test_on_twice_is_refused_without_side_effects(env):
    on(env)
    n = len(env.calls)
    with pytest.raises(D.DohError, match="sudah menyala"):
        on(env)
    assert len(env.calls) == n and len(env.sudo_calls) == 1


def test_on_unknown_provider_is_rejected_before_anything(env):
    with pytest.raises(D.DohError, match="tidak dikenal"):
        on(env, provider="evil.example")
    assert env.calls == [] and env.sudo_calls == []


def test_on_dry_run_writes_nothing_and_plans_one_sudo_step(env):
    r = Runner(env, dry=True)
    assert on(env, runner=r) == ["dry-run"]
    assert env.calls == [] and env.launch == [] and not D.DIR.exists() and not D.SNIPPET.exists()
    assert any("kickstart" in " ".join(a) for a in [x for x in env.sudo_calls]) or r.said


def test_on_installs_the_package_when_missing_and_fails_loudly(env, monkeypatch):
    monkeypatch.setattr(D, "BINARY", str(D.DIR.parent / "tidak-ada"))
    env.brew_rc = 1
    with pytest.raises(D.DohError, match="gagal dipasang"):
        on(env)
    assert any(c[0].endswith("brew") for c in env.calls) and env.sudo_calls == []


# ----------------------------------------------------------------- turning off and the guard


def test_off_restores_every_service_exactly(env):
    on(env)
    restored = D.doh_off(run=env.run)
    assert env.dns == {"Wi-Fi": ["1.1.1.1", "1.0.0.1"], "Ethernet": [], "Thunderbolt Bridge": []}
    assert sorted(restored) == ["Ethernet", "Thunderbolt Bridge", "Wi-Fi"]
    st = D.load_state()
    assert not st["enabled"] and st["services"] == {}
    assert D.LABEL not in env.agents and D.GUARD_LABEL not in env.agents


def test_off_without_password_needs_no_sudo_and_keeps_the_forward_snippet(env):
    on(env)
    env.sudo_calls.clear()
    D.doh_off(run=env.run)
    assert env.sudo_calls == [] and D.SNIPPET.exists()


def test_off_with_password_also_removes_the_snippet_and_restarts_dnsmasq(env):
    on(env)
    env.sudo_calls.clear()
    D.doh_off(run=env.run, runner=Runner(env), sleep=lambda s: None)
    assert not D.SNIPPET.exists() and len(env.sudo_calls) == 1


# ----------------------------------------------------------------- locked dnsmasq


class LockedRunner(Runner):
    """Fake apply.sh: writes its arguments to the locked configuration, or refuses like the real one."""

    says = ""

    def sudo(self, desc, argv, tolerate=False, capture=False):
        self.w.sudo_calls.append(argv)
        d = D.dnslock.DIR
        assert argv[:3] == ["/bin/bash", str(d / "apply.sh"), "set"], argv
        if self.says:
            return subprocess.CompletedProcess(argv, 1, "", self.says)
        servers = [a[7:] for a in argv if a.startswith("server=")]
        (d / "dnsmasq.conf").write_text(f"address=/lab/{LAB_IP}\n" + "".join(f"server={s}\n" for s in servers))
        if servers:
            self.w.up.add((D.LISTEN_HOST, D.SYSTEM_PORT))
        else:
            self.w.up.discard((D.LISTEN_HOST, D.SYSTEM_PORT))
        return subprocess.CompletedProcess(argv, 0, "", "")


@pytest.fixture
def locked(env, monkeypatch):
    d = D.dnslock.DIR
    d.mkdir(parents=True)
    for n in ("apply.sh", "remove.sh"):
        (d / n).write_text("")
    (d / "dnsmasq.conf").write_text(f"address=/lab/{LAB_IP}\n")
    monkeypatch.setattr(D.dnslock, "ROOT_UID", os.getuid())
    return env


def test_locked_dnsmasq_gets_the_same_forwarders_without_touching_homebrew(locked):
    on(locked, runner=LockedRunner(locked), provider="quad9")
    assert [a for a in locked.sudo_calls[0] if a.startswith("server=")] == ["server=127.0.0.1#5053", "server=9.9.9.9#53"], "DoH first, then its fallback"
    assert len(locked.sudo_calls) == 1 and not D.SNIPPET.exists() and D.load_state()["enabled"] and D.status(run=locked.run, probe=locked.probe)["snippet"] is True
    assert [ln.split("=")[1] for ln in D.render_snippet("quad9").splitlines() if ln.startswith("server=")] == ["127.0.0.1#5053", "9.9.9.9"], "same as when not locked"
    D.doh_off(run=locked.run, runner=LockedRunner(locked), sleep=lambda s: None)
    assert D.dnslock.current().servers == () and D.LABEL not in locked.agents and D.status(run=locked.run, probe=locked.probe)["snippet"] is False


def test_a_server_you_chose_yourself_comes_back_when_encrypted_dns_goes_off(locked):
    (D.dnslock.DIR / "dnsmasq.conf").write_text(f"address=/lab/{LAB_IP}\nserver=192.0.2.1#53\n")
    assert D.status(run=locked.run, probe=locked.probe)["snippet"] is False, "forwarding, but not to encrypted DNS"
    on(locked, runner=LockedRunner(locked))
    assert D.dnslock.current().servers == ("127.0.0.1#5053", "1.1.1.1#53")
    D.doh_off(run=locked.run, sleep=lambda s: None)  # the panel turns it off without the password: the forwarding stays for now
    assert D.dnslock.forwarding() and len(locked.sudo_calls) == 1
    on(locked, runner=LockedRunner(locked))
    D.doh_off(run=locked.run, runner=LockedRunner(locked), sleep=lambda s: None)
    assert D.dnslock.current().servers == ("192.0.2.1#53",)
    calls = len(locked.sudo_calls)
    D.doh_off(run=locked.run, runner=LockedRunner(locked), sleep=lambda s: None)
    assert len(locked.sudo_calls) == calls, "already off: the server you chose stays"


def test_a_refused_change_of_the_locked_dnsmasq_says_why_and_leaves_the_system_dns(locked):
    r = LockedRunner(locked)
    r.says = "BATAL[address] 100.64.0.9\n"
    before = dict(locked.dns)
    with pytest.raises(D.DohError, match="alamat 100.64.0.9 tidak ada di Mac ini sekarang"):
        on(locked, runner=r)
    assert locked.dns == before and D.LABEL not in locked.agents and not D.load_state()["enabled"]


def test_off_when_never_enabled_is_harmless(env):
    assert D.doh_off(run=env.run) == []
    assert env.dns["Wi-Fi"] == ["1.1.1.1", "1.0.0.1"]


def test_off_survives_an_adapter_that_disappeared(env):
    on(env)
    del env.dns["Ethernet"]
    restored = D.doh_off(run=env.run)
    assert "Ethernet" not in restored and "Wi-Fi" in restored
    st = D.load_state()
    assert st["services"] == {} and not st["enabled"] and D.LABEL not in env.agents


def test_off_that_cannot_restore_a_service_says_so_and_keeps_its_dns_answered(env, err_code):
    """The DNS of that service is still 127.0.0.1: stopping the chain now would cut the internet on that service, while reporting OK."""
    on(env)
    env.fail_set = "Ethernet"
    with pytest.raises(D.DohError) as e:
        D.doh_off(run=env.run, runner=Runner(env), sleep=lambda s: None)
    assert err_code(str(e.value))[0] == "err.warp.dns_not_restored" and "Ethernet" in str(e.value)
    st = D.load_state()
    assert st["enabled"] and st["services"] == {"Ethernet": []} and env.dns["Wi-Fi"] == ["1.1.1.1", "1.0.0.1"]
    assert {D.LABEL, D.GUARD_LABEL} <= env.agents and D.SNIPPET.exists()
    env.fail_set = None
    assert D.doh_off(run=env.run) == ["Ethernet"] and env.dns["Ethernet"] == [] and not D.load_state()["enabled"]


def test_off_restores_a_service_that_was_disabled_meanwhile(env):
    on(env)
    env.off.append("Ethernet")
    assert "Ethernet" in D.doh_off(run=env.run) and env.dns["Ethernet"] == [] and D.load_state()["services"] == {}


def test_guard_is_idle_when_disabled_and_clears_itself(env):
    assert D.guard_once(run=env.run, probe=env.probe, sleep=lambda s: None) == "idle"


def test_guard_ok_while_the_chain_answers(env):
    on(env)
    assert D.guard_once(run=env.run, probe=env.probe, sleep=lambda s: None) == "ok"
    assert D.load_state()["enabled"]


def guard(env, at, up=(), plain=True, router=False):
    """One guard round at second `at`; `up` = the chain answers, `plain` = the provider's plain DNS answers, `router` = the network's own DNS answers."""

    def probe(host, port, name, timeout=0):
        ok = bool(up) if host == D.LISTEN_HOST else router if host == env.router else plain
        return ["1.2.3.4"] if ok else None

    return D.guard_once(run=env.run, probe=probe, sleep=lambda s: None, now=lambda: at)


def test_guard_falls_back_only_after_the_grace_and_comes_back_by_itself(env, capsys):
    on(env)
    assert guard(env, 100) == "waiting" and guard(env, 130) == "waiting"
    assert env.dns["Wi-Fi"] == [D.LISTEN_HOST]
    assert guard(env, 100 + D.GRACE) == "held" and guard(env, 200) == "held"
    st = D.load_state()
    assert env.dns["Wi-Fi"] == ["1.1.1.1", "1.0.0.1"] and env.dns["Ethernet"] == [] and st["enabled"] and st["held"]
    assert D.GUARD_LABEL in env.agents and D.LABEL in env.agents, "the guard must stay alive to turn it on again"
    assert D.status(run=env.run, probe=env.probe)["held"]
    assert guard(env, 230, up=True) == "restored"
    st = D.load_state()
    assert set(map(tuple, env.dns.values())) == {(D.LISTEN_HOST,)} and "held" not in st and st["services"]["Wi-Fi"] == ["1.1.1.1", "1.0.0.1"]
    assert "sementara" in capsys.readouterr().out


def test_guard_changes_nothing_while_the_network_is_not_ready(env):
    """Regression 2026-12-23: after the Mac restarted the network was not ready yet, and the guard turned encrypted DNS off for good."""
    on(env)
    for at in (0, 15, 60, 600):
        assert guard(env, at, plain=False) == "offline"
    assert env.dns["Wi-Fi"] == [D.LISTEN_HOST] and D.load_state()["enabled"]
    assert guard(env, 615, up=True) == "ok"


def test_guard_counts_the_grace_again_after_an_answer(env):
    on(env)
    assert guard(env, 100) == "waiting" and guard(env, 115, up=True) == "ok"
    assert guard(env, 100 + D.GRACE) == "waiting"


def test_turning_off_while_held_keeps_the_original_dns(env):
    on(env)
    guard(env, 0), guard(env, 1), guard(env, 1 + D.GRACE + 1)
    D.doh_off(run=env.run)
    st = D.load_state()
    assert env.dns["Wi-Fi"] == ["1.1.1.1", "1.0.0.1"] and not st["enabled"] and not {"held", "since", "through"} & set(st)
    assert guard(env, 500, up=True) == "idle" and env.dns["Wi-Fi"] == ["1.1.1.1", "1.0.0.1"]


def test_turning_off_during_a_guard_check_is_not_undone(env):
    """The chain answers again right when the user turns it off: the guard must not point macOS DNS at the chain that was just stopped."""
    on(env)
    guard(env, 0), guard(env, 1), guard(env, 1 + D.GRACE + 1)
    assert D.load_state()["held"]

    def probe(host, port, name, timeout=0):
        if D.load_state()["enabled"]:
            D.doh_off(run=env.run)
        return ["1.2.3.4"]

    assert D.guard_once(run=env.run, probe=probe, sleep=lambda s: None, now=lambda: 500) == "idle"
    assert env.dns["Wi-Fi"] == ["1.1.1.1", "1.0.0.1"] and not D.load_state()["enabled"]


def test_guard_notices_a_dead_chain_whose_old_answers_are_still_cached(env):
    """dnscrypt-proxy keeps an answer for at least 40 minutes. The guard always used to ask for example.com, so a DoH blocked by the network looked healthy
    all that time, while every other name was looked up without encryption (measured with the real dnscrypt-proxy and dnsmasq, 2026-12-24)."""
    on(env)
    cache, blocked = set(), False

    def probe(host, port, name, timeout=0):
        if host == D.LISTEN_HOST and blocked and name not in cache:
            return None
        cache.add(name)
        return ["1.2.3.4"]

    turn = lambda at: D.guard_once(run=env.run, probe=probe, sleep=lambda s: None, now=lambda: at)
    assert turn(0) == "ok" and D.status(run=env.run, probe=probe)["upstream_ok"]
    blocked = True
    s = D.status(run=env.run, probe=probe)
    assert not s["upstream_ok"] and not s["system_ok"]
    assert [turn(100), turn(100 + D.GRACE)] == ["waiting", "held"]


def test_one_lost_question_is_not_a_dead_dns(env):
    """The System page said that DNS had fallen back to the way without encryption, while only one UDP packet had been lost or was late (measured 2026-12-29)."""
    on(env)
    asked = []

    def probe(host, port, name, timeout=0):
        asked.append(port)
        return None if asked.count(port) == 1 else ["1.2.3.4"]

    s = D.status(run=env.run, probe=probe)
    assert s["upstream_ok"] and s["system_ok"]
    s = D.status(run=env.run, probe=lambda *a, **k: None)
    assert not s["upstream_ok"] and not s["system_ok"]


@pytest.mark.parametrize("rcode,want", [(0, ["1.2.3.4"]), (3, []), (2, None), (5, None)])
def test_a_name_that_does_not_exist_is_still_an_answer(rcode, want):
    """A random name is answered with NXDOMAIN; that proves the question arrived. SERVFAIL and REFUSED do not."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))

        def serve():
            q, who = s.recvfrom(512)
            s.sendto(reply(int.from_bytes(q[:2], "big"), [] if rcode else ["1.2.3.4"], rcode=rcode), who)

        threading.Thread(target=serve, daemon=True).start()
        assert D.query_a("127.0.0.1", s.getsockname()[1], "example.com") == want


def tunnel(state, strict=True):
    (tun.DIR / "box").mkdir(parents=True, exist_ok=True)
    st = {
        "v": 1,
        "state": state,
        "reason": "",
        "port": 40300,
        "strict": strict,
        "answers": True,
        "left": 0,
        "since": 1,
        "beat": int(time.time()),
        "changed": "",
        "nonce": "0" * 16,
        "kept": False,
        "link": 1,
    }
    (tun.DIR / "box/status.json").write_text(json.dumps(st))
    assert tun.raw_status()["state"] == state


def test_the_fallback_stays_inside_the_connection_while_all_apps_is_on(env):
    """Router DNS is on the home network, outside the TUN. Going back to it while All apps is on, also in strict mode, shows all site names to the operator."""
    env.dns["Wi-Fi"] = []  # automatic from the router, the default state
    on(env)
    tunnel("on")
    guard(env, 100), guard(env, 100 + D.GRACE)
    assert D.load_state()["held"] and set(map(tuple, env.dns.values())) == {("1.1.1.1",)}
    tunnel("off")  # turned off while held: back to the original DNS
    assert guard(env, 200) == "held" and env.dns["Wi-Fi"] == []
    tunnel("held")
    assert guard(env, 215) == "held" and env.dns["Wi-Fi"] == ["1.1.1.1"]
    assert guard(env, 230, up=True) == "restored" and env.dns["Wi-Fi"] == [D.LISTEN_HOST]
    D.doh_off(run=env.run)
    assert env.dns["Wi-Fi"] == [] and "through" not in D.load_state()


def test_guard_falls_back_on_a_network_that_only_allows_its_own_dns(env):
    """Offices and hotels often block all outside DNS. That used to be taken for a lost internet connection, so DNS was dead as long as the Mac was there."""
    on(env)
    assert guard(env, 100, plain=False, router=True) == "waiting"
    assert guard(env, 100 + D.GRACE, plain=False, router=True) == "held" and env.dns["Ethernet"] == []


def test_the_routers_own_dns_is_not_asked_while_all_apps_is_on(env):
    on(env)
    tunnel("held")  # its connection is dead and strict mode holds traffic; the router still answers, but that is not a way out
    for at in (0, 60, 600):
        assert guard(env, at, plain=False, router=True) == "offline"
    assert env.dns["Wi-Fi"] == [D.LISTEN_HOST]


def test_a_network_service_that_appears_later_is_encrypted_too(env):
    """A USB adapter or hotspot that was just added uses the router's DNS, while the panel says encrypted DNS is on."""
    on(env)
    env.dns["USB 10/100/1000 LAN"] = ["198.51.100.7"]
    assert guard(env, 0, up=True) == "ok" and env.dns["USB 10/100/1000 LAN"] == [D.LISTEN_HOST]
    env.dns["Wi-Fi"] = ["198.51.100.9"]  # changed by the user afterwards: left alone
    guard(env, 15, up=True)
    assert env.dns["Wi-Fi"] == ["198.51.100.9"]
    env.dns["Wi-Fi Rumah"] = [D.LISTEN_HOST]  # renamed while it is on
    guard(env, 30, up=True)
    D.doh_off(run=env.run)
    assert env.dns["USB 10/100/1000 LAN"] == ["198.51.100.7"] and env.dns["Wi-Fi Rumah"] == [], "must not be left pointing to a chain that has stopped"


def test_a_new_service_that_refuses_is_tried_again(env):
    on(env)
    env.dns["Baru"], env.fail_set = [], "Baru"
    assert guard(env, 0, up=True) == "ok" and "Baru" not in D.load_state()["services"]
    env.fail_set = None
    guard(env, 15, up=True)
    assert env.dns["Baru"] == [D.LISTEN_HOST]


def test_guard_tolerates_a_blip(env):
    on(env)
    answers = iter([None, ["1.2.3.4"]])
    assert D.guard_once(run=env.run, probe=lambda *a, **k: next(answers), sleep=lambda s: None) == "ok"
    assert D.load_state()["enabled"]


# ----------------------------------------------------------------- test, status, validation


def test_test_flags_interception_and_masks_addresses(env):
    seen = {("1.1.1.1", 53): ["198.51.100.133"], (D.LISTEN_HOST, D.UPSTREAM_PORT): ["104.22.225.71"], (D.LISTEN_HOST, D.SYSTEM_PORT): ["104.22.225.71"]}
    r = D.test("cloudflare", probe=lambda h, p, n, t=0: seen.get((h, p)), nsid=lambda ip: False)
    assert r["intercepted"] and r["system_uses_doh"]
    assert (r["plain"], r["doh"]) == ("198.51.*.*", "104.22.*.*")
    assert "193" not in str(r) and "225" not in str(r)


def test_two_addresses_of_the_same_provider_are_not_an_interception(env):
    """Google leaves through a different address every time, and Cloudflare uses different addresses for plain DNS and DoH (measured 2026-12-24)."""
    probe = lambda h, p, n, t=0: ["104.22.1.1"] if h == "1.1.1.1" else ["172.70.9.9"]
    r = D.test("cloudflare", probe=probe, nsid=lambda ip: True)
    assert not r["intercepted"] and r["plain"] and r["doh"] and not r["carried"]
    assert D.test("cloudflare", probe=probe, nsid=lambda ip: False)["intercepted"]


def test_plain_dns_answered_by_our_own_tunnel_is_not_an_interception(env):
    tunnel("on")
    r = D.test("quad9", probe=lambda h, p, n, t=0: ["104.22.1.1"] if h == "9.9.9.9" else ["74.63.1.1"], nsid=lambda ip: False)
    assert r["carried"] and not r["intercepted"] and r["plain"] == ""


@pytest.mark.parametrize("tag,want", [(b"sin14", True), (b"", False), (None, False)])
def test_a_provider_is_recognised_by_the_name_its_server_gives(tag, want):
    """NSID (RFC 5001). All three providers send it; an operator that intercepts does not (both measured 2026-12-24)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))

        def serve():
            q, who = s.recvfrom(512)
            assert q[10:12] == b"\x00\x01" and q.endswith(struct.pack(">HHIHHH", 41, 1232, 0, 4, 3, 0))
            r = bytearray(reply(int.from_bytes(q[:2], "big"), ["1.2.3.4"]))
            if tag is not None:
                r[10:12] = b"\x00\x01"
                r += b"\x00" + struct.pack(">HHIH", 41, 1232, 0, 8 + 4 + len(tag)) + struct.pack(">HHI", 10, 4, 7) + struct.pack(">HH", 3, len(tag)) + tag
            s.sendto(bytes(r), who)

        threading.Thread(target=serve, daemon=True).start()
        assert D.has_nsid("127.0.0.1", s.getsockname()[1]) is want


def test_test_not_intercepted_when_both_paths_agree():
    r = D.test("cloudflare", probe=lambda h, p, n, t=0: ["104.22.1.1"])
    assert not r["intercepted"]


def test_test_cannot_claim_interception_without_a_doh_answer():
    r = D.test("cloudflare", probe=lambda h, p, n, t=0: ["198.51.100.9"] if p == 53 and h == "1.1.1.1" else None)
    assert not r["intercepted"] and r["doh"] == ""


def test_test_rejects_unknown_provider():
    with pytest.raises(D.DohError):
        D.test("evil.example")


def test_status_shape_and_ours_flag(env):
    on(env)
    s = D.status(run=env.run, probe=env.probe)
    assert s["enabled"] and s["agent"] and s["guard"] and s["snippet"] and s["upstream_ok"] and s["system_ok"]
    assert {x["name"]: x["ours"] for x in s["services"]} == {"Wi-Fi": True, "Ethernet": True, "Thunderbolt Bridge": True}
    assert s["providers"] == list(D.PROVIDERS)


@pytest.mark.parametrize("name", ["", "-x", "a\nb", "Wi-Fi\n", "*Wi-Fi", "x" * 129, "Wi-Fi\x00"])  # there is no shell, so ';' and '$' are just characters
def test_set_dns_rejects_hostile_service_names(name):
    with pytest.raises(D.DohError, match="tidak valid"):
        D.set_dns(name, ["127.0.0.1"], run=lambda *a, **k: pytest.fail("must not be run"))


def test_get_dns_ignores_garbage_lines():
    run = lambda argv, timeout=15: subprocess.CompletedProcess(argv, 0, "1.1.1.1\nbukan-ip\n999\n8.8.8.8\n1.2.3.400\n", "")  # noqa: E731
    assert D.get_dns("Wi-Fi", run) == ["1.1.1.1", "8.8.8.8"]


def test_list_services_skips_disabled_and_note_line(env):
    assert D.list_services(env.run) == ["Wi-Fi", "Ethernet", "Thunderbolt Bridge"]


def test_install_agent_waits_for_bootout_and_retries_transient_bootstrap_error(monkeypatch, tmp_path):
    """Regression 2026-12-16: bootstrap right after bootout failed with 'Bootstrap failed: 5: Input/output error'
    because launchd had not finished removing the old agent; repeated a dozen or so seconds later, it worked."""
    calls, waits = [], []
    state = {"print_loaded": 2, "bootstrap_fail": 1}

    def launchctl(*a):
        calls.append(a[0])
        if a[0] == "print":
            state["print_loaded"] -= 1
            return subprocess.CompletedProcess(list(a), 0 if state["print_loaded"] >= 0 else 113, "", "")
        if a[0] == "bootstrap" and state["bootstrap_fail"]:
            state["bootstrap_fail"] -= 1
            return subprocess.CompletedProcess(list(a), 5, "", "Bootstrap failed: 5: Input/output error")
        return subprocess.CompletedProcess(list(a), 0, "", "")

    monkeypatch.setattr(D, "AGENTS", tmp_path / "agents")
    monkeypatch.setattr(D, "LOG", tmp_path / "log" / "doh.log")
    monkeypatch.setattr(D, "_launchctl", launchctl)
    monkeypatch.setattr(launchd, "_sleep", waits.append)
    D._install_agent(D.LABEL, D.agent_plist())
    assert calls[0] == "bootout"
    assert calls.count("print") == 3, "must wait until the old agent is really gone"
    assert calls.count("bootstrap") == 2 and calls[-1] == "bootstrap"


def test_install_agent_gives_up_with_a_clear_error_after_retries(monkeypatch, tmp_path):
    def launchctl(*a):
        if a[0] == "print":
            return subprocess.CompletedProcess(list(a), 113, "", "")
        rc = 5 if a[0] == "bootstrap" else 0
        return subprocess.CompletedProcess(list(a), rc, "", "Bootstrap failed: 5: Input/output error" if rc else "")

    monkeypatch.setattr(D, "AGENTS", tmp_path / "agents")
    monkeypatch.setattr(D, "LOG", tmp_path / "log" / "doh.log")
    monkeypatch.setattr(D, "_launchctl", launchctl)
    with pytest.raises(D.DohError, match="gagal dipasang: Bootstrap failed: 5"):
        D._install_agent(D.LABEL, D.agent_plist())


def test_guard_removing_itself_deletes_its_file_before_launchd_kills_it(tmp_path, monkeypatch):
    class Killed(BaseException):
        pass

    def launchctl(*a):
        raise Killed

    monkeypatch.setattr(D, "AGENTS", tmp_path)
    monkeypatch.setattr(D, "_launchctl", launchctl)
    f = tmp_path / f"{D.GUARD_LABEL}.plist"
    f.write_text("x")
    with pytest.raises(Killed):
        D._remove_agent(D.GUARD_LABEL)
    assert not f.exists()


def test_guard_command_writes_nothing_when_nothing_happened(monkeypatch, capsys):
    import types

    monkeypatch.setattr(D, "guard_once", lambda: "ok")
    assert D.doh_cmd(types.SimpleNamespace(act="guard")) == 0
    assert capsys.readouterr().out == ""


def test_status_says_when_warp_answers_dns_instead_of_the_chosen_provider(env):
    """Regression 2026-12-24: the card said Google, although full WARP had replaced the macOS DNS and test sites saw Cloudflare."""
    on(env)
    assert D.status(run=env.run, probe=env.probe)["taken_by"] == ""
    env.scutil = "DNS configuration\n\nresolver #1\n  nameserver[0] : 127.0.2.2\n  nameserver[1] : 127.0.2.3\n"
    assert D.status(run=env.run, probe=env.probe)["taken_by"] == "warp"
