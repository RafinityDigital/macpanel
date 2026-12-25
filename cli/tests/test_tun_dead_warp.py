"""Switching connections while WARP full mode (All apps coverage) is down. Root side = the real tun.sh with a fake route (test_tun.Root); every test of a
connection is answered from that routing table, so the fence and a stuck WARP route apply to the test as well."""

import os

import pytest
from labcli import proxyacct, tun, warp, warpfull
from labcli import proxysrc as P
from test_tun import FENCE, root, warp_kept  # noqa: F401

SERVER = "93.184.216.34"
pytestmark = pytest.mark.macos


@pytest.fixture
def mac(root, monkeypatch):  # noqa: F811
    def out():
        """Does a normal connection (gost, python, curl) from this Mac reach SERVER?"""
        if root.tun_pid() or f"-inet -host {SERVER} 192.168.0.1" in root.routes():
            return True  # through the core (gost -> DIRECT), or the direct way for the server of the chosen connection
        if (root.f / "warpif").exists():
            return (root.f / "inet").read_text().strip() == "204"  # WARP holds its routes; a stuck one forwards nothing
        return not set(FENCE) <= set(root.routes())

    def restore(run=None, from_guard=False):  # WARP goes back to proxy mode: its routes are released
        (root.f / "warpif").unlink(missing_ok=True)
        root.set(inet="204")

    monkeypatch.setattr(tun, "DIR", root.dir)
    monkeypatch.setattr(tun, "ROOT_UID", os.getuid())
    monkeypatch.setattr(tun, "loaded", lambda: True)
    monkeypatch.setattr(tun, "tailscale_hosts", lambda run=None: [])
    monkeypatch.setattr(warpfull, "carries_udp", lambda port, timeout=4: False)
    monkeypatch.setattr(warpfull, "restore", restore)
    monkeypatch.setattr(warpfull, "begin", lambda run=None: None)
    monkeypatch.setattr(warpfull, "up", lambda run=None: root.set(warpif="utun6"))
    monkeypatch.setattr(proxyacct, "resolve", lambda hosts, **kw: {h: [SERVER] for h in hosts})
    monkeypatch.setattr(warp, "warp_info", lambda run=None: {"cli": True, "installed": True, "mode": "warp", "state": "connected", "proxy_port": 40000, "proxy_alive": False})
    monkeypatch.setattr(warp, "sysproxy_info", lambda *a, **k: {"enabled": False, "services": []})
    monkeypatch.setattr(warp, "proxy_alive", lambda *a, **k: True)
    monkeypatch.setattr(warp, "sysproxy_on", lambda *a, **k: root.proxy_on.append(1))
    monkeypatch.setattr(P, "alive", lambda port, timeout=2.0: True)
    monkeypatch.setattr(P, "upstream_up", lambda s, timeout=4.0: out(), raising=False)
    monkeypatch.setattr(P, "reaches", lambda port, run=None: out() and root.up_there, raising=False)
    monkeypatch.setattr(P, "outside", out, raising=False)
    root.up_there, root.proxy_on = True, []
    P.save({"active": "warp", "sources": {"vpn": {"kind": "custom", "port": 40300, "scheme": "http", "host": "vpn.example", "up_port": 443, "user": ""}}})
    return out


def die(root, monkeypatch, strict, stuck):  # noqa: F811
    monkeypatch.setattr(warp, "is_strict", lambda state_path=None: strict)
    warp_kept(root, strict)
    if stuck:
        root.set(inet="000")  # still holds its routes, but forwards nothing
    else:
        (root.f / "warpif").unlink()
    root.wait("held" if strict else "waiting", "dead")


@pytest.mark.parametrize("strict,stuck", [(True, False), (True, True), (False, True)])
def test_a_dead_warp_can_be_left_for_a_connection_that_works(root, mac, monkeypatch, strict, stuck):  # noqa: F811
    """A new connection cannot be tested first: the strict mode fence or a stuck WARP route holds back the test too. Refusing it closes the way out
    exactly when it is needed."""
    die(root, monkeypatch, strict, stuck)
    assert mac() is False, "the test itself is held back"
    assert P.switch_to("vpn") is True
    root.wait("on")
    assert P.active_id() == "vpn" and root.status()["port"] == 40300


# ---- a normal connection (not WARP) that is down in strict mode: its core still runs, so a new connection can be tested first


def test_strict_mode_leaves_a_dead_connection_for_one_that_works(root, mac, monkeypatch):  # noqa: F811
    """A periodic test that started through the old connection ends after the switch; its "down" result does not belong to the new connection."""
    monkeypatch.setattr(warp, "is_strict", lambda state_path=None: True)
    P.save({"active": "a", "sources": {n: {"kind": "custom", "port": p, "scheme": "http", "host": "vpn.example", "up_port": 443, "user": ""} for n, p in (("a", 40200), ("vpn", 40300))}})
    root.put().trial(port=40200, strict=True).ask("confirm")
    root.wait("on")
    root.set(conn="000")
    root.wait("held", "dead")
    real = tun._write

    def write(text):
        if " set 40300 " in text:
            root.set(conn="204")  # through the new connection there is internet
        real(text)

    monkeypatch.setattr(tun, "_write", write)
    assert P.switch_to("vpn") is True
    root.wait("on")
    assert P.active_id() == "vpn" and root.status()["port"] == 40300


@pytest.mark.parametrize("strict", [True, False])
def test_a_connection_that_is_dead_too_is_given_back(root, mac, monkeypatch, strict, err_code):  # noqa: F811
    die(root, monkeypatch, strict, True)
    root.up_there = False
    with pytest.raises(P.SourceError) as e:
        P.switch_to("vpn")
    assert err_code(str(e.value))[0] == "err.px.switch_dead"
    assert P.active_id() == "warp" and root.status()["port"] == 40000 and not root.proxy_on, "a system proxy that was off must not turn on as well"


def test_a_healthy_warp_is_not_left_for_a_connection_that_reaches_nothing(root, mac, monkeypatch, err_code):  # noqa: F811
    monkeypatch.setattr(warp, "is_strict", lambda state_path=None: True)
    warp_kept(root, True)
    before, root.up_there = root.status()["nonce"], False
    with pytest.raises(P.SourceError) as e:
        P.switch_to("vpn")
    assert err_code(str(e.value))[0] == "err.px.switch_dead"
    assert P.active_id() == "warp" and root.status()["state"] == "on" and root.status()["nonce"] == before, "nothing should be sent to the root side"
