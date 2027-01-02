"""Public addresses behind a real nginx in the three modes for the contents of forms, for a PHP site, a static one and an app, and a stand-in for `panel inspect`.

Every address is written by public.build_conf() itself. The nginx, the PHP-FPM and the sockets have their own configuration, ports, pid files and logs in the folder of
the test, and are stopped by their own process. The stand-in refuses a word of its own, so nothing here looks like an attack."""

import base64
import contextlib
import hashlib
import hmac
import http.client
import http.server
import json
import os
import random
import re
import shutil
import signal
import socket
import socketserver
import subprocess
import tempfile
import threading
import time
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pytest
from labcli import core, formbox, formset, nginx, public, publicdomain, siteroots, waf

NGINX = shutil.which("nginx") or shutil.which("/opt/homebrew/bin/nginx")
FPM = next((str(p) for p in sorted(Path("/opt/homebrew/opt").glob("php*/sbin/php-fpm"))), None)
PARAMS = Path("/opt/homebrew/etc/nginx/fastcgi_params")
real = pytest.mark.skipif(not NGINX, reason="needs nginx")
MODES = ("off", "log", "block")
WORD = b"tolak-ini"  # what the stand-in takes for an attack
IP = "203.0.113.7"
SNIPPET = Path(__file__).parents[2] / "nginx/snippets/proxy.conf"
LSOF = Path("/usr/sbin/lsof")

HEAD = """server {
    listen 443 ssl;
    server_name %(name)s.lab;
    include %(d)s/snippets/tailnet_only.conf;
    ssl_certificate %(d)s/x.pem;
    ssl_certificate_key %(d)s/x-key.pem;
    %(own)s
"""
KINDS = {
    # as addsite.sh writes them
    "app": "    location / {\n        include %(d)s/snippets/proxy.conf;\n        proxy_pass http://127.0.0.1:%(app)d;\n    }\n}\n",
    "statis": "    root %(www)s;\n    index index.html;\n    location ~ /\\.(?!well-known) { return 404; }\n    location / { try_files $uri $uri/ =404; }\n}\n",
    "php": """    root %(www)s;
    index index.php index.html;
    location / { try_files $uri $uri/ /index.php?$query_string; }
    location ~ /\\.(?!well-known) { return 404; }
    location ~ ^/index\\.php(/|$) {
        fastcgi_split_path_info ^(.+\\.php)(/.+)$;
        fastcgi_pass unix:%(fpm)s;
        include %(params)s;
        fastcgi_param SCRIPT_FILENAME $realpath_root$fastcgi_script_name;
        fastcgi_param PATH_INFO $fastcgi_path_info;
        fastcgi_param HTTPS on;
        fastcgi_read_timeout 120s;
    }
    location ~ \\.php$ { return 404; }
}
""",
}
PHP = """<?php
if (isset($_GET['kode'])) { http_response_code((int) $_GET['kode']); }
if (isset($_GET['alih'])) { header('Location: /tujuan', true, 302); exit; }
$b = file_get_contents('php://input');
header('Content-Type: application/json');
header('X-Aplikasi: ya');
echo json_encode(['m' => $_SERVER['REQUEST_METHOD'], 'u' => $_SERVER['REQUEST_URI'], 'n' => strlen($b), 'h' => hash('sha256', $b), 'post' => $_POST, 'server' => $_SERVER]);
"""


def without_lsof(monkeypatch):
    """Every Mac has lsof, the Linux of the CI does not. There the port itself says whether somebody has it."""
    if LSOF.exists():
        return
    run = public.sh

    def sh(cmd, *a, **k):
        if cmd[0] != "/usr/sbin/lsof":
            return run(cmd, *a, **k)
        port = int(re.search(r"-iTCP:(\d+)", " ".join(cmd))[1])
        with socket.socket() as c:
            return SimpleNamespace(returncode=0, stdout="taken" if c.connect_ex(("127.0.0.1", port)) == 0 else "", stderr="")

    monkeypatch.setattr(public, "sh", sh)


def door(held):
    """A port for a site, with room for its second block. Below the ports that macOS gives out by itself. Two tests at the same time must not get the same one, or the nginx
    of one answers the other. So each holds the UDP port of that number while it runs: nothing else here uses UDP, and it is free again when the process dies."""
    for _ in range(200):
        port, mine = random.randrange(42000, 48900), []
        with contextlib.suppress(OSError):
            for p in (port, *(port + x for x in public.INSIDE)):
                mine.append(socket.socket(type=socket.SOCK_DGRAM))
                mine[-1].bind(("127.0.0.1", p))
                with socket.socket() as c:
                    c.bind(("127.0.0.1", p))
            held += mine
            return port
        for x in mine:
            x.close()
    raise AssertionError("no free port")


class Threads(socketserver.ThreadingTCPServer):
    daemon_threads = allow_reuse_address = True
    request_queue_size = 128


class Unix(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True
    request_queue_size = 128


class Talk(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def contents(self):
        if self.headers.get("Transfer-Encoding", "").lower() == "chunked":
            out = b""
            while n := int(self.rfile.readline().split(b";")[0], 16):
                out += self.rfile.read(n)
                self.rfile.readline()
            self.rfile.readline()
            return out
        return self.rfile.read(int(self.headers.get("Content-Length") or 0))

    def answer(self, data=b"", code=200, **h):
        self.send_response(code)
        if code != 204:
            self.send_header("Content-Length", str(len(data)))
        for k, v in h.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def log_message(self, *a):
        pass


class App(Talk):
    """What stands behind the site `app`. It tells what it got."""

    def any(self):
        path = self.path.split("?")[0]
        if path == "/sse":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Connection", "close")
            self.end_headers()
            for i in range(4):
                self.wfile.write(f"data: {i}\n\n".encode())
                self.wfile.flush()
                time.sleep(0.2)
            self.close_connection = True
        elif path == "/ws":
            acc = base64.b64encode(hashlib.sha1((self.headers["Sec-WebSocket-Key"] + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
            self.send_response(101)
            for k, v in (("Upgrade", "websocket"), ("Connection", "Upgrade"), ("Sec-WebSocket-Accept", acc)):
                self.send_header(k, v)
            self.end_headers()
            self.connection.sendall(b"gema:" + self.connection.recv(100))
            self.close_connection = True
        elif path == "/lambat":
            time.sleep(3)
            self.answer(b"akhirnya")
        elif path == "/alih":
            self.answer(b"", 302, Location="/tujuan")
        elif path == "/galat":
            self.answer(b"galat dari aplikasi", 500, Content_Type="text/plain")
        elif path == "/kue":
            self.answer(b"ya", 200, Set_Cookie="a=" + "k" * 3500, X_Panjang="p" * 20000)
        elif path == "/unduh":
            self.answer(b"", 200, X_Accel_Redirect="/simpanan/rahasia.txt")
        elif path == "/nakal":
            self.answer(b"dari aplikasi", 200, X_Accel_Redirect="@mp_site", X_Mp_Key="x")
        else:
            b = self.contents()
            got = {"m": self.command, "u": self.path, "n": len(b), "h": hashlib.sha256(b).hexdigest(), "head": sorted((k.lower(), v) for k, v in self.headers.items())}
            self.answer(json.dumps(got).encode(), Content_Type="application/json", X_Aplikasi="ya")

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = any


def until(done, seconds=10):
    end = time.monotonic() + seconds
    while not done() and time.monotonic() < end:
        time.sleep(0.02)


def sign(key, site, ip, until):
    """A pass as nginx works it out: secure_link_md5 "$secure_link_expires|$mp_client|<site>|<key>"."""
    return base64.urlsafe_b64encode(hashlib.md5(f"{until}|{ip}|{site}|{key}".encode()).digest()).decode().rstrip("=") + f",{until}"


class Inspector:
    """`panel inspect` as KONTRAK-1160.md describes it: log.sock, ask.sock and status.sock, and what it saw. And pass.sock for the sites under attack in gates."""

    def __init__(self, run):
        self.run, self.saw, self.hangs, self.up = run, [], False, []
        self.config = ""
        self.gates, self.counts, self.heads, self.bits = {}, Counter(), [], 8

    def start(self):
        me = self

        class Judge(Talk):
            def leftover(self):
                """Of what is too large only the size may come. This tells when contents came along."""
                b = b""
                self.connection.settimeout(0.1)
                with contextlib.suppress(OSError):
                    b = self.rfile.read1(1000)
                self.connection.settimeout(None)
                return b

            def any(self):
                if me.hangs:
                    time.sleep(6)
                    self.close_connection = True
                    return
                kind = self.server.kind
                big = int(self.headers.get("Content-Length") or 0) > formset.LIMIT
                b = self.leftover() if big else self.contents()
                me.saw.append(SimpleNamespace(kind=kind, m=self.command, u=self.path, n=len(b), h=hashlib.sha256(b).hexdigest(), big=big, head={k.lower(): v for k, v in self.headers.items()}))
                self.close_connection = self.close_connection or big
                if kind == "log":
                    self.answer(code=204)
                elif not big and WORD in b + self.path.encode():
                    self.answer(code=403)
                else:
                    self.answer(X_Accel_Redirect="@mp_site")

            do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = any

        class Signer(Talk):
            """pass.sock as KONTRAK-1170.md describes it: a question for a browser that has no pass, and a pass for the right answer."""

            def gate(self):
                g = me.gates.get(self.headers["X-Mp-Site"])
                if not g:
                    self.answer(b"{}", 404)
                return g

            def mac(self, g, at):
                return hmac.new(g["key"].encode(), f"ask|{at}|{self.headers['X-Mp-Ip']}|{self.headers['X-Mp-Site']}".encode(), hashlib.sha256).hexdigest()[:32]

            def do_GET(self):
                if g := self.gate():
                    me.heads.append({k.lower(): v for k, v in self.headers.items()})
                    me.counts[self.headers["X-Mp-Site"], "asked"] += 1
                    at = int(time.time())
                    self.answer(json.dumps({"c": f"{at}.{self.mac(g, at)}", "b": me.bits}).encode(), Content_Type="application/json")

            def do_POST(self):
                b, g = self.contents(), self.gate()
                if not g:
                    return
                try:
                    d = json.loads(b)
                    at, mac = d["c"].split(".")
                    work = hashlib.sha256(f"{d['c']}:{int(d['n'])}".encode()).digest()
                    ok = len(b) <= 512 and mac == self.mac(g, int(at)) and 0 <= time.time() - int(at) <= 120 and int.from_bytes(work[:4], "big") >> (32 - me.bits) == 0
                except (ValueError, KeyError, TypeError):
                    ok = False
                if not ok:
                    self.answer(b"{}", 403)
                    return
                me.counts[self.headers["X-Mp-Site"], "passed"] += 1
                value = sign(g["key"], self.headers["X-Mp-Site"], self.headers["X-Mp-Ip"], int(time.time()) + 21600)
                tail = "; Path=/; SameSite=Lax; Max-Age=21600" + ("; Secure" if self.headers.get("X-Mp-Https") == "1" else "")
                self.send_response(200)
                for k, v in (("Content-Length", "2"), ("Set-Cookie", f"mp_pass={value}{tail}; HttpOnly"), ("Set-Cookie", f"mp_seen=1{tail}")):
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(b"{}")

        class State(Talk):
            def do_GET(self):
                if me.hangs:
                    time.sleep(6)
                d = {"v": 1, "started": int(time.time()), "config": me.config, "error": "", "crs": "4.25.0", "checked": len(me.saw)}
                self.answer(json.dumps({**d, "pass": {n: {k: me.counts[n, k] for k in ("asked", "passed")} for n in me.gates}}).encode())

        for kind, handler in (("log", Judge), ("ask", Judge), ("status", State), ("pass", Signer)):
            p = self.run / f"{kind}.sock"
            p.unlink(missing_ok=True)
            s = Unix(str(p), handler)
            s.kind = kind
            threading.Thread(target=s.serve_forever, daemon=True).start()
            self.up.append(s)

    def stop(self, keep=False):
        """keep: the socket files stay, as after a Mac that lost its power."""
        for s in self.up:
            s.shutdown()
            s.server_close()
            if not keep:
                Path(s.server_address).unlink(missing_ok=True)
        self.up = []

    def of(self, name=None, kind=None, n=0):
        """What it saw, as soon as that are n: a copy comes after the answer, on a busy machine well after."""
        rows = lambda: [x for x in self.saw if name in (None, x.head.get("x-mp-site")) and kind in (None, x.kind)]
        until(lambda: len(rows()) >= n)
        return rows()


class Answer(SimpleNamespace):
    @property
    def json(self):
        return json.loads(self.body)


@pytest.fixture
def forms(tmp_path, monkeypatch):
    d = tmp_path / "nginx"
    for x in ("sites", "snippets", "public", "www"):
        (d / x).mkdir(parents=True)
    short = Path(os.path.realpath(tempfile.mkdtemp(prefix="mpf")))  # a socket path has room for 104 bytes
    held = []
    # The app has a port of its own as well. Linux gives out ports of this range by itself: with that of a site, nginx would pass a request on to itself until it has no connection left.
    b = SimpleNamespace(
        dir=d, tmp=tmp_path, www=d / "www", app=door(held), fpm=short / "fpm.sock", ports={}, held=held, procs=[], log=tmp_path / "sites.log", err=tmp_path / "err.log", proc=None, state={}
    )
    for k, v in {"index.html": "<h1>depan</h1>", "a.css": "a{}" * 5000, "sub/index.html": "sub", "index.php": PHP}.items():
        (b.www / k).parent.mkdir(exist_ok=True)
        (b.www / k).write_text(v)
    (b.www / "biner.dat").write_bytes(bytes(range(256)) * 400)
    (b.www / ".env").write_text("A=1")
    shutil.copy2(SNIPPET, d / "snippets/proxy.conf")
    (d / "snippets/tailnet_only.conf").write_text("allow 127.0.0.1;\ndeny all;\n")
    (d / "nginx.conf").write_text(
        f"worker_processes 2; daemon off; pid {tmp_path}/n.pid; error_log {b.err} info; events {{ worker_connections 512; }}\n"
        # As on every Mac with Apple Silicon. Elsewhere nginx takes 64 and warns that the variables of MacPanel do not fit well.
        "http {\n  variables_hash_bucket_size 128;\n"
        f"  access_log off; default_type application/octet-stream; types {{ text/html html; text/css css; }}\n  client_max_body_size 100m;\n"
        + "".join(f"  {x}_temp_path {short}/{x[:2]};\n" for x in ("client_body", "proxy", "fastcgi", "uwsgi", "scgi"))
        + f"  map $http_upgrade $connection_upgrade {{ default upgrade; '' close; }}\n    include {d}/sites/*.conf;\n    include {d}/public/*.conf;\n}}\n"
    )
    b.sites = tmp_path / "sites"  # apart from nginx.conf: the .lab side needs a certificate and port 443
    b.sites.mkdir()
    (tmp_path / "snippets").symlink_to(d / "snippets")
    guard = f"include {d}/guard/server[.]conf;"
    run = short / "run"
    run.mkdir(mode=0o700)
    b.inspector = Inspector(run)

    def follow(sites, again=False, passes=None):
        b.followed.append(sites)
        b.inspector.gates = passes or {}
        return b.why

    b.why = ""
    for m, values in {
        waf: {"NG": tmp_path, "DIR": d / "guard", "STATE": d / "guard/guard.json", "LOG": str(b.log), "INCLUDE_HTTP": f"include {d}/guard/http[.]conf;", "INCLUDE_SERVER": guard, "here": lambda: []},
        public: {"SITES": b.sites, "SETTINGS": d / "guard/guard.json", "CONF_DIR": d / "public", "PUBLIC_DIR": tmp_path / "state", "GUARD_SERVER": guard, "NGINX_CONF": d / "nginx.conf"},
        publicdomain: {"SETTINGS": d / "guard/guard.json"},
        core: {"SITES": b.sites},
        siteroots.core: {"SITES": b.sites},
        formset: {"RUN": run},
        formbox: {"supported": lambda: True, "follow": follow},
        nginx: {"NGINX_CONF": d / "nginx.conf"},
    }.items():
        for k, v in values.items():
            monkeypatch.setattr(m, k, v)
    b.followed, b.asked = [], Counter()
    without_lsof(monkeypatch)

    def test():
        return subprocess.run([NGINX, "-e", str(b.err), "-t", "-c", str(d / "nginx.conf")], capture_output=True, text=True)

    def reload():
        r = test()
        if r.returncode:
            return r.stderr
        if b.proc:
            old = workers()
            b.proc.send_signal(signal.SIGHUP)
            for _ in range(100):
                if not old & workers():
                    break
                time.sleep(0.05)
        return ""

    def workers():
        r = subprocess.run(["/bin/ps", "-axo", "pid=,ppid=,command="], capture_output=True, text=True)
        rows = [x.split(None, 2) for x in r.stdout.splitlines()]
        return {x[0] for x in rows if len(x) == 3 and x[1] == str(b.proc.pid) and "shutting down" not in x[2]}

    monkeypatch.setattr(nginx, "nginx_test", test)
    monkeypatch.setattr(nginx, "reload_error", reload)
    monkeypatch.setattr(public, "reload_nginx", reload)
    monkeypatch.setattr(public, "loaded", lambda n: True)

    def add(name, kind="app", mode=None, own="", serve=None, patient=True):
        """A site that is open: its .lab block, what was chosen for it, and the listener that public.py makes of that. patient: nginx gives a copy more time than the 200 ms
        of formset.copy(), because the stand-in for the program does not always keep to that."""
        v = {"d": d, "name": name, "app": b.app, "www": b.www, "fpm": b.fpm, "params": PARAMS}
        (b.sites / f"{name}.conf").write_text(HEAD % (v | {"own": own % v if own else ""}) + (serve or KINDS[kind]) % v)
        s = waf.load()
        if mode:
            s["body"]["sites"][name] = {"mode": mode, "allow": []}
        assert waf.apply(s) == ""
        b.ports[name] = b.ports.get(name) or door(b.held)
        text = public.build_conf(name, b.ports[name], (b.sites / f"{name}.conf").read_text())
        public.conf_path(name).write_text(text.replace("_timeout 200ms;", "_timeout 10s;") if patient else text)
        public.write_state(name, {"port": b.ports[name], "ttl_min": 0, "started": 1, "expires": 0, "url": "https://a-b.trycloudflare.com", "live": True})
        return public.conf_path(name)

    def add_all(kind="app", **kw):
        """The same site three times, once in each mode."""
        for m in MODES:
            add(f"{kind}-{m}", kind, m, **kw)

    def start(app=True, inspector=True):
        if app:
            s = Threads(("127.0.0.1", b.app), App)
            threading.Thread(target=s.serve_forever, daemon=True).start()
            b.server = s
        if inspector:
            b.inspector.start()
        t = test()
        assert t.returncode == 0, t.stderr
        b.proc = subprocess.Popen([NGINX, "-e", str(b.err), "-c", str(d / "nginx.conf")], stderr=subprocess.DEVNULL)
        end = time.monotonic() + 20
        while not workers():  # it has them once it got all its ports; before that somebody else may answer there
            assert b.proc.poll() is None and time.monotonic() < end, f"nginx does not run: {b.err.read_text()[-2000:]}"
            time.sleep(0.05)
        for port in b.ports.values():
            for _ in range(200):
                with socket.socket() as c:
                    if c.connect_ex(("127.0.0.1", port)) == 0:
                        break
                time.sleep(0.02)
            else:
                raise AssertionError(b.err.read_text())

    def php():
        if not FPM or not PARAMS.exists():
            pytest.skip("needs PHP-FPM and the parameters of nginx")
        f = short / "fpm.conf"
        f.write_text(f"[global]\ndaemonize = no\nerror_log = {tmp_path}/fpm.log\n[uji]\nlisten = {b.fpm}\npm = static\npm.max_children = 4\n")
        b.procs.append(subprocess.Popen([FPM, "-n", "-F", "-y", str(f)], stderr=subprocess.DEVNULL))
        for _ in range(200):
            if b.fpm.exists():
                return
            time.sleep(0.02)
        raise AssertionError((tmp_path / "fpm.log").read_text())

    def ask(name, path="/", method="GET", body=None, chunked=False, timeout=20, **h):
        c = http.client.HTTPConnection("127.0.0.1", b.ports[name], timeout=timeout)
        head = {"Host": "toko.contoh.com", "User-Agent": "Mozilla/5.0", "CF-Connecting-IP": IP, "X-Forwarded-Proto": "https", **{k.replace("_", "-"): v for k, v in h.items()}}
        t = time.perf_counter()
        try:
            c.request(method, path, body, {k: v for k, v in head.items() if v is not None} | ({"Transfer-Encoding": "chunked"} if chunked else {}), encode_chunked=chunked)
            r = c.getresponse()
            data = r.read()
        finally:
            c.close()
        b.asked[name] += 1
        return Answer(status=r.status, body=data, head=sorted((k.lower(), v) for k, v in r.getheaders() if k.lower() != "date"), get=r.getheader, ms=(time.perf_counter() - t) * 1000)

    def lines(name):
        """The lines of the log, as soon as there is one for each request. nginx writes it when the copy is done too, so a later request can be there first."""

        def rows():
            text = b.log.read_text() if b.log.exists() else ""
            return [x for x in map(json.loads, text[: text.rfind("\n") + 1].splitlines()) if x["h"].split(".")[0] == name]

        until(lambda: len(rows()) >= b.asked[name])
        time.sleep(0.1)  # and none too many
        return rows()

    b.add, b.add_all, b.start, b.php, b.ask, b.lines, b.reload, b.test = add, add_all, start, php, ask, lines, reload, test
    assert waf.install() == ""
    yield b
    for p in [b.proc, *b.procs]:
        if p:
            p.terminate()
            p.wait(10)
    for s in b.held:
        s.close()
    b.inspector.hangs = False
    b.inspector.stop()
    if hasattr(b, "server"):
        b.server.shutdown()
        b.server.server_close()
    shutil.rmtree(short, ignore_errors=True)
