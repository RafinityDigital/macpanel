"""macpanel sys net: Tailscale parser, internet measurement, DNS, and the combined snapshot."""

import json
import os
import socket
import ssl
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from labcli import netcheck as nc

TS = {
    "BackendState": "Running",
    "Self": {"Online": True},
    "Peer": {"a": {"Online": True}, "b": {"Online": False}, "c": {"Online": True}, "d": {}},
    "Health": [],
}


def test_parse_tailscale_counts_online_peers():
    r = nc.parse_tailscale(json.dumps(TS))
    assert r == {"state": "Running", "self_online": True, "peers": 4, "peers_online": 2, "health": []}


def test_parse_tailscale_states_and_health():
    d = dict(TS, BackendState="NeedsLogin", Self={"Online": False}, Health=["a" * 300, "b", "c", "d"])
    r = nc.parse_tailscale(json.dumps(d))
    assert r["state"] == "NeedsLogin" and r["self_online"] is False
    assert len(r["health"]) == 3 and len(r["health"][0]) == 120  # cut: output from outside is not trusted


def test_parse_tailscale_missing_pieces_do_not_crash():
    r = nc.parse_tailscale(json.dumps({"BackendState": "Stopped"}))
    assert r == {"state": "Stopped", "self_online": False, "peers": 0, "peers_online": 0, "health": []}
    r = nc.parse_tailscale(json.dumps({"BackendState": "Running", "Peer": [1, 2], "Self": "x", "Health": "x"}))
    assert r["peers"] == 0 and r["self_online"] is False and r["health"] == []


def test_parse_tailscale_online_must_be_true_not_truthy():
    r = nc.parse_tailscale(json.dumps({"BackendState": "Running", "Peer": {"a": {"Online": "yes"}, "b": {"Online": 1}}}))
    assert r["peers_online"] == 0


def test_parse_tailscale_garbage_gives_none():
    for bad in ["", "bukan json", "[]", "{}", json.dumps({"BackendState": 5}), "null"]:
        assert nc.parse_tailscale(bad) is None


def clock_of(*vals):
    it = iter(vals)
    return lambda: next(it)


@pytest.fixture
def far(tmp_path):
    """Fake TLS server on loopback. As with the TUN, its TCP connection is accepted at once; only the answer is far away."""
    subprocess.run(
        ["/usr/bin/openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", tmp_path / "k", "-out", tmp_path / "c", "-days", "2", "-subj", "/CN=uji"], check=True, capture_output=True
    )
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(tmp_path / "c", tmp_path / "k")
    srv = socket.create_server(("127.0.0.1", 0))

    def serve():
        while True:
            try:
                with ctx.wrap_socket(srv.accept()[0], server_side=True) as c:
                    c.recv(1000)
                    time.sleep(0.2)
                    c.sendall(b"HTTP/1.1 301 Moved\r\n\r\n")
            except OSError:
                if srv.fileno() < 0:
                    return

    threading.Thread(target=serve, daemon=True).start()
    yield srv.getsockname()
    srv.close()


def test_latency_is_what_it_takes_to_get_an_answer_back(far):
    """While All apps is on, mihomo on this Mac answers TCP connections within 1 ms, so the time to connect is not the internet latency."""
    r = nc.internet(targets=[far])
    assert r["ok"] and 200 <= r["ms"] < 1500


@pytest.mark.parametrize("then", ["silent", "closes"])
def test_a_connection_accepted_on_this_mac_is_not_internet(monkeypatch, then):
    """A dead VPN connection: the TUN still accepts its connections, but nothing comes back."""
    monkeypatch.setattr(nc, "REPLY_S", 0.3, raising=False)
    with socket.create_server(("127.0.0.1", 0)) as srv:
        if then == "closes":
            threading.Thread(target=lambda: srv.accept()[0].close(), daemon=True).start()
        assert nc.internet(targets=[srv.getsockname()]) == {"ok": False, "ms": None, "tried": [{"host": "127.0.0.1", "ms": None}]}


def test_one_hanging_server_does_not_hide_the_one_that_answered(monkeypatch):
    monkeypatch.setattr(nc, "LIMIT_S", 2.5)
    probe = lambda h, p: time.sleep(20) if h == "b" else 7.0
    s = nc.net_snapshot("", ts=lambda: (None, None), inet=lambda: nc.internet((("a", 1), ("b", 1)), probe), dns=lambda n: {"name": n, "ok": True, "ms": 1})
    assert s["internet"] == {"ok": True, "ms": 7.0, "tried": [{"host": "a", "ms": 7.0}, {"host": "b", "ms": None}]}


def test_nothing_listening_is_none_not_zero():
    with socket.create_server(("127.0.0.1", 0)) as srv:
        gone = srv.getsockname()
    assert nc.internet(targets=[gone])["tried"] == [{"host": "127.0.0.1", "ms": None}]


def test_dns_that_never_answers_does_not_lose_the_whole_sample(tmp_path):
    """The panel discards samples older than 30 seconds. Silent DNS used to eat all of that time, so what showed up was "Connectivity monitoring stopped"
    and not dead DNS. Run as a separate process: a lookup that still hangs must not keep the process from exiting either."""
    code = (
        "import socket, time, sys\n"
        "socket.getaddrinfo = lambda *a, **k: time.sleep(20)\n"
        "from labcli import netcheck as nc\n"
        "nc.LIMIT_S = 1\n"
        "nc.tailscale_status.__defaults__, nc.internet.__defaults__ = (None,), ((), None)\n"
        "import json\n"
        "print(json.dumps(nc.net_snapshot('panel.lab', ts=lambda: (None, None), inet=lambda: {'ok': True, 'ms': 5.0, 'tried': []})))\n"
    )
    t = time.monotonic()
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60, env={**os.environ, "HOME": str(tmp_path), "PYTHONPATH": str(Path(nc.__file__).parents[1])})
    assert r.returncode == 0, r.stderr
    s = json.loads(r.stdout)
    assert s["dns_local"] == {"name": "panel.lab", "ok": False, "ms": None} and s["dns_public"]["ok"] is False and s["internet"]["ok"] is True
    assert time.monotonic() - t < 10


@pytest.mark.parametrize(
    "stderr,want",
    [
        ("failed to connect to local Tailscale service; is Tailscale running?\n", "Stopped"),
        ("failed to connect to local tailscaled (no tailscaled process found): dial unix\n", "Stopped"),
        ("flag provided but not defined: -json\n", None),  # not being able to measure does not mean down
    ],
)
def test_a_dead_tailscale_daemon_is_an_outage_not_a_failed_measurement(monkeypatch, stderr, want):
    """Remote access was cut off completely, but there was no alert: an empty state was taken for "not measured"."""
    monkeypatch.setattr(nc.shutil, "which", lambda *a, **k: "/bin/tailscale")
    dead = lambda *a, **k: subprocess.CompletedProcess(a, 1, "", stderr)
    s = nc.net_snapshot("", ts=lambda: nc.tailscale_status(dead), inet=lambda: {"ok": True, "ms": 1, "tried": []}, dns=lambda n: {"name": n, "ok": True, "ms": 1})
    assert (s["tailscale"] and s["tailscale"]["state"]) == want and len(s["errors"]) == 1
    assert nc.tailscale_status(dead)[0] is None  # the Tailscale card still offers "Start the Tailscale service", not "tailscale up"


def test_internet_ok_when_one_target_answers_and_uses_fastest():
    ms = {"a": None, "b": 12.5, "c": 7.0}
    r = nc.internet(targets=(("a", 1), ("b", 1), ("c", 1)), probe=lambda h, p: ms[h])
    assert r["ok"] is True and r["ms"] == 7.0 and len(r["tried"]) == 3


def test_internet_down_only_when_all_fail():
    r = nc.internet(targets=(("a", 1), ("b", 1)), probe=lambda h, p: None)
    assert r == {"ok": False, "ms": None, "tried": [{"host": "a", "ms": None}, {"host": "b", "ms": None}]}


def test_resolve_ok_fail_and_empty():
    assert nc.resolve("x", getaddr=lambda n, p: [("addr",)], clock=clock_of(0.0, 0.0062)) == {"name": "x", "ok": True, "ms": 6.2}
    assert nc.resolve("x", getaddr=lambda n, p: []) == {"name": "x", "ok": False, "ms": None}

    def boom(n, p):
        raise OSError("nxdomain")

    assert nc.resolve("x", getaddr=boom) == {"name": "x", "ok": False, "ms": None}


def test_snapshot_assembles_and_keeps_errors():
    s = nc.net_snapshot(
        "panel.lab",
        ts=lambda: (None, "tailscale tidak ditemukan"),
        inet=lambda: {"ok": True, "ms": 5.0, "tried": []},
        dns=lambda n: {"name": n, "ok": True, "ms": 1.0},
        now=lambda: 1700000000,
    )
    assert s["at"] == 1700000000 and s["tailscale"] is None
    assert s["errors"] == ["tailscale tidak ditemukan"]
    assert s["dns_local"]["name"] == "panel.lab" and s["dns_public"]["name"] == nc.PUBLIC_NAME


def test_snapshot_without_local_name_skips_local_dns():
    s = nc.net_snapshot("", ts=lambda: (None, None), inet=lambda: {"ok": True, "ms": 1, "tried": []}, dns=lambda n: {"name": n, "ok": True, "ms": 1})
    assert s["dns_local"] is None and s["errors"] == []


def test_subcommand_registered():
    from labcli.cli import build_parser

    a = build_parser().parse_args(["sys", "net", "--dns-name", "panel.lab"])
    assert a.act == "net" and a.dns_name == "panel.lab"
    assert build_parser().parse_args(["sys", "net"]).dns_name == ""
