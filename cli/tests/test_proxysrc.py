"""Proxy source tests: validation, old-version leftovers (SSH tunnel), secrecy of custom proxy logins, registry, config builder. No network or real launchd."""

import http.server
import json
import os
import socket
import subprocess
import threading
import time

import pytest
from labcli import proxyacct
from labcli import proxysrc as P


@pytest.fixture()
def env(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".ssh").mkdir(parents=True)
    monkeypatch.setattr(P, "HOME", home)
    monkeypatch.setattr(P, "DIR", home / ".config" / "proxy")
    monkeypatch.setattr(P, "REG", home / ".config" / "proxy" / "sources.json")
    monkeypatch.setattr(P, "SECRETS", home / ".config" / "proxy" / "secrets")
    monkeypatch.setattr(P, "LOGDIR", home / "Logs")
    monkeypatch.setattr(P, "AGENTS", home / "Agents")
    monkeypatch.setattr(P, "warp_info", lambda *a, **k: {"proxy_port": 40000})
    monkeypatch.setattr(P, "sysproxy_rows", lambda: [])
    return home


# ---- validasi


@pytest.mark.parametrize("bad", ["", "a b", "x;rm", "-a", "a" * 300, "ho$t", "a..b", "host\n", "ho st.com", "a_b.com"])
def test_check_host_rejects_garbage(bad):
    with pytest.raises(P.SourceError):
        P.check_host(bad)


def test_check_host_accepts_domain_and_ipv4():
    assert P.check_host("vps.example.com") == "vps.example.com" and P.check_host("203.0.113.9") == "203.0.113.9"


@pytest.mark.parametrize("bad", [0, 65536, -1, "22", True, None, 2.5])
def test_check_port_rejects(bad):
    with pytest.raises(P.SourceError):
        P.check_port(bad)


@pytest.mark.parametrize("bad", ["", "a b", "pa\nss", "x" * 129, "tab\tx", "é"])
def test_check_cred_rejects_spaces_control_and_non_ascii(bad):
    with pytest.raises(P.SourceError):
        P.check_cred(bad, "x")


def test_mask_ip_never_shows_middle():
    assert P.mask_ip("203.0.113.31") == "203.0.*.*" and P.mask_ip("8.8.4.4") == "8.8.*.*" and P.mask_ip("") == "(kosong)"
    assert P.mask_ip("2001:db8::9") == "2001:db8::*"


# ---- gost / tor


def test_gost_config_binds_loopback_and_keeps_login_in_config_only():
    c = P.gost_config(40200, "http", "up.example", 3128, "kantor", "s3cret-pw")
    assert c["services"][0]["addr"] == "127.0.0.1:40200"
    node = c["chains"][0]["hops"][0]["nodes"][0]
    assert node["addr"] == "up.example:3128" and node["connector"] == {"type": "http", "auth": {"username": "kantor", "password": "s3cret-pw"}}
    assert P.gost_config(1, "socks5", "h", 1)["chains"][0]["hops"][0]["nodes"][0]["connector"] == {"type": "socks5"}
    assert P.gost_config(1, "https", "h", 1)["chains"][0]["hops"][0]["nodes"][0]["dialer"]["type"] == "tls"
    with pytest.raises(P.SourceError):
        P.gost_config(1, "ftp", "h", 1)


def test_torrc_binds_loopback_only():
    t = P.torrc(40010, "/d", "/l")
    assert "SocksPort 127.0.0.1:40010" in t and "ClientOnly 1" in t and "ControlPort" not in t and "0.0.0.0" not in t


def test_launchd_plist_runs_keepalive_without_shell():
    pl = P.launchd_plist("tor", ["/opt/homebrew/bin/tor", "-f", "/x"])
    assert pl["Label"] == "com.macminiops.proxy.tor" and pl["KeepAlive"] is True and pl["ProgramArguments"][0] == "/opt/homebrew/bin/tor"
    assert all(a not in ("/bin/sh", "/bin/bash", "-c") for a in pl["ProgramArguments"])


# ---- registry and operations


def test_add_custom_stores_password_0600_outside_registry(env):
    P.add_source("kantor", "custom", {"scheme": "http", "host": "up.example", "up_port": 3128, "user": "u1"}, secret="Rahasia-123")
    reg = (P.REG).read_text()
    assert "Rahasia-123" not in reg, "the password must not be in the registry"
    f = P.SECRETS / "kantor"
    assert f.read_text() == "Rahasia-123" and oct(f.stat().st_mode & 0o777) == "0o600"
    assert oct(P.DIR.stat().st_mode & 0o777) == "0o700" and oct(P.REG.stat().st_mode & 0o777) == "0o600"


def test_describe_never_returns_the_password(env, monkeypatch):
    monkeypatch.setattr(P, "loaded", lambda sid, run=None: False)
    P.add_source("kantor", "custom", {"scheme": "socks5", "host": "up.example", "up_port": 1080, "user": "u1"}, secret="Rahasia-123")
    d = P.describe("kantor", P.load()["sources"]["kantor"], {"proxy_port": 40000})
    assert d["login"] is True and "Rahasia-123" not in json.dumps(d) and "password" not in json.dumps(d).lower()


def test_add_rejects_bad_input_and_duplicates(env):
    with pytest.raises(P.SourceError, match="jenis"):
        P.add_source("x1", "wireguard", {})
    with pytest.raises(P.SourceError, match="id"):
        P.add_source("Bad Id", "tor", {})
    with pytest.raises(P.SourceError, match="dicadangkan"):
        P.add_source("warp", "tor", {})
    P.add_source("tor", "tor", {})
    with pytest.raises(P.SourceError, match="sudah ada"):
        P.add_source("tor", "tor", {})
    with pytest.raises(P.SourceError, match="skema"):
        P.add_source("c1", "custom", {"scheme": "ftp", "host": "h.example", "up_port": 1})
    with pytest.raises(P.SourceError, match="password"):
        P.add_source("c2", "custom", {"scheme": "http", "host": "h.example", "up_port": 1, "user": "u"}, secret="has space")
    assert set(P.load()["sources"]) == {"tor"}, "what failed must not be saved"


def test_ports_are_unique_and_per_kind(env):
    a = P.add_source("c1", "custom", {"scheme": "http", "host": "h.example", "up_port": 1})
    b = P.add_source("c2", "custom", {"scheme": "http", "host": "h.example", "up_port": 1})
    t = P.add_source("tor", "tor", {})
    assert len({a["port"], b["port"], t["port"]}) == 3 and a["port"] == 40200 and t["port"] == 40010


def test_use_requires_a_listening_source(env, monkeypatch):
    P.add_source("tor", "tor", {})
    monkeypatch.setattr(P, "alive", lambda port, timeout=2.0: False)
    with pytest.raises(P.SourceError, match="belum melayani"):
        P.use_source("tor", {"proxy_port": 40000})
    assert P.active_id() == "warp"
    monkeypatch.setattr(P, "alive", lambda port, timeout=2.0: True)
    monkeypatch.setattr(P, "tor_progress", lambda log=None: 60)
    with pytest.raises(P.SourceError, match="belum siap"):
        P.use_source("tor", {"proxy_port": 40000})
    assert P.active_id() == "warp", "a Tor that has not bootstrapped must not become the active source"
    monkeypatch.setattr(P, "tor_progress", lambda log=None: 100)
    assert P.use_source("tor", {"proxy_port": 40000}) == "tor" and P.active_id() == "tor"
    with pytest.raises(P.SourceError, match="tidak ada"):
        P.use_source("nope", {"proxy_port": 40000})


def _chosen(monkeypatch, sid="kantor"):
    P.add_source("kantor", "custom", {"scheme": "http", "host": "h.example", "up_port": 1, "user": "u"}, secret="pw-1")
    monkeypatch.setattr(P, "bootout", lambda *a, **k: None)
    P.save({**P.load(), "active": sid})


def test_removing_the_chosen_source_is_refused_while_the_system_proxy_is_on(env, monkeypatch, err_code):
    _chosen(monkeypatch)
    monkeypatch.setattr(P, "sysproxy_rows", lambda: [{"service": "Wi-Fi", "enabled": True, "port": 40200}])
    with pytest.raises(P.SourceError) as e:
        P.remove_source("kantor")
    assert err_code(str(e.value))[0] == "err.vps.source_carries_proxy"
    assert P.active_id() == "kantor" and (P.SECRETS / "kantor").exists(), "what is refused must not change anything at all"


def test_stopping_what_the_system_proxy_uses_is_refused(env, monkeypatch, err_code):
    stopped = []
    _chosen(monkeypatch)
    monkeypatch.setattr(P, "bootout", lambda sid, *a, **k: stopped.append(sid))
    monkeypatch.setattr(P, "sysproxy_rows", lambda: [{"service": "Wi-Fi", "enabled": True, "port": 40200}])
    with pytest.raises(P.SourceError) as e:
        P.stop_source("kantor")
    assert err_code(str(e.value))[0] == "err.px.stop_in_use" and stopped == []
    monkeypatch.setattr(P, "sysproxy_rows", lambda: [{"service": "Wi-Fi", "enabled": False, "port": 40200}])
    assert P.stop_source("kantor") == "dihentikan" and stopped == ["kantor"]


def test_a_source_the_system_proxy_still_points_at_is_refused_even_when_not_chosen(env, monkeypatch):
    _chosen(monkeypatch, "warp")
    monkeypatch.setattr(P, "sysproxy_rows", lambda: [{"service": "Wi-Fi", "enabled": True, "port": 40200}])
    with pytest.raises(P.SourceError, match="masih menyala"):
        P.remove_source("kantor")
    monkeypatch.setattr(P, "sysproxy_rows", lambda: [{"service": "Wi-Fi", "enabled": True, "port": 40000}])
    assert P.remove_source("kantor") == "dihapus" and P.active_id() == "warp", "a system proxy through another connection is no obstacle"


def test_removing_the_chosen_source_leaves_nothing_chosen_and_cancels_the_guard_plan(env, monkeypatch, capsys):
    from labcli import cli
    from labcli import warp as W

    _chosen(monkeypatch)
    W.save_state({"services": {}, "guard": {"auto_off": {"at": 1.0}}, "last_off": {"off_at": 1.0}})
    assert P.egress_cmd(cli.build_parser().parse_args(["egress", "remove", "kantor"])) == 0
    assert "tidak ada koneksi yang dipilih" in capsys.readouterr().out
    assert json.loads(P.REG.read_text()) == {"active": None, "sources": {}} and not (P.SECRETS / "kantor").exists()
    assert P.active_id() is None and P.status({"proxy_port": 40000, "installed": True})["active"] is None, "must not go back to WARP silently"
    assert W.load_state() == {"services": {}}


def test_registry_without_the_active_field_still_means_warp(env):
    P.DIR.mkdir(parents=True, exist_ok=True)
    P.REG.write_text('{"sources": {}}')
    assert P.active_id() == "warp"
    P.save({"active": "sudah-hilang", "sources": {}})
    assert P.active_id() is None


def test_warp_is_listed_only_when_installed(env):
    ids = lambda s: [x["id"] for x in s["sources"]]  # noqa: E731
    on, off = P.status({"proxy_port": 40000, "installed": True}), P.status({"proxy_port": 40000, "installed": False})
    assert ids(on) == ["warp"] and on["active"] == "warp"
    assert ids(off) == [] and off["active"] is None


def test_every_port_the_panel_hands_out_is_recognised_as_its_own():
    from labcli import warp as W

    for base in P.BASE_PORT.values():
        assert W.panel_port(base) and W.panel_port(base + 89)
    assert W.panel_port(W.PROXY_PORT) and not W.panel_port(3128)


def test_warp_cannot_be_started_stopped_or_removed_here(env):
    for fn in (P.start_source, P.stop_source):
        with pytest.raises(P.SourceError, match="warp"):
            fn("warp")
    with pytest.raises(P.SourceError):
        P.remove_source("warp")


def test_start_requires_installed_binary(env, monkeypatch):
    P.add_source("tor", "tor", {})
    monkeypatch.setattr(P, "TOR_BIN", "/tidak/ada/tor")
    with pytest.raises(P.SourceError, match="belum terpasang"):
        P.start_source("tor")


def test_known_ports_includes_warp_and_registered(env):
    P.add_source("tor", "tor", {})
    assert P.known_ports() == {40000, 40010}


def test_load_survives_garbage_registry(env):
    P.DIR.mkdir(parents=True, exist_ok=True)
    P.REG.write_text("{{ bukan json")
    assert P.load() == {"active": "warp", "sources": {}}


def test_tor_progress_reads_last_percentage_and_survives_missing_log(tmp_path):
    log = tmp_path / "n.log"
    assert P.tor_progress(log) == 0
    log.write_text("x [notice] Bootstrapped 10% (conn)\nx [notice] Bootstrapped 85% (x)\n")
    assert P.tor_progress(log) == 85
    log.write_text("Bootstrapped 999% hmm")
    assert P.tor_progress(log) == 100
    log.write_text("tidak ada angka")
    assert P.tor_progress(log) == 0


def test_test_source_refuses_unready_tor_and_masks_ips(env, monkeypatch):
    P.add_source("tor", "tor", {})
    monkeypatch.setattr(P, "alive", lambda port, timeout=2.0: True)
    monkeypatch.setattr(P, "tor_progress", lambda log=None: 30)
    with pytest.raises(P.SourceError, match="30%"):
        P.test_source("tor")
    monkeypatch.setattr(P, "tor_progress", lambda log=None: 100)

    def run(argv, timeout=30, input=None):
        if "--socks5-hostname" in argv:
            return subprocess.CompletedProcess(argv, 0, json.dumps({"IsTor": True, "IP": "185.220.101.5"}), "")
        return subprocess.CompletedProcess(argv, 0, "203.0.113.31\n", "")

    r = P.test_source("tor", run)
    assert r["different"] is True and r["is_tor"] is True and r["via"] == "185.220.*.*"
    assert "101.5" not in json.dumps(r) and "232.156" not in json.dumps(r), "the full IP must not get out"


def test_bootstrap_retries_transient_launchd_io_error(env):
    """Regression: bootstrap right after bootout can fail with 'Bootstrap failed: 5' while launchd is still unloading the old job."""
    calls, state = [], {"linger": 1, "fail": 1}

    def run(argv, timeout=30, input=None):
        calls.append(argv[1])
        if argv[1] == "print":
            state["linger"] -= 1
            return subprocess.CompletedProcess(argv, 0 if state["linger"] >= 0 else 113, "", "")
        if argv[1] == "bootstrap" and state["fail"]:
            state["fail"] -= 1
            return subprocess.CompletedProcess(argv, 5, "", "Bootstrap failed: 5: Input/output error")
        return subprocess.CompletedProcess(argv, 0, "", "")

    P.bootstrap("tor", ["/bin/true"], run=run)
    assert calls == ["bootout", "print", "print", "bootstrap", "bootstrap"]


def test_bootstrap_still_fails_loudly_after_retries(env):
    def run(argv, timeout=30, input=None):
        rc = 5 if argv[1] == "bootstrap" else (113 if argv[1] == "print" else 0)
        return subprocess.CompletedProcess(argv, rc, "", "Bootstrap failed: 5: Input/output error" if rc == 5 else "")

    with pytest.raises(P.SourceError, match="launchctl gagal: Bootstrap failed: 5"):
        P.bootstrap("tor", ["/bin/true"], run=run)


# ---- leftovers of old versions: SSH tunnels and an unfinished VPS setup

OLD = {"kind": "ssh", "port": 40100, "host": "vps.example", "ssh_port": 22, "user": "u", "key": "/k", "known_hosts": "/kh"}


@pytest.fixture()
def legacy(env):
    P.DIR.mkdir(parents=True)
    P.AGENTS.mkdir(parents=True)
    P.save({"active": "vps", "sources": {"vps": dict(OLD), "tor": {"kind": "tor", "port": 40010}, "rusak": {"kind": "ssh"}, "aneh": 5}})
    (P.DIR / "pending.json").write_text(json.dumps({"vps-aman": {"host": "h", "ssh_port": 22, "user": "u"}, "lain": {}}))
    (P.DIR / "known_hosts-vps").write_text("x")
    P.plist_path("vps").write_text("x")
    calls = []

    def run(argv, timeout=30, input=None):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 113, "", "")

    return run, calls


def test_old_ssh_records_are_listed_but_never_chosen_or_started(legacy, monkeypatch, err_code):
    run, calls = legacy
    monkeypatch.setattr(P, "_run", run)
    d = P.status({"proxy_port": 40000, "installed": False})
    old = {s["id"]: s for s in d["sources"] if s["kind"] == "old"}
    assert set(old) == {"vps", "rusak", "vps-aman", "lain"} and d["active"] is None and "h" not in old["vps-aman"]
    assert all(s["alive"] is False and s["running"] is False for s in old.values())
    monkeypatch.setattr(P, "alive", lambda *a, **k: True)
    calls.clear()
    for fn in (P.start_source, P.use_source, P.test_source, lambda i: P.rename_source(i, "x")):
        with pytest.raises(P.SourceError) as e:
            fn("vps")
        assert err_code(str(e.value))[0] == "err.vps.unsupported"
    assert calls == []


def test_removing_an_old_ssh_record_takes_its_launchagent_but_not_ssh_files(legacy, env):
    run, calls = legacy
    key = env / ".ssh" / "macpanel_proxy_vps"
    key.write_text("k")
    assert P.remove_source("vps", run) == "dihapus"
    assert ["/bin/launchctl", "bootout", f"gui/{P._uid()}/com.macminiops.proxy.vps"] in calls
    assert not P.plist_path("vps").exists() and not (P.DIR / "known_hosts-vps").exists() and key.exists()
    assert P.load()["active"] is None and set(P.load()["sources"]) == {"tor", "rusak"}
    for sid in ("vps-aman", "lain"):
        assert P.remove_source(sid, run) == "dihapus"
    assert not (P.DIR / "pending.json").exists() and P.load_pending() == []
    with pytest.raises(P.SourceError, match="tidak ada"):
        P.remove_source("lain", run)


def test_an_old_ssh_record_still_carrying_the_system_proxy_is_refused(legacy, monkeypatch):
    monkeypatch.setattr(P, "sysproxy_rows", lambda: [{"enabled": True, "port": 40100}])
    with pytest.raises(P.SourceError) as e:
        P.remove_source("vps", legacy[0])
    assert str(e.value) == P.CARRIES


# ---- display names


def test_a_name_is_only_a_label(env, err_code):
    P.add_source("tor", "tor", {})
    P.add_source("kantor", "custom", {"scheme": "http", "host": "h.example", "up_port": 1}, name="Proxy kantor")
    before = P.load()["sources"]["tor"]["port"]
    P.rename_source("tor", "  Tor   rumah ")
    s = P.load()["sources"]["tor"]
    assert s["label"] == "Tor rumah" and s["port"] == before and P.display("tor", s) == "Tor rumah"
    for bad, code in [
        ("proxy KANTOR", "name_taken"),
        ("cloudflare warp", "name_taken"),
        ("x" * 41, "name_rule"),
        ("a\nb", "name_rule"),
        ("trojan://x", "name_rule"),
        ("password=abc", "name_rule"),
        ("a\u202eb", "name_rule"),
    ]:
        with pytest.raises(P.SourceError) as e:
            P.rename_source("tor", bad)
        assert err_code(str(e.value))[0] == f"err.vps.{code}", bad
    P.rename_source("tor", "")
    assert "label" not in P.load()["sources"]["tor"] and P.display("tor", {"kind": "tor"}) == "Tor"


# ---- changing a custom proxy


class Proc:
    def __init__(self):
        self.ended = False

    def terminate(self):
        self.ended = True

    def wait(self, t):
        return 0


@pytest.fixture()
def custom(env, monkeypatch):
    P.add_source("kantor", "custom", {"scheme": "http", "host": "lama.example", "up_port": 3128, "user": "u"}, secret="Sandi-Lama")
    box = {"exit": 0, "alive": True, "procs": [], "started": [], "loaded": True, "cfg": []}
    monkeypatch.setattr(P, "GOST_BIN", "/bin/ls")
    monkeypatch.setattr(P, "alive", lambda port, timeout=2.0: box["alive"] if port == 40200 else True)
    monkeypatch.setattr(P, "loaded", lambda *a: box["loaded"])
    monkeypatch.setattr(P, "bootstrap", lambda sid, argv, run=None: box["started"].append(json.loads((P.DIR / "gost-kantor.json").read_text())))

    def spawn(argv):
        box["cfg"].append(json.loads(open(argv[2]).read()))
        assert "Sandi" not in " ".join(argv)
        box["procs"].append(Proc())
        return box["procs"][-1]

    run = lambda argv, timeout=30, input=None: subprocess.CompletedProcess(argv, box["exit"], "203.0.113.9", "")  # noqa: E731
    box["edit"] = lambda opts, secret=None, **k: P.edit_custom("kantor", opts, secret, run=run, spawn=spawn, sleep=lambda s: None, **k)
    return box


def node(cfg):
    return cfg["chains"][0]["hops"][0]["nodes"][0]


def test_custom_edit_is_tried_on_another_port_first(custom):
    assert custom["edit"]({"host": "baru.example", "user": "u2"}, "Sandi-Baru") is True
    assert custom["cfg"][0]["services"][0]["addr"] != "127.0.0.1:40200" and custom["procs"][0].ended
    s = P.load()["sources"]["kantor"]
    assert (s["host"], s["up_port"], s["user"], s["port"]) == ("baru.example", 3128, "u2", 40200)
    assert (P.SECRETS / "kantor").read_text() == "Sandi-Baru" and node(custom["started"][-1])["addr"] == "baru.example:3128"
    assert not (P.DIR / "gost-0uji.json").exists()
    assert custom["edit"]({}) is False


def test_custom_edit_that_cannot_get_out_changes_nothing(custom, err_code):
    before = P.REG.read_text()
    custom["exit"] = 7
    with pytest.raises(P.SourceError) as e:
        custom["edit"]({"up_port": 9, "user": "u"}, "Sandi-Baru")
    assert err_code(str(e.value))[0] == "err.vps.edit_kept"
    assert P.REG.read_text() == before and (P.SECRETS / "kantor").read_text() == "Sandi-Lama" and custom["started"] == [] and custom["procs"][0].ended


def test_custom_edit_that_does_not_start_puts_the_old_one_back(custom):
    custom["alive"] = False
    with pytest.raises(P.SourceError, match="pengaturan lama tetap dipakai"):
        custom["edit"]({"up_port": 9, "user": "u"}, "Sandi-Baru")
    assert P.load()["sources"]["kantor"]["up_port"] == 3128 and (P.SECRETS / "kantor").read_text() == "Sandi-Lama"
    assert [node(c)["addr"] for c in custom["started"]] == ["lama.example:9", "lama.example:3128"]


def test_the_stored_login_is_never_sent_to_a_new_address(custom, err_code):
    with pytest.raises(P.SourceError) as e:
        custom["edit"]({"host": "jahat.example"})
    assert err_code(str(e.value))[0] == "err.vps.login_again" and custom["cfg"] == []
    custom["edit"]({"host": "baru.example"}, no_login=True)
    assert "auth" not in node(custom["cfg"][0])["connector"] and not (P.SECRETS / "kantor").exists() and P.load()["sources"]["kantor"]["user"] == ""


# ---- IP equal to the IP without a proxy


@pytest.mark.parametrize("direct,want", [("203.0.113.9", False), ("203.0.7.7", True), ("", None)])
def test_same_exit_ip_is_decided_on_full_addresses_and_remembered(env, monkeypatch, direct, want):
    P.add_source("kantor", "custom", {"scheme": "http", "host": "h.example", "up_port": 1})
    monkeypatch.setattr(P, "alive", lambda *a, **k: True)
    monkeypatch.setattr(P, "loaded", lambda sid, run=None: True)
    r = P.test_source("kantor", lambda argv, timeout=30, input=None: subprocess.CompletedProcess(argv, 0, "203.0.113.9" if "--socks5-hostname" in argv else direct, ""))
    d = next(s for s in P.status({"proxy_port": 40000})["sources"] if s["id"] == "kantor")
    assert r["different"] is want and d["check"]["different"] is want and r["via"] == "203.0.*.*"
    assert "113.9" not in json.dumps([r, d])


def test_a_stopped_source_does_not_come_back_at_the_next_login(env):
    """Connection agents use RunAtLoad: a plist left behind starts a stopped connection again after a reboot."""
    P.add_source("tor", "tor", {})
    ok = lambda argv, timeout=20: subprocess.CompletedProcess(argv, 1 if "print" in argv else 0, "", "")  # noqa: E731
    P.bootstrap("tor", ["/bin/echo"], ok)
    assert P.plist_path("tor").exists()
    P.stop_source("tor", ok)
    assert not P.plist_path("tor").exists() and "tor" in P.load()["sources"]


def test_a_custom_proxy_looks_up_its_own_server_name(monkeypatch, tmp_path):
    c = P.gost_config(1, "https", "up.example", 1)
    assert c["chains"][0]["hops"][0]["nodes"][0]["resolver"] == c["resolvers"][0]["name"]
    assert "resolvers" not in P.gost_config(1, "https", "203.0.113.4", 1) and "resolvers" not in P.gost_config(1, "https", "nas.local", 1)
    monkeypatch.setattr(P, "DIR", tmp_path)
    ran = []
    monkeypatch.setattr(P, "start_source", lambda sid, run=None: ran.append(sid))
    monkeypatch.setattr(P, "alive", lambda port: True)
    rec = {"kind": "custom", "scheme": "https", "host": "up.example", "up_port": 1, "port": 1}
    for old in ({}, {"resolvers": [{"name": "own", "nameservers": [{"addr": x} for x in proxyacct.OWN_DNS]}]}):  # from an old version
        (tmp_path / "gost-x.json").write_text(json.dumps(old))
        assert P.own_dns("x", rec) and ran.pop() == "x"
    (tmp_path / "gost-x.json").write_text(json.dumps(c))
    assert not P.own_dns("x", rec) and not P.own_dns("x", {**rec, "host": "203.0.113.4"}) and not P.own_dns("x", {"kind": "tor"}) and ran == []


@pytest.mark.parametrize("codes,want", [({}, False), ({"b": "204"}, True), ({"a": "403", "b": "302"}, False), ({"a": "204"}, True)])
def test_reaching_the_internet_takes_one_of_the_two_test_pages(monkeypatch, codes, want):
    from labcli import mihomo

    asked = []

    def run(argv, timeout=0):
        asked.append(argv)
        code = codes.get(argv[-1])
        return subprocess.CompletedProcess(argv, 0 if code else 97, code or "000", "")

    monkeypatch.setattr(mihomo, "TEST_URLS", ("a", "b"))
    assert P.reaches(40200, run) is want
    assert all("127.0.0.1:40200" in a and "-m" in a and a[1] == "-q" for a in asked), "through that port, with a time limit, without ~/.curlrc"


def test_names_under_a_local_domain_being_replaced_are_still_local(monkeypatch, tmp_path):
    """While the .lab suffix is being changed, the old one is still served; DNS on the internet knows neither of them."""
    from labcli import core

    monkeypatch.setattr(core, "OPS", tmp_path)
    (tmp_path / "tld").write_text("baru\n")
    (tmp_path / "tld-old").write_text("lama\n")
    assert [proxyacct.public_name(h) for h in ("vpn.baru", "VPN.Lama.", "vpn", "192.0.2.1", "2001:db8::1", "nas.tail1.ts.net", "vpn.contoh.example.")] == [False] * 6 + [True]


@pytest.mark.skipif(not os.access(P.GOST_BIN, os.X_OK), reason="needs gost")
@pytest.mark.parametrize("doh", ["refused", "silent"])
def test_a_network_that_blocks_doh_does_not_kill_a_custom_proxy(monkeypatch, tmp_path, doh):
    """The real gost on loopback: one as the target proxy, one as its connection. Only the fake plain DNS knows the server name."""

    def answer(sock):
        while True:
            try:
                q, who = sock.recvfrom(1024)
            except OSError:
                return
            i = 12
            while q[i]:
                i += q[i] + 1
            a = b"\xc0\x0c\x00\x01\x00\x01\x00\x00\x00\x3c\x00\x04\x7f\x00\x00\x01" if q[i + 1 : i + 3] == b"\x00\x01" else b""
            sock.sendto(q[:2] + b"\x81\x80" + q[4:6] + bytes([0, 1 if a else 0, 0, 0, 0, 0]) + q[12 : i + 5] + a, who)

    socks = [socket.socket(socket.AF_INET, k) for k in (socket.SOCK_DGRAM, socket.SOCK_STREAM, socket.SOCK_STREAM, socket.SOCK_STREAM, socket.SOCK_STREAM)]
    for k in socks:
        k.bind(("127.0.0.1", 0))
    dns, hole, dead, up, mine = socks
    ports = [k.getsockname()[1] for k in socks]
    hole.listen(50)  # accepts connections but never answers
    for k in (dead, up, mine):
        k.close()
    threading.Thread(target=answer, args=(dns,), daemon=True).start()
    site = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0), type("Situs", (http.server.BaseHTTPRequestHandler,), {"do_GET": lambda h: (h.send_response(204), h.end_headers()), "log_message": lambda *a: None})
    )
    threading.Thread(target=site.serve_forever, daemon=True).start()
    monkeypatch.setattr(proxyacct, "OWN_DNS", (f"https://127.0.0.1:{ports[1] if doh == 'silent' else ports[2]}/dns-query",))
    monkeypatch.setattr(proxyacct, "PLAIN_DNS", (f"udp://127.0.0.1:{ports[0]}",))
    server = {"services": [{"name": "u", "addr": f"127.0.0.1:{ports[3]}", "handler": {"type": "http"}, "listener": {"type": "tcp"}}]}
    procs = []
    try:
        for name, conf in (("up", server), ("mine", P.gost_config(ports[4], "http", "vpn.contoh.example", ports[3]))):
            (tmp_path / name).with_suffix(".json").write_text(json.dumps(conf))
            procs.append(subprocess.Popen([P.GOST_BIN, "-C", str(tmp_path / f"{name}.json")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        for port in ports[3:]:
            for _ in range(100):
                if P.alive(port):
                    break
                time.sleep(0.05)
        r = subprocess.run(
            ["/usr/bin/curl", "-q", "-s", "-m", "20", "-o", "/dev/null", "-w", "%{http_code}", "--socks5-hostname", f"127.0.0.1:{ports[4]}", f"http://127.0.0.1:{site.server_port}/"],
            capture_output=True,
            text=True,
        )
        assert (r.returncode, r.stdout) == (0, "204")
    finally:
        for p in procs:
            p.kill()
            p.wait()
        site.shutdown()
        site.server_close()
        dns.close(), hole.close()
