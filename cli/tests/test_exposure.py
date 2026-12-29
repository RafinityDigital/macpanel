"""macpanel sys exposure: lsof parsing, classification of bind addresses, and merging (pure, no network)."""

import pytest
from labcli import exposure as E

LSOF = """p100
cnginx
f6
n*:80
f7
n*:443
p101
cnginx
f6
n*:80
f7
n*:443
p200
cmailpit
f6
n127.0.0.1:1025
f7
n127.0.0.1:8025
p300
cpostgres
n[::1]:5432
n127.0.0.1:5432
p400
cpython3.14
n100.64.0.10:9119
p500
cControlCenter
n*:5000
"""


def test_parse_lsof_dedupes_workers_and_keeps_distinct_binds():
    rows = E.parse_lsof(LSOF)
    keys = {(r["cmd"], r["bind"], r["port"]) for r in rows}
    assert ("nginx", "*", 80) in keys and ("nginx", "*", 443) in keys
    assert sum(1 for r in rows if r["cmd"] == "nginx") == 2, "two nginx workers on the same port should become one row per port"
    assert {r["pid"] for r in rows if r["cmd"] == "nginx"} == {100}, "the lowest pid should be kept"
    assert ("postgres", "[::1]", 5432) in keys and ("postgres", "127.0.0.1", 5432) in keys, "IPv4 and IPv6 are two different listeners"
    assert ("python3.14", "100.64.0.10", 9119) in keys


def test_parse_lsof_ignores_garbage():
    assert E.parse_lsof("") == []
    assert E.parse_lsof("nx:80\n") == [], "an n line without a known process should be ignored"
    assert E.parse_lsof("p1\ncx\nn*:abc\nn*:0\nn*:70000\nnnocolon\n") == [], "an invalid port should be ignored"
    assert E.parse_lsof("pabc\ncx\nn*:80\n") == [], "a pid that is not a number should be ignored"


def test_classify_bind():
    c = E.classify_bind
    assert c("127.0.0.1") == "loopback" and c("[::1]") == "loopback" and c("::1") == "loopback" and c("localhost") == "loopback"
    assert c("*") == "all" and c("0.0.0.0") == "all" and c("[::]") == "all" and c("") == "all"
    assert c("100.64.0.10") == "tailnet" and c("100.64.0.1") == "tailnet" and c(".".join(["100", str(127), "255", "254"])) == "tailnet"
    assert c("100.63.255.255") == "lan", "just outside 100.64.0.0/10"
    assert c("100.128.0.1") == "lan"
    assert c("fd7a:115c:a1e0::1") == "tailnet" and c("[fd7a:115c:a1e0:ab12::5]") == "tailnet"
    assert c("192.168.0.103") == "lan" and c("10.0.0.5") == "lan" and c("8.8.8.8") == "lan"
    assert c("fe80::1%en0") == "lan" and c("[fe80::1]") == "lan"
    assert c("aneh-bukan-ip") == "lan", "unknown should be treated with care (not as loopback)"


def test_is_system_path():
    assert E.is_system_path("/System/Library/CoreServices/ControlCenter.app/Contents/MacOS/ControlCenter")
    assert E.is_system_path("/usr/libexec/rapportd") and E.is_system_path("/usr/sbin/sshd")
    assert not E.is_system_path("/usr/bin/python3"), "/usr/bin can contain user scripts: not system"
    assert not E.is_system_path("/opt/homebrew/opt/mailpit/bin/mailpit")
    assert not E.is_system_path("") and not E.is_system_path(None)
    assert not E.is_system_path("/Users/someuser/System/evil"), "must start with it, not contain it"


def test_build_scope_reachability_and_hidden():
    rows = E.parse_lsof(LSOF)
    paths = {100: "/opt/homebrew/bin/nginx", 200: "/opt/homebrew/opt/mailpit/bin/mailpit", 500: "/System/Library/CoreServices/ControlCenter.app/Contents/MacOS/ControlCenter"}
    reach = {80, 443, 5000, 22, 8025}  # 8025 is reachable although lsof calls it loopback: it must not be reported as LAN
    out = E.build(rows, paths, reach, "192.168.0.103")
    by = {(r["proc"], r["port"], r["bind"]): r for r in out}
    n80 = by[("nginx", 80, "*")]
    assert n80["scope"] == "all" and n80["lan_reachable"] is True and n80["system"] is False and n80["hidden"] is False
    assert by[("mailpit", 8025, "127.0.0.1")]["scope"] == "loopback" and by[("mailpit", 8025, "127.0.0.1")]["lan_reachable"] is None, "loopback: no LAN test"
    assert by[("ControlCenter", 5000, "*")]["system"] is True
    assert by[("python3.14", 9119, "100.64.0.10")]["scope"] == "tailnet" and by[("python3.14", 9119, "100.64.0.10")]["lan_reachable"] is None
    hidden = [r for r in out if r["hidden"]]
    assert [(h["proc"], h["port"], h["service"]) for h in hidden] == [("?", 22, "ssh")], "a reachable port that lsof does not explain"
    assert hidden[0]["scope"] == "all" and hidden[0]["lan_reachable"] is True and hidden[0]["pid"] is None


def test_build_without_lan_ip_reports_unknown_not_false():
    out = E.build(E.parse_lsof(LSOF), {}, set(), None)
    nginx = next(r for r in out if r["proc"] == "nginx")
    assert nginx["lan_reachable"] is None, "LAN IP unknown = unknown, not 'unreachable'"


def test_build_unreachable_wildcard_is_false():
    out = E.build(E.parse_lsof(LSOF), {}, {443}, "192.168.0.103")
    assert next(r for r in out if r["port"] == 80)["lan_reachable"] is False
    assert next(r for r in out if r["port"] == 443)["lan_reachable"] is True


def test_build_sorts_exposed_first_and_caps_size():
    out = E.build(E.parse_lsof(LSOF), {}, {80}, "1.2.3.4")
    scopes = [r["scope"] for r in out]
    assert scopes.index("loopback") > max(i for i, s in enumerate(scopes) if s != "loopback"), "non-loopback should come first"
    many = [{"pid": i, "cmd": f"c{i}", "bind": "*", "port": 1000 + i} for i in range(1, 500)]
    assert len(E.build(many, {}, set(), "1.2.3.4")) <= E.MAX_LISTENERS


def test_scan_finds_only_open_ports_on_local_socket():
    import socket

    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]
    try:
        found = E.scan("127.0.0.1", [port, port + 1, 1], timeout=0.3)
        assert port in found and (port + 1) not in found
    finally:
        srv.close()
    assert E.probe("127.0.0.1", port) is False, "must be unreachable after it is closed"


def test_pf_guarded_ports_reads_only_our_block_rules(tmp_path):
    (tmp_path / "macminiops-x").write_text(
        "pass in quick on lo0 all\n"
        "block drop in quick proto tcp from any to any port 21118\n"
        "block drop in quick proto udp from any to any port { 21119 }\n"
        "block drop in quick proto tcp from any to any port { 7000, 7001 }\n"
    )
    (tmp_path / "other").write_text("block drop in quick proto tcp from any to any port 9999\n")
    assert E.pf_guarded_ports(str(tmp_path)) == {21118, 7000, 7001}
    assert E.pf_guarded_ports(str(tmp_path / "tidak-ada")) == set()


@pytest.mark.parametrize(
    "helper,want",
    [
        ({"reachable": False}, {8080, 5432, 21118}),  # without the helper: what is written down is the only evidence
        ({"reachable": True, "pf_enabled": True, "active": [8080]}, {8080, 21118}),  # 5432 is written down but not loaded by the kernel
        ({"reachable": True, "pf_enabled": False, "active": [8080, 5432]}, set()),  # the rules exist, but pf itself is off
    ],
)
def test_a_port_counts_as_guarded_only_when_the_rule_is_really_active(monkeypatch, helper, want):
    """The panel said "guarded by firewall" without a warning while pf was off or the rule was not loaded. 21118: the old RustDesk lock, in its own anchor."""
    from labcli import firewall

    monkeypatch.setattr(E, "pf_guarded_ports", lambda directory=None: {8080, 5432, 21118})
    monkeypatch.setattr(firewall, "read_ports_file", lambda path=None: {8080: "tailnet", 5432: "none"})
    monkeypatch.setattr(firewall, "helper_info", lambda call=None: {"pf_enabled": None, "active": [], **helper})
    assert E.guarded_ports() == want


def test_build_marks_guarded_only_when_reachable_and_listed():
    rows = [
        {"cmd": "RustDesk", "pid": 1, "port": 21118, "bind": "*"},
        {"cmd": "Other", "pid": 2, "port": 5000, "bind": "*"},
    ]
    out = {r["port"]: r for r in E.build(rows, {}, {21118, 5000}, "192.0.2.1", {21118})}
    assert out[21118]["pf_guarded"] is True and out[5000]["pf_guarded"] is False
    out = {r["port"]: r for r in E.build(rows, {}, set(), "192.0.2.1", {21118})}
    assert out[21118]["pf_guarded"] is False, "not reachable: no mark needed"


def test_service_name_only_for_registered_ports(monkeypatch):
    """IANA names for high ports are misleading (9100 = hp-pdl-datastr); only ports <1024 use them."""
    from labcli import exposure as ex

    monkeypatch.setattr(ex.socket, "getservbyport", lambda p, proto: {22: "ssh", 443: "https", 9100: "hp-pdl-datastr", 3001: "redwood-broker"}[p])
    assert ex.service_name(22) == "ssh" and ex.service_name(443) == "https"
    for p in (1024, 3001, 9100, 9101, 65535):
        assert ex.service_name(p) == ""
    assert ex.service_name(0) == "" and ex.service_name(-1) == ""
