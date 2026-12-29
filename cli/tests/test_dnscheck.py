"""macpanel sys dns: two paths (this Mac and the tailnet), causes, repair steps, and time limits when DNS is down. A fake DNS server runs on loopback; no real
resolver, dnsmasq, or Tailscale is touched."""

import json
import socket
import struct
import threading
import time

import pytest
from labcli import dnscheck as D

ME, OLD = "100.64.0.9", "100.64.0.5"
MINE = {"127.0.0.1", "192.168.1.10", ME}
RESOLVER = "# catatan\nnameserver 127.0.0.1\nport 5354\n"
CONF = ["port=53", f"listen-address=127.0.0.1,{ME}", f"address=/lab/{ME}"]


def answers(table):
    """Fake ask(): {(server, port): ip | "" | None | {name: ip}}."""

    def ask(server, port, name, timeout=1):
        v = table.get((server, port))
        return v.get(name, v.get("*")) if isinstance(v, dict) else v

    return ask


@pytest.fixture(autouse=True)
def machine(tmp_path, monkeypatch):
    """dnsmasq is installed, the local resolver agent exists, the configuration files are in a temporary folder."""
    conf, local, plist, opt = tmp_path / "dnsmasq.conf", tmp_path / "dns-local.conf", tmp_path / "agent.plist", tmp_path / "opt"
    conf.write_text("\n".join(CONF))
    local.write_text("address=/lab/127.0.0.1\n")
    plist.write_text(f"<plist version='1.0'><dict><key>ProgramArguments</key><array><string>dnsmasq</string><string>-C</string><string>{local}</string></array></dict></plist>")
    opt.mkdir()
    monkeypatch.setattr(D, "DNSMASQ_CONF", conf)
    monkeypatch.setattr(D, "DNSMASQ_D", tmp_path / "d")
    monkeypatch.setattr(D, "DNSMASQ_OPT", opt)
    monkeypatch.setattr(D, "AGENT_PLIST", plist)
    monkeypatch.setattr(D, "HOSTS", tmp_path / "hosts")
    monkeypatch.setattr(D, "RESOLVER_DIR", tmp_path / "resolver")
    monkeypatch.setattr(D.dnslock, "old_installed", lambda: True)  # started by Homebrew
    return tmp_path


def mac(resolver=RESOLVER, table=None, seen="127.0.0.1", run=lambda a: "loaded", port=53):
    return D.check_mac("lab", "panel.lab", resolver, MINE, port, ask=answers(table if table is not None else {("127.0.0.1", 5354): "127.0.0.1"}), lookup=lambda n: seen, run=run)


def net(ts=("running", ME, [ME]), ip=ME, lines=CONF, server=ME):
    return D.check_tailnet("lab", "panel.lab", ts, lines, ask=answers({(server, 53): ip}))


def codes(s):
    return [x["code"] for x in s["steps"]]


# ---------------------------------------------------------------- this Mac


def test_mac_ok_through_local_resolver():
    s = mac()
    assert (s["state"], s["ip"], s["server"], s["port"], s["steps"]) == ("ok", "127.0.0.1", "127.0.0.1", 5354, [])


def test_mac_down_names_the_agent_even_when_the_main_dnsmasq_is_fine():
    s = mac(table={("127.0.0.1", 53): ME})
    assert (s["state"], s["cause"]) == ("down", "local")
    assert s["steps"][0]["cmd"] == "launchctl kickstart -k gui/$(id -u)/com.macminiops.dns-local"


def test_mac_down_agent_not_loaded_is_bootstrapped():
    s = mac(table={}, run=lambda a: None)
    assert s["steps"][0]["cmd"].startswith("launchctl bootstrap gui/$(id -u) ")


def test_mac_without_the_local_agent_uses_the_main_dnsmasq(monkeypatch, tmp_path):
    monkeypatch.setattr(D, "AGENT_PLIST", tmp_path / "tidak-ada")
    ok = mac("nameserver 127.0.0.1\n", {("127.0.0.1", 53): ME}, seen=ME)
    assert (ok["state"], ok["ip"], ok["port"]) == ("ok", ME, 53)
    assert mac("nameserver 127.0.0.1\n", {})["steps"] == [D.restart_main()]


def test_mac_dnsmasq_not_installed(monkeypatch, tmp_path):
    monkeypatch.setattr(D, "DNSMASQ_OPT", tmp_path / "tidak-ada")
    s = mac("nameserver 127.0.0.1\n", {})
    assert (s["cause"], codes(s)) == ("nodnsmasq", ["install", "lock"])
    s = mac(None, seen="")
    assert (s["cause"], codes(s)) == ("nodnsmasq", ["install", "lock"]), "macpanel dns lock writes /etc/resolver too"
    s = net(("running", ME, []), ip=None)
    assert codes(s) == ["install", "lock", "route"] and s["steps"][1]["cmd"] == "macpanel dns lock --tailnet"


@pytest.fixture
def locked(tmp_path, monkeypatch):
    """Locked dnsmasq: the configuration in the root folder counts, the Homebrew file no longer does."""
    d = tmp_path / "Library" / "MacPanelDNS"
    d.mkdir(parents=True)
    (d / "apply.sh").write_text("")
    (d / "dnsmasq.conf").write_text("\n".join(CONF))
    monkeypatch.setattr(D, "DNSMASQ_OPT", tmp_path / "missing")  # the copy keeps running even when the package is removed
    return d


def test_locked_dnsmasq_is_fixed_with_its_own_command(locked):
    """Editing the Homebrew file no longer changes anything, so the old steps would mislead."""
    s = net(("running", ME, None), ip=None, lines=[f"listen-address=127.0.0.1,{OLD}", f"address=/lab/{OLD}"])
    assert (s["cause"], s["steps"]) == ("stale", [dict(code="lock", cmd="macpanel dns lock --tailnet")])
    assert net(ip="", lines=[])["steps"] == [dict(code="lock", cmd="macpanel dns lock --tailnet")]
    s = net(ip=None)
    assert (s["cause"], s["steps"]) == ("local", [dict(code="lock", cmd="macpanel dns lock")])
    s = D.check_mac("lab", "panel.lab", "nameserver 127.0.0.1\n", {"127.0.0.1"}, ask=answers({("127.0.0.1", 53): OLD}), lookup=lambda n: "")
    assert (s["cause"], s["steps"]) == ("address", [dict(code="lock", cmd="macpanel dns lock --local")])
    s = mac("nameserver 127.0.0.1\n", {("127.0.0.1", 53): ""})
    assert (s["cause"], codes(s)) == ("norecord", ["lock"])


def test_a_dnsmasq_that_was_never_started_is_not_sent_the_old_way(monkeypatch):
    """After install.sh dnsmasq is installed but not running; one command writes the rule and /etc/resolver, and starts it."""
    monkeypatch.setattr(D.dnslock, "old_installed", lambda: False)
    wide = [dict(code="lock", cmd="macpanel dns lock --tailnet")]
    s = mac(None, seen="")
    assert (s["cause"], s["steps"]) == ("noresolver", wide)
    monkeypatch.setattr(D, "AGENT_PLIST", D.DNSMASQ_OPT / "missing")
    assert mac("nameserver 127.0.0.1\n", {})["steps"] == [dict(code="lock", cmd="macpanel dns lock")]
    assert net(ip="", lines=[])["steps"] == wide


def test_the_report_shows_the_configuration_that_is_really_used(locked, monkeypatch, machine, capsys):
    (machine / "dnsmasq.conf").write_text("address=/lab/203.0.113.66\n")
    monkeypatch.setattr(D, "tld", lambda: "lab")
    monkeypatch.setattr(D, "TS_EXES", ())
    monkeypatch.setattr(D, "own_ips", lambda: MINE)
    monkeypatch.setattr(D, "site_hosts", lambda z: [])
    monkeypatch.setattr(D.check_mac, "__defaults__", (53, D.ask, lambda n: "", lambda a: None))
    D.sys_dns()
    assert json.loads(capsys.readouterr().out)["config"] == CONF


def test_mac_no_resolver_file():
    assert mac(None, seen=ME)["state"] == "ok"  # the system's DNS (e.g. Tailscale) is what answers
    s = mac(None, seen="", port=5300)
    assert (s["state"], s["cause"], codes(s)) == ("down", "noresolver", ["resolver"])
    assert s["steps"][0]["cmd"].endswith("printf 'nameserver 127.0.0.1\\nport 5300\\n' | sudo tee /etc/resolver/lab")
    assert mac(None, seen=None)["state"] == "down"  # dscacheutil takes too long
    s = mac(None, seen="93.184.216.34")
    assert (s["state"], s["cause"], codes(s)) == ("wrong", "elsewhere", ["resolver"])


def test_mac_wrong_address_edits_the_file_that_answers(machine):
    s = mac(table={("127.0.0.1", 5354): OLD})
    assert (s["state"], s["ip"], s["cause"], codes(s)) == ("wrong", OLD, "address", ["edit", "restart"])
    assert "address=/lab/127.0.0.1|" in s["steps"][0]["cmd"] and s["steps"][0]["cmd"].endswith("dns-local.conf")


def test_mac_hosts_file_and_stale_cache():
    assert (mac(seen="10.0.0.7")["state"], mac(seen="10.0.0.7")["cause"]) == ("wrong", "hosts")
    assert codes(mac(seen="")) == ["flush"]
    assert mac(seen=None)["state"] == "ok"  # not read in time is no proof that it is broken


def test_mac_unknown_name_and_remote_server():
    assert mac("nameserver 127.0.0.1\n", {("127.0.0.1", 53): ""})["cause"] == "norecord"
    s = mac("nameserver 100.100.100.100\n", {})
    assert (s["cause"], s["steps"]) == ("remote", [])


# ---------------------------------------------------------------- tailnet devices


def test_tailnet_ok():
    s = net()
    assert (s["state"], s["ip"], s["route"], s["steps"]) == ("ok", ME, "set", [])


@pytest.mark.parametrize("state", ["absent", "stopped"])
def test_tailnet_off_is_not_an_error(state):
    s = net((state, None, None))
    assert (s["state"], s["cause"], s["steps"]) == ("off", state, [])


def test_tailnet_dnsmasq_down():
    s = net(ip=None)
    assert (s["state"], s["cause"], codes(s)) == ("down", "local", ["restart"])


def test_tailnet_ip_changed_fixes_address_listener_and_console():
    s = net(("running", ME, [OLD]), ip=None, lines=[f"listen-address=127.0.0.1,{OLD}", f"address=/lab/{OLD}"], server=OLD)
    assert (s["state"], s["cause"], codes(s)) == ("down", "otherserver", ["route"])
    s = net(("running", ME, None), ip=None, lines=[f"listen-address=127.0.0.1,{OLD}", f"address=/lab/{OLD}"])
    assert (s["cause"], codes(s), s["route"]) == ("stale", ["edit", "restart"], "unknown")
    assert f"address=/lab/{ME}|" in s["steps"][0]["cmd"] and f"listen-address=127.0.0.1,{ME}|" in s["steps"][0]["cmd"]


def test_tailnet_loopback_wildcard_is_wrong_for_other_devices():
    s = net(ip="127.0.0.1", lines=["address=/lab/127.0.0.1"])
    assert (s["state"], s["ip"], s["cause"], codes(s)) == ("wrong", "127.0.0.1", "stale", ["edit", "restart"])
    assert "listen-address" not in s["steps"][0]["cmd"]


def test_tailnet_missing_split_dns_is_a_failure_even_if_dnsmasq_answers():
    s = net(("running", ME, []))
    assert (s["state"], s["cause"], s["route"]) == ("down", "noroute", "none")
    assert s["steps"] == [dict(code="route", ip=ME, zone="lab")]


def test_tailnet_old_tailscale_cannot_report_split_dns():
    assert (net(("running", ME, None))["state"], net(("running", ME, None))["route"]) == ("ok", "unknown")


def test_tailnet_other_dns_server_with_the_right_answer_is_fine():
    assert net(("running", ME, ["100.64.0.1"]), server="100.64.0.1")["state"] == "ok"


def test_parse_tailscale():
    st = json.dumps(dict(BackendState="Running", Self=dict(TailscaleIPs=["fd7a::1", ME])))
    assert D.parse_tailscale(st, json.dumps(dict(SplitDNSRoutes={"test.": [dict(Addr=ME)]})), "test") == ("running", ME, [ME])
    assert D.parse_tailscale(st, json.dumps(dict(SplitDNSRoutes={})), "lab")[2] == []
    assert D.parse_tailscale(st, "bukan json", "lab")[2] is None
    assert D.parse_tailscale(json.dumps(dict(BackendState="Stopped")), None, "lab") == ("stopped", None, None)
    assert D.parse_tailscale(None, None, "lab") == ("stopped", None, None)


# ---------------------------------------------------------------- sites


def test_only_sites_with_a_wrong_address_are_listed():
    table = {("127.0.0.1", 5354): {"*": "127.0.0.1", "b.lab": "10.0.0.7"}, (ME, 53): {"*": ME, "c.lab": None}}
    got = D.check_sites(["a.lab", "b.lab", "c.lab", "d.lab"], mac(), net(), MINE, ME, {"d.lab": "10.0.0.8"}, ask=answers(table))
    assert sorted((b["name"], b["where"], b["ip"]) for b in got) == [("b.lab", "mac", "10.0.0.7"), ("c.lab", "tailnet", None), ("d.lab", "mac", "10.0.0.8")]


def test_dead_path_is_not_repeated_per_site():
    assert D.check_sites(["a.lab"] * 50, mac(table={}), net(ip=None), MINE, ME, {}, ask=answers({})) == []


# ---------------------------------------------------------------- parsers and network


def test_parsers():
    assert D.parse_resolver(RESOLVER) == (["127.0.0.1"], 5354)
    assert D.parse_resolver("nameserver fd7a::53\n") == ([], 53)
    assert D.wildcard(["address=/lab/test/1.2.3.4"], "test") == "1.2.3.4"
    assert D.wildcard(["address=/lab/1.2.3.4"], "test") is None
    assert D.hosts_file("127.0.0.1 localhost\n::1 localhost\n10.0.0.7 A.lab b.lab # x\n") == {"localhost": "127.0.0.1", "a.lab": "10.0.0.7", "b.lab": "10.0.0.7"}


def serve(reply):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))

    def loop():
        while True:
            try:
                q, who = s.recvfrom(2048)
            except OSError:
                return
            r = reply(q)
            if r:
                s.sendto(r, who)

    threading.Thread(target=loop, daemon=True).start()
    return s


def test_ask_reads_a_real_answer_and_nxdomain():
    good = serve(lambda q: q[:2] + b"\x81\x80\x00\x01\x00\x01\x00\x00\x00\x00" + q[12:] + b"\xc0\x0c" + struct.pack(">HHIH", 1, 1, 0, 4) + bytes([127, 0, 0, 1]))
    none = serve(lambda q: q[:2] + b"\x81\x83\x00\x01\x00\x00\x00\x00\x00\x00" + q[12:])
    try:
        assert D.ask("127.0.0.1", good.getsockname()[1], "panel.lab") == "127.0.0.1"
        assert D.ask("127.0.0.1", none.getsockname()[1], "panel.lab") == ""
    finally:
        good.close(), none.close()


def test_report_stays_fast_when_every_dns_path_hangs(monkeypatch, machine, capsys):
    """Worst case: the server accepts the queries but stays silent, and every command hangs, with 60 sites."""
    mute = serve(lambda q: None)
    port = mute.getsockname()[1]
    (machine / "resolver").mkdir()
    (machine / "resolver/lab").write_text(f"nameserver 127.0.0.1\nport {port}\n")
    monkeypatch.setattr(D, "tld", lambda: "lab")
    monkeypatch.setattr(D, "site_hosts", lambda z: [f"s{i}.lab" for i in range(60)])
    monkeypatch.setattr(D, "TS_EXES", ("/bin/sleep",))
    monkeypatch.setattr(D, "own_ips", lambda: MINE)
    monkeypatch.setattr(D, "CMD_S", 0.5)
    monkeypatch.setattr(D, "run_quick", lambda argv, timeout=0.5: time.sleep(0.5))
    t = time.monotonic()
    D.sys_dns()
    took = time.monotonic() - t
    mute.close()
    r = json.loads(capsys.readouterr().out)
    assert r["mac"]["state"] == "down" and r["sites"] == dict(total=60, bad=[])
    assert took < 2.5, took


def test_report_reads_another_tld(monkeypatch, machine, capsys):
    monkeypatch.setattr(D, "tld", lambda: "home.arpa")
    monkeypatch.setattr(D, "TS_EXES", ())
    monkeypatch.setattr(D, "own_ips", lambda: MINE)
    monkeypatch.setattr(D, "site_hosts", lambda z: [])
    monkeypatch.setattr(D, "system_lookup", lambda n: "")
    monkeypatch.setattr(D.check_mac, "__defaults__", (53, D.ask, lambda n: "", lambda a: None))
    D.sys_dns()
    r = json.loads(capsys.readouterr().out)
    assert r["tld"] == "home.arpa" and r["tailnet"]["cause"] == "absent" and r["resolver"] is None
    assert r["mac"]["steps"][0]["cmd"].endswith("/etc/resolver/home.arpa")
    # Old clients still read these keys
    assert {"wildcard", "tailscale_ip", "wildcard_matches_tailscale", "responding", "rows", "config"} <= set(r)
