"""Subscription download tests: public addresses only, https only, redirects checked again, size and time limited, the URL never leaks into an error."""

import gzip
import http.server
import socket
import ssl
import subprocess
import threading
import time

import pytest
from labcli import subfetch as S

PUBLIC = "93.184.216.34"


class Handler(http.server.BaseHTTPRequestHandler):
    routes = {}
    seen = []

    def do_GET(self):  # noqa: N802
        Handler.seen.append((self.headers.get("Host"), self.path, self.headers.get("User-Agent")))
        Handler.routes[self.path.split("?")[0]](self)

    def log_message(self, *a):
        pass


def reply(code=200, body=b"", **headers):
    def f(h):
        h.send_response(code)
        for k, v in headers.items():
            h.send_header(k.replace("_", "-"), v)
        h.send_header("Content-Length", str(len(body)))
        h.end_headers()
        h.wfile.write(body)

    return f


@pytest.fixture()
def web(monkeypatch):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    Handler.routes, Handler.seen = {}, []
    dialed = []

    def connect(ips, port, left):
        dialed.append((ips, port))
        return socket.create_connection(srv.server_address, timeout=3)

    monkeypatch.setattr(S, "_connect", connect)
    srv.dialed = dialed
    yield srv
    srv.shutdown()
    srv.server_close()


def code(url, **k):
    with pytest.raises(S.FetchError) as e:
        S.fetch(url, **{"lookup": lambda h: [PUBLIC], **k})
    for part in ("example", "rahasia", "token"):
        assert part not in e.value.text() and part not in repr(e.value)
    return e.value.args[0]


def test_fetch_returns_body_and_usage(web):
    Handler.routes["/sub"] = reply(body="🇸🇬 isi".encode(), Subscription_Userinfo="upload=10; download=20; total=100; expire=1900000000")
    text, usage = S.fetch("http://a.example/sub?token=rahasia", True, lookup=lambda h: [PUBLIC])
    assert text == "🇸🇬 isi" and usage == {"used": 30, "total": 100, "expire": 1900000000}
    assert Handler.seen == [("a.example", "/sub?token=rahasia", S.USER_AGENT)] and web.dialed == [([PUBLIC], 80)]


@pytest.mark.parametrize("ips", [["127.0.0.1"], ["10.0.0.1"], ["169.254.169.254"], ["100.64.0.9"], ["::1"], ["::ffff:192.168.1.1"], [PUBLIC, "127.0.0.1"]])
def test_local_and_private_addresses_are_never_contacted(web, ips):
    assert code("https://a.example/", lookup=lambda h: ips) == "address" and web.dialed == []


@pytest.mark.parametrize("url", ["https://127.0.0.1/", "https://[::1]/", "https://192.168.1.1/x", "https://10.0.0.1:8443/"])
def test_literal_local_addresses(web, url):
    assert code(url) == "address" and web.dialed == []


@pytest.mark.parametrize(
    "url",
    [
        "https://127.1/",
        "https://2130706433/",
        "https://0x7f000001/",
        "https://user:pw@a.example/",
        "ftp://a.example/",
        "https:///x",
        "https://a.example:99999/",
        "https://a.example:0/",
        "https://[::1/",
        "https://a b/",
    ],
)
def test_odd_urls_are_refused(web, url):
    assert code(url) == "url" and web.dialed == []


def test_http_needs_consent_and_https_never_downgrades(web, monkeypatch):
    assert code("http://a.example/") == "http"
    Handler.routes["/turun"] = reply(302, Location="http://a.example/x")
    ctx = type("C", (), {"wrap_socket": staticmethod(lambda s, **k: type("W", (), {"do_handshake": lambda self: None, "__getattr__": lambda self, n: getattr(s, n)})())})()
    assert code("https://a.example/turun", allow_http=True, context=ctx) == "http"


def test_redirects_are_checked_again_and_limited(web):
    Handler.routes["/a"] = reply(302, Location="http://dalam.example/b")
    Handler.routes["/loop"] = reply(302, Location="/loop")
    Handler.routes["/kosong"] = reply(302)
    ips = {"a.example": [PUBLIC], "dalam.example": ["10.0.0.5"]}
    assert code("http://a.example/a", allow_http=True, lookup=ips.get) == "address" and len(web.dialed) == 1
    web.dialed.clear()
    assert code("http://a.example/loop", allow_http=True) == "redirect" and len(web.dialed) == S.MAX_REDIRECTS + 1
    Handler.routes["/f"] = reply(302, Location="file:///etc/passwd")
    assert code("http://a.example/f", allow_http=True) == "url"


def test_size_is_limited_also_after_gzip(web, monkeypatch):
    monkeypatch.setattr(S, "MAX_BYTES", 1000)
    Handler.routes["/besar"] = reply(body=b"x" * 5000)
    Handler.routes["/bom"] = reply(body=gzip.compress(b"0" * 900_000), Content_Encoding="gzip")
    Handler.routes["/gz"] = reply(body=gzip.compress(b"isi"), Content_Encoding="gzip")
    assert code("http://a.example/besar", allow_http=True) == "size"
    assert code("http://a.example/bom", allow_http=True) == "size"
    assert S.fetch("http://a.example/gz", True, lookup=lambda h: [PUBLIC])[0] == "isi"


def test_truncated_answer_is_not_accepted(web):
    def cut(h):
        h.send_response(200)
        h.send_header("Content-Length", "100")
        h.end_headers()
        h.wfile.write(b"proxies:\n")

    Handler.routes["/potong"] = cut
    assert code("http://a.example/potong", allow_http=True) == "connect"


def test_a_dripping_server_cannot_hold_longer_than_the_total(web, monkeypatch):
    monkeypatch.setattr(S, "TOTAL_S", 1)

    def drip(h):
        try:
            for _ in range(60):
                h.wfile.write(b"HTTP/1.1 200 OK\r\n" if _ == 0 else b"X-A: 1\r\n")
                h.wfile.flush()
                time.sleep(0.1)
        except OSError:
            pass

    Handler.routes["/tetes"] = drip
    t = time.monotonic()
    assert code("http://a.example/tetes", allow_http=True) == "timeout" and time.monotonic() - t < 3


def test_http_status_and_dns_errors(web):
    Handler.routes["/x"] = reply(403)
    with pytest.raises(S.FetchError) as e:
        S.fetch("http://a.example/x", True, lookup=lambda h: [PUBLIC])
    assert e.value.text() == "server langganan menjawab HTTP 403"

    def gone(h):
        raise OSError

    assert code("https://a.example/", lookup=gone) == "dns" and code("https://a.example/", lookup=lambda h: []) == "dns"


def test_untrusted_certificate_is_refused(web, tmp_path, monkeypatch):
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-keyout",
            tmp_path / "k",
            "-out",
            tmp_path / "c",
            "-days",
            "2",
            "-subj",
            "/CN=a.example",
            "-addext",
            "subjectAltName=DNS:a.example",
        ],
        check=True,
        capture_output=True,
    )
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(tmp_path / "c", tmp_path / "k")
    web.socket = ctx.wrap_socket(web.socket, server_side=True)
    Handler.routes["/"] = reply(body=b"ok")
    assert code("https://a.example/") == "tls"
    good = ssl.create_default_context(cafile=str(tmp_path / "c"))
    assert S.fetch("https://a.example/", lookup=lambda h: [PUBLIC], context=good)[0] == "ok"
    assert code("https://lain.example/", context=good) == "tls"  # the name does not match


@pytest.mark.parametrize(
    "v,want",
    [
        (None, {}),
        ("", {}),
        ("upload=1", {"used": 1}),
        ("total=0; expire=0", {}),
        ("upload=-5; download=x; total=9" + "9" * 30, {}),
        ("expire=99999999999999", {}),
        ("upload=1; download=2; total=3; expire=2000000000; x=<script>", {"used": 3, "total": 3, "expire": 2000000000}),
    ],
)
def test_usage_header_keeps_only_sane_numbers(v, want):
    assert S.usage_of(v) == want
