"""End-to-end test of mihomo connections with the real mihomo binary on loopback: one mihomo as the server (peer), another managed by labcli.mihomo.

No internet: the final target is a small HTTP server on this Mac. launchd is replaced by a normal process that is always killed. Skipped when mihomo is not
installed. Ports 45300-45399 are reserved for this test.
"""

import hashlib
import http.server
import json
import os
import shutil
import socket
import ssl
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import pytest
from labcli import mihomo as M
from labcli import proxyacct, proxystat
from labcli import proxysrc as P

pytestmark = pytest.mark.skipif(not os.access(M.BIN, os.X_OK) or not shutil.which("openssl"), reason="needs mihomo and openssl")

UUID = "11111111-2222-4333-8444-555555555555"
PW = "Sandi-Rahasia-123"
TJ, SS, VM, VL, HY, HTTP = 45310, 45311, 45312, 45313, 45314, 45315


class Origin(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        if self.path == "/slow":
            self.send_response(200)
            self.end_headers()
            try:
                for _ in range(40):
                    self.wfile.write(b"x" * 100)
                    time.sleep(0.1)
            except OSError:
                pass
            return
        self.send_response(204)
        self.end_headers()

    def log_message(self, *a):
        pass


def wait_port(port):
    for _ in range(100):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.05)
    raise AssertionError(f"port {port} tidak terbuka")


@pytest.fixture(scope="module")
def peer():
    d = Path(tempfile.mkdtemp(prefix="mhp"))
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-keyout",
            d / "k.pem",
            "-out",
            d / "c.pem",
            "-days",
            "2",
            "-subj",
            "/CN=peer.example",
            "-addext",
            "subjectAltName=DNS:peer.example",
        ],
        check=True,
        capture_output=True,
    )
    pin = hashlib.sha256(ssl.PEM_cert_to_DER_cert((d / "c.pem").read_text())).hexdigest()
    tls = {"certificate": "./c.pem", "private-key": "./k.pem"}
    on = lambda n, t, p, **k: {"name": n, "type": t, "port": p, "listen": "127.0.0.1", **k}  # noqa: E731
    conf = {
        "log-level": "silent",
        "allow-lan": False,
        "rules": ["MATCH,DIRECT"],
        "listeners": [
            on("tj", "trojan", TJ, users=[{"username": "a", "password": PW}], **tls),
            on("ss", "shadowsocks", SS, cipher="aes-128-gcm", password=PW),
            on("vm", "vmess", VM, users=[{"username": "a", "uuid": UUID, "alterId": 0}]),
            on("vl", "vless", VL, users=[{"username": "a", "uuid": UUID}], **tls),
            on("hy", "hysteria2", HY, users={"a": PW}, **tls),
        ],
    }
    (d / "config.json").write_text(json.dumps(conf))
    web = http.server.ThreadingHTTPServer(("127.0.0.1", HTTP), Origin)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    proc = subprocess.Popen([M.BIN, "-d", str(d), "-f", str(d / "config.json")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        wait_port(TJ)
        yield pin
    finally:
        proc.terminate()
        proc.wait(5)
        web.shutdown()
        web.server_close()
        shutil.rmtree(d, ignore_errors=True)


@pytest.fixture()
def lab(monkeypatch):
    """labcli.mihomo in a short folder (length limit of Unix socket paths), with a normal process instead of launchd."""
    d = Path(tempfile.mkdtemp(prefix="mhc"))
    monkeypatch.setattr(P, "DIR", d / "px")
    monkeypatch.setattr(P, "REG", d / "px" / "sources.json")
    monkeypatch.setattr(P, "SECRETS", d / "px" / "secrets")
    monkeypatch.setitem(P.BASE_PORT, "proxy", 45320)
    monkeypatch.setattr(M, "TEST_URLS", (f"http://127.0.0.1:{HTTP}/generate_204",))
    monkeypatch.setattr(M, "DELAY_MS", 3000)
    monkeypatch.setattr(proxyacct, "classify_ip", lambda ip: "public")  # here the server really is on loopback
    monkeypatch.setattr(P, "warp_info", lambda *a, **k: {"proxy_port": 40000, "installed": False})
    monkeypatch.setattr(P, "sysproxy_rows", lambda: [])
    monkeypatch.setattr(P, "test_source", lambda sid, run=None: {"via": "203.0.*.*"})
    box = {"p": None, "starts": 0, "argv": []}

    def stop():
        if box["p"]:
            box["p"].terminate()
            box["p"].wait(5)
            box["p"] = None

    def start():
        stop()
        box["starts"] += 1
        box["argv"] = M.agent_plist()["ProgramArguments"]
        box["p"] = subprocess.Popen(box["argv"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

    monkeypatch.setattr(M, "agent_start", start)
    monkeypatch.setattr(M, "agent_stop", stop)
    monkeypatch.setattr(M, "agent_pid", lambda: box["p"].pid if box["p"] and box["p"].poll() is None else None)
    try:
        yield box
    finally:
        stop()
        shutil.rmtree(d, ignore_errors=True)


def trojan(pin, pw=PW, port=TJ, name="tj"):
    return f"trojan://{pw}@127.0.0.1:{port}?sni=peer.example&pcs={pin}#{name}"


def through(port, path="/generate_204", timeout=8):
    return subprocess.run(
        ["curl", "-s", "-m", str(timeout), "-o", "/dev/null", "-w", "%{http_code}", "--socks5-hostname", f"127.0.0.1:{port}", f"http://127.0.0.1:{HTTP}{path}"], capture_output=True, text=True
    ).stdout


def test_every_protocol_carries_traffic(peer, lab):
    import base64

    vm = base64.b64encode(json.dumps({"v": "2", "ps": "vm", "add": "127.0.0.1", "port": str(VM), "id": UUID, "aid": "0", "net": "tcp", "type": "none"}).encode()).decode()
    ss = base64.urlsafe_b64encode(f"aes-128-gcm:{PW}".encode()).decode().rstrip("=")
    links = {
        "tj": trojan(peer),
        "vl": f"vless://{UUID}@127.0.0.1:{VL}?security=tls&sni=peer.example&pcs={peer}&encryption=none#vl",
        "vm": f"vmess://{vm}",
        "ss": f"ss://{ss}@127.0.0.1:{SS}#ss",
        "hy": f"hysteria2://{PW}@127.0.0.1:{HY}/?sni=peer.example&pinSHA256={peer}#hy",
    }
    M.add("semua", "\n".join(links.values()))
    M.start("semua")
    rows = {r["name"]: r for r in M.delay("semua")["servers"]}
    assert set(rows) == set(links) and all(r["ok"] and r["ms"] for r in rows.values()), rows
    port = P.load()["sources"]["semua"]["port"]
    for name in links:
        assert M.pick("semua", rows[name]["key"]) == name
        assert M.servers("semua")["now"] == rows[name]["key"]
        assert through(port) == "204", name
    M.pick("semua", "auto")
    assert M.servers("semua")["now"] in {r["key"] for r in rows.values()}


@pytest.mark.parametrize(
    "link,why",
    [
        (lambda pin: trojan("00" * 32), "tls_pin"),
        (lambda pin: f"trojan://{PW}@127.0.0.1:{TJ}?sni=peer.example#x", "tls"),
        (lambda pin: trojan(pin, pw="salah"), "closed"),
        (lambda pin: trojan(pin, port=45398), "refused"),
        (lambda pin: f"hysteria2://salah@127.0.0.1:{HY}/?sni=peer.example&pinSHA256={pin}", "auth"),
        (lambda pin: f"trojan://{PW}@tidak-ada.invalid:443#x", "dns"),
    ],
    ids=["pin", "tanpa-pin", "password", "port", "hy2-password", "dns"],
)
def test_failure_reasons_come_from_mihomo(peer, lab, link, why):
    M.add("satu", link(peer))
    M.start("satu")
    with pytest.raises(P.SourceError) as e:
        M.bring_up("satu")
    assert str(e.value) == f"koneksi belum tersambung: {M.WHY_TEXT[why]}"
    st = M.state("satu", P.load()["sources"]["satu"])
    assert (st["running"], st["up"], st["why"]) == (True, False, why)
    assert M.serving("satu", P.load()["sources"]["satu"]) is False
    with pytest.raises(P.SourceError, match="belum tersambung"):
        P.use_source("satu")


def test_auto_moves_away_from_dead_servers_and_reports_all_down(peer, lab):
    M.add("grup", "\n".join([trojan(peer, port=45398, name="mati"), trojan(peer, name="hidup")]))
    M.start("grup")
    assert M.bring_up("grup")[0] == "OK: 1 dari 2 server menjawab"
    d = M.servers("grup")
    assert {r["name"]: r["ok"] for r in d["servers"]} == {"mati": False, "hidup": True}
    assert next(r["name"] for r in d["servers"] if r["key"] == d["now"]) == "hidup"
    P.remove_source("grup")
    M.add("grup", "\n".join([trojan(peer, port=45398, name="a"), trojan(peer, port=45397, name="b")]))
    M.start("grup")
    with pytest.raises(P.SourceError, match="tidak ada satu pun"):
        M.bring_up("grup")
    st = M.state("grup", P.load()["sources"]["grup"])
    assert (st["why"], st["why_first"]) == ("all_down", "refused")


def test_changing_one_connection_keeps_the_others_open(peer, lab):
    M.add("satu", trojan(peer))
    M.start("satu")
    port = P.load()["sources"]["satu"]["port"]
    slow = subprocess.Popen(
        ["curl", "-s", "-m", "15", "-o", "/dev/null", "-w", "%{http_code} %{size_download} %{exitcode}", "--socks5-hostname", f"127.0.0.1:{port}", f"http://127.0.0.1:{HTTP}/slow"],
        stdout=subprocess.PIPE,
        text=True,
    )
    time.sleep(1)
    M.add("dua", trojan(peer))
    M.start("dua")
    assert through(P.load()["sources"]["dua"]["port"]) == "204"
    M.stop("dua")
    P.remove_source("dua")
    assert slow.communicate(timeout=20)[0] == "200 4000 0" and lab["starts"] == 1


def test_picking_another_server_reopens_only_this_connection(peer, lab):
    M.add("satu", "\n".join([trojan(peer, name="a"), trojan(peer, name="b")]))
    M.start("satu")
    port = P.load()["sources"]["satu"]["port"]
    slow = subprocess.Popen(
        ["curl", "-s", "-m", "15", "-o", "/dev/null", "-w", "%{exitcode}", "--socks5-hostname", f"127.0.0.1:{port}", f"http://127.0.0.1:{HTTP}/slow"], stdout=subprocess.PIPE, text=True
    )
    time.sleep(1)
    M.pick("satu", "b")
    slow.communicate(timeout=3)  # closed long before the full 4 seconds
    assert through(port) == "204"


def test_busy_port_rolls_back(peer, lab):
    M.add("satu", trojan(peer))
    M.start("satu")
    before = M.cfg_path().read_text()
    M.add("dua", trojan(peer))
    two = P.load()["sources"]["dua"]["port"]
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("127.0.0.1", two))
        s.listen()
        with pytest.raises(P.SourceError, match=f"port lokal {two} sudah dipakai"):
            M.start("dua")
    assert M.cfg_path().read_text() == before and not P.load()["sources"]["dua"]["enabled"]
    assert through(P.load()["sources"]["satu"]["port"]) == "204"


def test_only_loopback_ports_no_control_port_and_nothing_leaks(peer, lab):
    M.add("satu", trojan(peer) + "\n" + trojan(peer, pw="salah", name="x"))
    M.start("satu")
    M.delay("satu")
    pid = M.agent_pid()
    out = subprocess.run(["/usr/sbin/lsof", "-nP", "-a", "-p", str(pid), "-iTCP", "-iUDP"], capture_output=True, text=True).stdout
    assert [x for x in out.splitlines() if "LISTEN" in x and "127.0.0.1:" not in x] == []
    assert M.listening(pid) == {P.load()["sources"]["satu"]["port"]}
    assert M.sock_path().stat().st_mode & 0o777 == 0o600 and M.base().stat().st_mode & 0o777 == 0o700
    args = subprocess.run(["/bin/ps", "-ww", "-o", "args=", "-p", str(pid)], capture_output=True, text=True).stdout
    shown = json.dumps([M.servers("satu"), P.status()], ensure_ascii=False) + P.REG.read_text() + args
    P.remove_source("satu")
    assert not M.secret_path("satu").exists() and not M.cfg_path().exists() and M.agent_pid() is None
    proc_out = "" if lab["p"] is None else lab["p"].stdout.read().decode()
    for secret in (PW, "salah", peer, "127.0.0.1:" + str(TJ)):
        assert secret not in shown + proc_out


class Forward:
    """A small TCP forwarder that can be switched off: a server that suddenly disappears."""

    def __init__(self, port, to):
        self.s = socket.create_server(("127.0.0.1", port))
        self.open = []
        threading.Thread(target=self.run, args=(to,), daemon=True).start()

    def run(self, to):
        while True:
            try:
                a, _ = self.s.accept()
            except OSError:
                return
            b = socket.create_connection(("127.0.0.1", to))
            self.open += [a, b]
            for x, y in ((a, b), (b, a)):
                threading.Thread(target=self.pump, args=(x, y), daemon=True).start()

    @staticmethod
    def pump(x, y):
        try:
            while d := x.recv(65536):
                y.sendall(d)
        except OSError:
            pass

    def stop(self):
        for x in (self.s, *self.open):
            try:
                x.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            x.close()


def test_guard_probe_finds_a_dead_server(peer, lab, monkeypatch):
    gate = Forward(45396, TJ)
    M.add("satu", trojan(peer, port=45396))
    M.start("satu")
    s = P.load()["sources"]["satu"]
    assert M.serving("satu", s, probe=True) is True
    gate.stop()
    assert M.serving("satu", s, probe=True) is True  # the test result is less than a minute old: not tested again yet
    monkeypatch.setattr(M, "FRESH_S", 0)
    assert M.serving("satu", s, probe=True) is False
    assert M.serving("satu", s) is False  # the last test result is used without contacting the server again
    assert proxystat.read("sweep", "satu")["at"] > 0


def test_process_that_died_is_started_again_with_the_same_config(peer, lab):
    M.add("satu", trojan(peer))
    M.start("satu")
    lab["p"].kill()
    lab["p"].wait()
    assert M.state("satu", P.load()["sources"]["satu"])["up"] is False
    M.start("satu")
    assert lab["starts"] == 2 and through(P.load()["sources"]["satu"]["port"]) == "204"
