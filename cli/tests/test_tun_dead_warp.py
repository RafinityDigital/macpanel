"""Pindah koneksi selagi WARP mode penuh (cakupan Semua aplikasi) mati. Sisi root = tun.sh asli dengan route tiruan (test_tun.Root); tiap uji
koneksi dijawab menurut tabel rute itu, jadi pagar dan rute WARP yang macet berlaku juga untuk ujinya."""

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
        """Sambungan biasa (gost, python, curl) dari Mac ini sampai ke SERVER?"""
        if root.tun_pid() or f"-inet -host {SERVER} 192.168.0.1" in root.routes():
            return True  # lewat inti (gost -> DIRECT), atau jalan langsung untuk server koneksi yang dipilih
        if (root.f / "warpif").exists():
            return (root.f / "inet").read_text().strip() == "204"  # WARP memegang rutenya; yang macet tidak meneruskan apa pun
        return not set(FENCE) <= set(root.routes())

    def restore(run=None, from_guard=False):  # WARP kembali ke mode proxy: rutenya dilepas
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
        root.set(inet="000")  # masih memegang rutenya, tetapi tidak meneruskan apa pun
    else:
        (root.f / "warpif").unlink()
    root.wait("held" if strict else "waiting", "dead")


@pytest.mark.parametrize("strict,stuck", [(True, False), (True, True), (False, True)])
def test_a_dead_warp_can_be_left_for_a_connection_that_works(root, mac, monkeypatch, strict, stuck):  # noqa: F811
    """Koneksi baru tidak bisa diuji lebih dulu: pagar mode ketat atau rute WARP yang macet ikut menahan ujinya. Menolaknya menutup jalan keluar
    persis saat dibutuhkan."""
    die(root, monkeypatch, strict, stuck)
    assert mac() is False, "ujinya sendiri tertahan"
    assert P.switch_to("vpn") is True
    root.wait("on")
    assert P.active_id() == "vpn" and root.status()["port"] == 40300


# ---- koneksi biasa (bukan WARP) yang mati di mode ketat: intinya masih jalan, jadi koneksi baru bisa diuji lebih dulu


def test_strict_mode_leaves_a_dead_connection_for_one_that_works(root, mac, monkeypatch):  # noqa: F811
    """Uji berkala yang dimulai lewat koneksi lama selesai sesudah pindah; hasil "mati"-nya bukan milik koneksi baru."""
    monkeypatch.setattr(warp, "is_strict", lambda state_path=None: True)
    P.save({"active": "a", "sources": {n: {"kind": "custom", "port": p, "scheme": "http", "host": "vpn.example", "up_port": 443, "user": ""} for n, p in (("a", 40200), ("vpn", 40300))}})
    root.put().trial(port=40200, strict=True).ask("confirm")
    root.wait("on")
    root.set(conn="000")
    root.wait("held", "dead")
    real = tun._write

    def write(text):
        if " set 40300 " in text:
            root.set(conn="204")  # lewat koneksi baru internetnya ada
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
    assert P.active_id() == "warp" and root.status()["port"] == 40000 and not root.proxy_on, "proxy sistem yang tadinya mati tidak boleh ikut menyala"


def test_a_healthy_warp_is_not_left_for_a_connection_that_reaches_nothing(root, mac, monkeypatch, err_code):  # noqa: F811
    monkeypatch.setattr(warp, "is_strict", lambda state_path=None: True)
    warp_kept(root, True)
    before, root.up_there = root.status()["nonce"], False
    with pytest.raises(P.SourceError) as e:
        P.switch_to("vpn")
    assert err_code(str(e.value))[0] == "err.px.switch_dead"
    assert P.active_id() == "warp" and root.status()["state"] == "on" and root.status()["nonce"] == before, "tidak ada yang dikirim ke sisi root"
