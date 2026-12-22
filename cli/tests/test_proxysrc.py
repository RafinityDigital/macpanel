"""Tes sumber proxy: validasi, pin kunci host SSH, kerahasiaan login proxy kustom, registry, pembuat konfigurasi. Tanpa jaringan dan tanpa launchd nyata."""

import json
import subprocess

import pytest
from labcli import proxysrc as P

FP = "SHA256:" + "A" * 43
FP2 = "SHA256:" + "B" * 43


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
    key = home / ".ssh" / "vps_key"
    key.write_text("PRIVATE")
    key.chmod(0o600)
    return home, key


def keyscan_run(match_fp=FP, lines=("vps.example ssh-ed25519 AAAA",)):
    calls = []

    def run(argv, timeout=30, input=None):
        calls.append(argv)
        if argv[0] == P.KEYSCAN:
            return subprocess.CompletedProcess(argv, 0, "# c\n" + "\n".join(lines) + "\n", "")
        if argv[0] == P.KEYGEN:
            return subprocess.CompletedProcess(argv, 0, f"256 {match_fp} vps.example (ED25519)\n", "")
        raise AssertionError(argv)

    run.calls = calls
    return run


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


@pytest.mark.parametrize("bad", ["", "a b", "a;b", "1abc", "x" * 40, "u\n"])
def test_check_user_rejects(bad):
    with pytest.raises(P.SourceError):
        P.check_user(bad)


@pytest.mark.parametrize("bad", ["", "a b", "pa\nss", "x" * 129, "tab\tx", "é"])
def test_check_cred_rejects_spaces_control_and_non_ascii(bad):
    with pytest.raises(P.SourceError):
        P.check_cred(bad, "x")


def test_key_path_rules(env):
    home, key = env
    assert P.check_key_path(str(key), home) == str(key)
    with pytest.raises(P.SourceError, match="absolut"):
        P.check_key_path("vps_key", home)
    with pytest.raises(P.SourceError, match=r"\.\."):
        P.check_key_path(str(home / ".ssh" / ".." / ".ssh" / "vps_key"), home)
    other = home / "elsewhere"
    other.write_text("x")
    other.chmod(0o600)
    with pytest.raises(P.SourceError, match=r"~/\.ssh"):
        P.check_key_path(str(other), home)
    (home / ".ssh" / "link").symlink_to(key)
    with pytest.raises(P.SourceError, match="symlink"):
        P.check_key_path(str(home / ".ssh" / "link"), home)
    key.chmod(0o644)
    with pytest.raises(P.SourceError, match="longgar"):
        P.check_key_path(str(key), home)
    with pytest.raises(P.SourceError, match="tidak ditemukan"):
        P.check_key_path(str(home / ".ssh" / "tidak-ada"), home)


def test_key_content_is_never_read(env, monkeypatch):
    home, key = env
    monkeypatch.setattr(type(key), "read_text", lambda *a, **k: (_ for _ in ()).throw(AssertionError("kunci privat dibaca")), raising=False)
    monkeypatch.setattr(type(key), "read_bytes", lambda *a, **k: (_ for _ in ()).throw(AssertionError("kunci privat dibaca")), raising=False)
    P.check_key_path(str(key), home)


def test_mask_ip_never_shows_middle():
    assert P.mask_ip("109.123.232.156") == "109.123.*.*" and P.mask_ip("8.8.4.4") == "8.8.*.*" and P.mask_ip("") == "(kosong)"
    assert P.mask_ip("2001:db8::9") == "2001:db8::*"


# ---- pin kunci host


def test_pin_accepts_only_matching_fingerprint_and_writes_only_that_line(env):
    home, _ = env
    kh = home / "kh"
    run = keyscan_run(FP, ("vps.example ssh-ed25519 AAAA", "vps.example ssh-rsa BBBB"))
    assert P.pin_host_key("vps.example", 22, FP, kh, run) == "ssh-ed25519"
    assert kh.read_text() == "vps.example ssh-ed25519 AAAA\n" and oct(kh.stat().st_mode & 0o777) == "0o600"


def test_pin_rejects_mismatch_and_writes_nothing(env):
    home, _ = env
    kh = home / "kh"
    with pytest.raises(P.SourceError, match="TIDAK cocok"):
        P.pin_host_key("vps.example", 22, FP2, kh, keyscan_run(FP))
    assert not kh.exists()


@pytest.mark.parametrize("bad", ["", "SHA256:short", "MD5:aa:bb", "sha256:" + "A" * 43, "SHA256:" + "A" * 43 + "x", None])
def test_pin_rejects_malformed_fingerprint_before_any_network_call(env, bad):
    home, _ = env
    run = keyscan_run()
    with pytest.raises(P.SourceError):
        P.pin_host_key("vps.example", 22, bad, home / "kh", run)
    assert run.calls == []


def test_pin_fails_when_host_is_silent(env):
    home, _ = env

    def run(argv, timeout=30, input=None):
        return subprocess.CompletedProcess(argv, 1, "", "")

    with pytest.raises(P.SourceError, match="tidak menjawab"):
        P.pin_host_key("vps.example", 22, FP, home / "kh", run)


def test_pin_validates_host_and_port_first(env):
    home, _ = env
    run = keyscan_run()
    with pytest.raises(P.SourceError):
        P.pin_host_key("bad host", 22, FP, home / "kh", run)
    with pytest.raises(P.SourceError):
        P.pin_host_key("vps.example", 0, FP, home / "kh", run)
    assert run.calls == []


# ---- ssh argv


def test_ssh_argv_is_strict_loopback_and_never_trusts_first_use(env):
    home, key = env
    s = {"port": 40100, "ssh_port": 2222, "key": str(key), "user": "tunnel", "host": "vps.example"}
    a = P.ssh_argv(s, str(home / "kh"))
    j = " ".join(a)
    assert a[0] == "/usr/bin/ssh" and "-D 127.0.0.1:40100" in j and "StrictHostKeyChecking=yes" in j and "BatchMode=yes" in j
    assert "UserKnownHostsFile=" + str(home / "kh") in j and "GlobalKnownHostsFile=/dev/null" in j and "IdentitiesOnly=yes" in j
    assert "ExitOnForwardFailure=yes" in j and a[-1] == "tunnel@vps.example" and "accept-new" not in j and "StrictHostKeyChecking=no" not in j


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


# ---- registry dan operasi


def test_add_custom_stores_password_0600_outside_registry(env):
    home, _ = env
    P.add_source("kantor", "custom", {"scheme": "http", "host": "up.example", "up_port": 3128, "user": "u1"}, secret="Rahasia-123")
    reg = (P.REG).read_text()
    assert "Rahasia-123" not in reg, "password tidak boleh ada di registry"
    f = P.SECRETS / "kantor"
    assert f.read_text() == "Rahasia-123" and oct(f.stat().st_mode & 0o777) == "0o600"
    assert oct(P.DIR.stat().st_mode & 0o777) == "0o700" and oct(P.REG.stat().st_mode & 0o777) == "0o600"


def test_describe_never_returns_the_password(env):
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
    assert set(P.load()["sources"]) == {"tor"}, "yang gagal tidak boleh tersimpan"


def test_ports_are_unique_and_per_kind(env):
    a = P.add_source("c1", "custom", {"scheme": "http", "host": "h.example", "up_port": 1})
    b = P.add_source("c2", "custom", {"scheme": "http", "host": "h.example", "up_port": 1})
    t = P.add_source("tor", "tor", {})
    assert len({a["port"], b["port"], t["port"]}) == 3 and a["port"] == 40200 and t["port"] == 40010


def test_add_ssh_pins_host_key_and_records_no_secret(env):
    home, key = env
    rec = P.add_source("vps1", "ssh", {"host": "vps.example", "ssh_port": 22, "user": "tunnel", "key": str(key), "fingerprint": FP}, run=keyscan_run(FP))
    assert rec["key_type"] == "ssh-ed25519" and (P.DIR / "known_hosts-vps1").exists()
    assert "PRIVATE" not in P.REG.read_text()


def test_add_ssh_with_wrong_fingerprint_registers_nothing(env):
    home, key = env
    with pytest.raises(P.SourceError, match="TIDAK cocok"):
        P.add_source("vps1", "ssh", {"host": "vps.example", "ssh_port": 22, "user": "tunnel", "key": str(key), "fingerprint": FP2}, run=keyscan_run(FP))
    assert P.load()["sources"] == {} and not (P.DIR / "known_hosts-vps1").exists()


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
    assert P.active_id() == "warp", "Tor yang belum bootstrap tidak boleh jadi sumber aktif"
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
    assert P.active_id() == "kantor" and (P.SECRETS / "kantor").exists(), "yang ditolak tidak boleh berubah sedikit pun"


def test_a_source_the_system_proxy_still_points_at_is_refused_even_when_not_chosen(env, monkeypatch):
    _chosen(monkeypatch, "warp")
    monkeypatch.setattr(P, "sysproxy_rows", lambda: [{"service": "Wi-Fi", "enabled": True, "port": 40200}])
    with pytest.raises(P.SourceError, match="masih menyala"):
        P.remove_source("kantor")
    monkeypatch.setattr(P, "sysproxy_rows", lambda: [{"service": "Wi-Fi", "enabled": True, "port": 40000}])
    assert P.remove_source("kantor") == "dihapus" and P.active_id() == "warp", "proxy sistem lewat koneksi lain bukan halangan"


def test_removing_the_chosen_source_leaves_nothing_chosen_and_cancels_the_guard_plan(env, monkeypatch, capsys):
    from labcli import cli
    from labcli import warp as W

    _chosen(monkeypatch)
    W.save_state({"services": {}, "guard": {"auto_off": {"at": 1.0}}, "last_off": {"off_at": 1.0}})
    assert P.egress_cmd(cli.build_parser().parse_args(["egress", "remove", "kantor"])) == 0
    assert "tidak ada koneksi yang dipilih" in capsys.readouterr().out
    assert json.loads(P.REG.read_text()) == {"active": None, "sources": {}} and not (P.SECRETS / "kantor").exists()
    assert P.active_id() is None and P.status({"proxy_port": 40000, "installed": True})["active"] is None, "tidak boleh kembali ke WARP diam-diam"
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
        return subprocess.CompletedProcess(argv, 0, "109.123.232.156\n", "")

    r = P.test_source("tor", run)
    assert r["different"] is True and r["is_tor"] is True and r["via"] == "185.220.*.*"
    assert "101.5" not in json.dumps(r) and "232.156" not in json.dumps(r), "IP penuh tidak boleh keluar"


def test_bootstrap_retries_transient_launchd_io_error(env):
    """Regresi: bootstrap tepat setelah bootout bisa gagal 'Bootstrap failed: 5' selagi launchd masih melepas job lama."""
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
