"""Sites behind a real nginx with TLS on loopback, and an app that remembers everything that reaches it: for the tests of `macpanel waf test` and `macpanel public check`.

The nginx has its own configuration, ports, pid file and logs in the folder of the test, and is stopped by its own process."""

import http.client
import http.server
import json
import shutil
import signal
import socket
import socketserver
import subprocess
import threading
import time
from types import SimpleNamespace

import pytest
from labcli import nginx, waf

NGINX = shutil.which("nginx") or shutil.which("/opt/homebrew/bin/nginx")
real = pytest.mark.skipif(not NGINX or not shutil.which("openssl"), reason="needs nginx and openssl")
PROXY = "location / { proxy_set_header Host $host; proxy_pass http://127.0.0.1:%(app)d; }"
HIDDEN = "location ~ /\\.(?!well-known) { return 404; }\n    "  # `root` begins a line, as in every configuration that the panel writes
STATIC = "root %(root)s; location / { try_files $uri $uri/ =404; }"


given = set()


def free():
    """A port that was not given out before: it is only used later, and two parts of a test must not get the same one."""
    while True:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        if port not in given:
            given.add(port)
            return port


class Server(socketserver.ThreadingTCPServer):
    daemon_threads = allow_reuse_address = True


@pytest.fixture
def box(tmp_path, monkeypatch):
    d = tmp_path / "nginx"
    for x in ("sites", "snippets", "public"):
        (d / x).mkdir(parents=True)
    (d / "snippets/tailnet_only.conf").write_text("allow 127.0.0.1;\nallow ::1;\nallow 100.64.0.0/10;\ndeny all;\n")
    b = SimpleNamespace(dir=d, tmp=tmp_path, tls=free(), pub=free(), log=tmp_path / "sites.log", seen=[], answers={}, proc=None, down=False)
    for k, v in {
        "NG": d, "DIR": d / "guard", "STATE": d / "guard/guard.json", "LOG": str(b.log), "HTTPS": b.tls,
        "INCLUDE_HTTP": f"include {d}/guard/http[.]conf;", "INCLUDE_SERVER": f"include {d}/guard/server[.]conf;",
    }.items():  # fmt: skip
        monkeypatch.setattr(waf, k, v, raising=k != "HTTPS" or hasattr(waf, "HTTPS"))
    monkeypatch.setattr(waf, "here", lambda: [])

    class App(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            b.seen.append(self.path)
            status, kind, body = b.answers.get(self.path, b.answers.get("*", (404, "text/html", b"<h1>404</h1>")))
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_POST = do_HEAD = do_GET

        def log_message(self, format, *args):
            pass

    app = Server(("127.0.0.1", 0), App)
    threading.Thread(target=app.serve_forever, daemon=True).start()
    b.app = app.server_address[1]
    (d / "nginx.conf").write_text(
        f"worker_processes 1; daemon off; pid {tmp_path}/n.pid; error_log {tmp_path}/err.log; events {{ worker_connections 64; }}\n"
        "http {\n  variables_hash_bucket_size 128;\n"  # as in formkit.py
        f"  access_log off; default_type application/octet-stream; types {{ text/html html; }}\n"
        f"  client_body_temp_path {tmp_path}/b; proxy_temp_path {tmp_path}/p; fastcgi_temp_path {tmp_path}/f; uwsgi_temp_path {tmp_path}/u; scgi_temp_path {tmp_path}/s;\n"
        f"    include {d}/sites/*.conf;\n    include {d}/public/*.conf;\n}}\n"
    )

    def add(name, serve=PROXY, own="", public=True, guard="include %(d)s/snippets/tailnet_only.conf;"):
        """A site at https://<name>.lab, and at its public address; `serve`: what it does, `own`: in front of that."""
        root = tmp_path / "www" / name
        root.mkdir(parents=True, exist_ok=True)
        v = {"d": d, "app": b.app, "root": root}
        (d / f"sites/{name}.conf").write_text(
            f"server {{\n    listen 127.0.0.1:{b.tls} ssl;\n    server_name {name}.lab;\n    {guard % v}\n"
            f"    ssl_certificate {tmp_path}/x.pem;\n    ssl_certificate_key {tmp_path}/x-key.pem;\n    {own % v}\n    {serve % v}\n}}\n"
        )
        if public:
            (d / f"public/public-{name}.conf").write_text(
                f"server {{ listen 127.0.0.1:{b.pub}; server_name {name}.public.invalid; include {d}/guard/server[.]conf; set_real_ip_from 127.0.0.1; real_ip_header CF-Connecting-IP; {serve % v} }}\n"
            )
        return root

    def test():
        if not NGINX or not b.proc:
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        return subprocess.run([NGINX, "-t", "-c", str(d / "nginx.conf")], capture_output=True, text=True)

    def reload():
        if b.proc and not b.down:
            b.proc.send_signal(signal.SIGHUP)
            time.sleep(0.5)
        return ""

    monkeypatch.setattr(nginx, "NGINX_CONF", d / "nginx.conf")
    monkeypatch.setattr(nginx, "NGINX", NGINX or "/tidak/ada/nginx")
    monkeypatch.setattr(nginx, "nginx_test", test)
    monkeypatch.setattr(nginx, "reload_error", reload)

    def start(install=True):
        key = ["-keyout", f"{tmp_path}/x-key.pem", "-out", f"{tmp_path}/x.pem"]
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=toko.lab", *key], check=True, capture_output=True)
        if install:
            assert waf.install() == ""
        b.proc = subprocess.Popen([NGINX, "-c", str(d / "nginx.conf")], stderr=subprocess.DEVNULL)
        for _ in range(100):
            with socket.socket() as c:
                if c.connect_ex(("127.0.0.1", b.tls)) == 0:
                    return
            time.sleep(0.05)
        raise AssertionError((tmp_path / "err.log").read_text())

    def visit(path="/", ip="203.0.113.7", name="toko", **headers):
        """(status, text) that a visitor gets at the public address; ip "" = a program on this Mac that goes to the listener itself."""
        c = http.client.HTTPConnection("127.0.0.1", b.pub, timeout=5)
        try:
            who = {"CF-Connecting-IP": ip} if ip else {}
            c.request("GET", path, headers={"Host": f"{name}.public.invalid", "User-Agent": "Mozilla/5.0", **who, **{k.replace("_", "-"): v for k, v in headers.items()}})
            r = c.getresponse()
            return r.status, r.read().decode()
        finally:
            c.close()

    def lines():
        time.sleep(0.1)
        return [json.loads(x) for x in b.log.read_text().splitlines()] if b.log.exists() else []

    b.add, b.start, b.visit, b.lines = add, start, visit, lines
    yield b
    app.shutdown()
    app.server_close()
    if b.proc:
        b.proc.terminate()
        b.proc.wait(10)
