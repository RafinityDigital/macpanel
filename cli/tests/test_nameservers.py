"""What the public DNS says about a domain. The resolvers are a server on loopback here; the shape of the answers is that of 1.1.1.1 and 8.8.8.8."""

import http.server
import json
import socketserver
import threading
import urllib.parse

import pytest
from labcli import nameservers as N

CF = ["ada.ns.cloudflare.com.", "BOB.ns.cloudflare.com."]


def ns(*names, status=0, owner="contoh.com."):
    return {"Status": status, "Answer": [{"name": owner, "type": 2, "TTL": 60, "data": n} for n in names]}


@pytest.fixture
def dns(monkeypatch):
    """dns(answer, answer, ...): one resolver per answer; None = it does not answer properly."""
    seen, servers = [], []

    def start(*answers):
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                u = urllib.parse.urlsplit(self.path)
                seen.append((int(u.path.strip("/")), dict(urllib.parse.parse_qsl(u.query)), self.headers["Accept"]))
                a = answers[int(u.path.strip("/"))]
                self.send_response(200 if a is not None else 500)
                self.end_headers()
                self.wfile.write(a.encode() if isinstance(a, str) else json.dumps(a).encode())

            def log_message(self, *a):
                pass

        s = socketserver.TCPServer(("127.0.0.1", 0), H)
        servers.append(s)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        monkeypatch.setattr(N, "RESOLVERS", tuple(f"http://127.0.0.1:{s.server_address[1]}/{i}" for i in range(len(answers))))
        return seen

    yield start
    for s in servers:
        s.shutdown()
        s.server_close()


def test_cloudflare_is_recognized_at_the_first_answer(dns):
    seen = dns(ns(*CF), ns("x.lain.example."))
    assert N.look_up("contoh.com") == ("cloudflare", ["ada.ns.cloudflare.com", "bob.ns.cloudflare.com"])
    assert seen == [(0, {"name": "contoh.com", "type": "NS"}, "application/dns-json")]


@pytest.mark.parametrize(
    "answer, want",
    [
        (ns("ns1.lain.example."), ("other", ["ns1.lain.example"])),
        (ns(CF[0], "ns1.lain.example."), ("other", ["ada.ns.cloudflare.com", "ns1.lain.example"])),
        (ns("ada.ns.cloudflare.com.lain.example."), ("other", ["ada.ns.cloudflare.com.lain.example"])),
        ({"Status": 3}, ("unregistered", [])),
        ({"Status": 0}, ("inside", [])),
        ({"Status": 0, "Answer": [{"name": "www.contoh.com.", "type": 5, "data": "contoh.com."}, {"name": "contoh.com.", "type": 2, "data": CF[0]}]}, ("cloudflare", ["ada.ns.cloudflare.com"])),
        ({"Status": 2}, ("silent", [])),
        ({"Status": 0, "Answer": [{"name": "contoh.com.", "type": 2, "data": "x y\n<b>"}, "x", {}]}, ("inside", [])),
        (None, ("offline", [])),
        ("<html>", ("offline", [])),
        ([], ("offline", [])),
        ({"Status": "0"}, ("offline", [])),
    ],
)
def test_every_other_answer(dns, answer, want):
    dns(answer)
    assert N.look_up("contoh.com") == want


def test_an_answer_for_a_name_inside_the_domain_is_not_about_that_name(dns):
    dns({"Status": 0, "Answer": [{"name": "www.contoh.com.", "type": 5, "data": "contoh.com."}, {"name": "contoh.com.", "type": 2, "data": CF[0]}]})
    assert N.look_up("www.contoh.com") == ("inside", [])


def test_a_resolver_that_still_remembers_the_old_nameservers_does_not_decide(dns):
    dns(ns("ns1.lain.example."), ns(*CF))
    assert N.look_up("contoh.com")[0] == "cloudflare"


@pytest.mark.parametrize("first", [None, {"Status": 2}])
def test_a_resolver_that_does_not_answer_is_skipped(dns, first):
    dns(first, {"Status": 3})
    assert N.look_up("contoh.com") == ("unregistered", [])


def test_the_dns_of_this_mac_is_never_asked(monkeypatch):
    """Local DNS and All apps mode answer with addresses of their own. Resolvers by address need no lookup at all."""
    import socket

    monkeypatch.setattr(N, "SECS", 0.01)
    asked = []
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, *a, **k: asked.append(host) or (_ for _ in ()).throw(OSError("blocked")))
    assert N.look_up("contoh.com") == ("offline", [])
    assert asked == ["1.1.1.1", "8.8.8.8", "1.0.0.1"] and all(u.startswith("https://") for u in N.RESOLVERS)
