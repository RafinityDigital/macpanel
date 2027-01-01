"""Stand-ins for the sources of known bad addresses: an https server on loopback that `macpanel waf lists` takes for theirs. Nothing here reaches the internet, and the
lists hold addresses for documentation only."""

import http.server
import json
import re
import shutil
import ssl
import subprocess
import threading
import time
from types import SimpleNamespace

import pytest
from guardbox import Server
from labcli import homeip, proxyacct, subfetch, waf, waflists

tls = pytest.mark.skipif(not shutil.which("openssl"), reason="needs openssl")
V4, V6, CINS = "/drop/drop_v4.json", "/drop/drop_v6.json", "/list/ci-badguys.txt"
CREDIT = "(c) 2027 Contoh Sumber"
ISSUED = 1798815404
PUBLIC = "93.184.216.34"  # the addresses for documentation do not count as the internet
LISTED, NEIGHBOUR = "203.0.113.8", "203.0.113.9"  # every even one is in the lists
LISTED6, NEIGHBOUR6 = "2001:db8:7::5", "2001:db8:ff07::5"
EVEN = [f"203.0.113.{n}" for n in range(0, 256, 2)]
NETS6 = [f"2001:db8:{n:x}::/48" for n in range(1, 41, 2)]  # no two that are one range together


def spamhaus(nets, **about):
    """A file as Spamhaus writes it. about: what is different in its last line; records=None leaves that line out."""
    rows = [{"cidr": n, "sblid": f"SBL{i}", "rir": "contoh"} for i, n in enumerate(nets)]
    last = {"type": "metadata", "timestamp": ISSUED, "size": 1, "records": len(nets), "copyright": CREDIT, "terms": "https://contoh.invalid/terms/", **about}
    return "".join(json.dumps(x) + "\n" for x in [*rows, *([last] if last["records"] is not None else [])])


@pytest.fixture(scope="session")
def pair(tmp_path_factory):
    """A certificate for both servers, and its key."""
    d = tmp_path_factory.mktemp("sumber")
    names = ["-subj", "/CN=sumber", "-addext", "subjectAltName=DNS:www.spamhaus.org,DNS:cinsscore.com"]
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-keyout", str(d / "k.pem"), "-out", str(d / "c.pem"), *names], check=True, capture_output=True)
    return d / "c.pem", d / "k.pem"


@pytest.fixture
def source(pair, tmp_path, monkeypatch):
    """x.files: what the servers have; x.status: {path: HTTP code}; x.asked: [(host, path, browser name)]; x.before(path): called while somebody downloads;
    x.home: what Cloudflare says about the home; x.now: the clock; x.run(...): the command."""
    x = SimpleNamespace(
        files={V4: spamhaus(EVEN), V6: spamhaus(NETS6), CINS: "".join(f"198.51.100.{n}\n" for n in range(0, 256, 2))}, status={}, moved={}, cut=set(), asked=[], before=lambda path: None
    )
    x.home, x.looked, x.now, x.dns = ("", "offline"), 0, 1798800000, lambda host: [PUBLIC]

    class Web(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            x.asked.append((self.headers["Host"], self.path, self.headers["User-Agent"]))
            x.before(self.path)
            body = x.files.get(self.path, "").encode()
            self.send_response(302 if self.path in x.moved else x.status.get(self.path, 200))
            if self.path in x.moved:
                self.send_header("Location", x.moved[self.path])
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body[: len(body) // 2] if self.path in x.cut else body)

        def log_message(self, *a):
            pass

    class Quiet(Server):
        def handle_error(self, request, client_address):
            pass

    s = Quiet(("127.0.0.1", 0), Web)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(*pair)
    s.socket = context.wrap_socket(s.socket, server_side=True)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    connect = subfetch._connect
    monkeypatch.setenv("SSL_CERT_FILE", str(pair[0]))
    monkeypatch.setattr(subfetch, "_connect", lambda ips, port, left: connect(["127.0.0.1"], s.server_address[1], left))
    monkeypatch.setattr(proxyacct, "lookup", lambda host: x.dns(host))

    def look():
        x.looked += 1
        return x.home

    monkeypatch.setattr(homeip, "look", look)
    monkeypatch.setattr(waf, "here", lambda: [])
    monkeypatch.setattr(waf, "LOG", str(tmp_path / "sites.log"))  # as in guardbox.py; never the log of this Mac
    monkeypatch.setattr(time, "time", lambda: float(x.now))
    x.run = lambda do, **a: waflists.lists_cmd(SimpleNamespace(**{"act": "lists", "do": do, "on": None, "sources": None, "due": False, "json": True, **a}))
    yield x
    s.shutdown()
    s.server_close()


def blocked(folder):
    """The networks in the file for nginx."""
    f = folder / "lists/all.conf"
    return re.findall(r"^(\S+) 1;$", f.read_text(), re.M) if f.exists() else []
