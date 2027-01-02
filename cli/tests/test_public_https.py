"""The public address and https: what a real nginx makes of the listener (skipped where nginx is not installed), and the switch of each site."""

import http.client
import http.server
import json
import os
import shutil
import socket
import socketserver
import subprocess
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from labcli import cli, nginx, public, setup, waf

NGINX = shutil.which("nginx") or shutil.which("/opt/homebrew/bin/nginx")
real = pytest.mark.skipif(not NGINX, reason="needs nginx")
HOST = "toko.contoh.com"
HTTP, HTTPS = {"X-Forwarded-Proto": "http"}, {"X-Forwarded-Proto": "https"}
VISITOR = lambda scheme: {"CF-Visitor": f'{{"scheme":"{scheme}"}}'}
SITE = """server {
    listen 443 ssl;
    server_name toko.lab;
    include %(d)s/snippets/tailnet_only.conf;
    ssl_certificate %(d)s/x.pem;
    ssl_certificate_key %(d)s/x-key.pem;
    %(own)s
    location /app { include %(d)s/snippets/proxy.conf; proxy_pass http://127.0.0.1:%(app)d; }
    location / { root %(d)s/www; try_files $uri /index.html; }
}
"""
LOCKED = 'auth_basic "Tim"; auth_basic_user_file %s/users;'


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


@pytest.fixture
def box(tmp_path, monkeypatch):
    """`macpanel public` and `macpanel waf` on folders of their own, with one site. The nginx of b.start() is the real one; without it nginx always agrees unless b.bad is set."""
    d = tmp_path / "nginx"
    for x in ("sites", "snippets", "public", "www"):
        (d / x).mkdir(parents=True)
    (d / "www/index.html").write_text("isi")
    (d / "users").write_text("tim:{PLAIN}sandi\n")
    shutil.copy2(Path(__file__).parents[2] / "nginx/snippets/proxy.conf", d / "snippets/proxy.conf")
    (d / "snippets/tailnet_only.conf").write_text("allow 127.0.0.1;\ndeny all;\n")
    (d / "nginx.conf").write_text(
        f"worker_processes 1; daemon off; pid {tmp_path}/n.pid; error_log {tmp_path}/err.log; events {{ worker_connections 64; }}\n"
        f"http {{\n  access_log off;\n  client_body_temp_path {tmp_path}/b; proxy_temp_path {tmp_path}/p; fastcgi_temp_path {tmp_path}/f; uwsgi_temp_path {tmp_path}/u; scgi_temp_path {tmp_path}/s;\n"
        f"  map $http_upgrade $connection_upgrade {{ default upgrade; '' close; }}\n    include {d}/sites/*.conf;\n    include {d}/public/*.conf;\n}}\n"
    )
    (tmp_path / "sites").mkdir()  # apart from nginx.conf: the .lab side needs a certificate and port 443
    b = SimpleNamespace(dir=d, sites=tmp_path / "sites", port=free(), app=free(), bad="", reloads=0, proc=None, seen=[])
    guard = f"include {d}/guard/server[.]conf;"
    for k, v in {
        "NG": tmp_path,
        "DIR": d / "guard",
        "STATE": d / "guard/guard.json",
        "LOG": str(tmp_path / "sites.log"),
        "INCLUDE_HTTP": f"include {d}/guard/http[.]conf;",
        "INCLUDE_SERVER": guard,
    }.items():
        monkeypatch.setattr(waf, k, v)
    (tmp_path / "snippets").symlink_to(d / "snippets")

    def test():
        if b.proc:
            return subprocess.run([NGINX, "-t", "-c", str(d / "nginx.conf")], capture_output=True, text=True)
        return SimpleNamespace(returncode=int(bool(b.bad)), stdout="", stderr=b.bad)

    def reload():
        if not (r := test()).returncode:
            b.reloads += 1
            if b.proc:
                b.proc.send_signal(1)
                time.sleep(0.4)
        return r.stderr if r.returncode else ""

    for k, v in {"NGINX_CONF": d / "nginx.conf", "nginx_test": test, "reload_error": reload}.items():
        monkeypatch.setattr(nginx, k, v)
    for k, v in {
        "SITES": b.sites,
        "SETTINGS": waf.STATE,
        "CONF_DIR": d / "public",
        "PUBLIC_DIR": tmp_path / "state",
        "GUARD_SERVER": guard,
        "NGINX_CONF": d / "nginx.conf",
        "reload_nginx": reload,
    }.items():
        monkeypatch.setattr(public, k, v)
    b.jobs = []
    monkeypatch.setattr(public, "start_job", lambda *a: b.jobs.append(a))
    monkeypatch.setattr(public, "stop_job", lambda n: b.jobs.append(("stop", n)))
    monkeypatch.setattr(public, "loaded", lambda n: True)

    def site(own="", name="toko"):
        (b.sites / f"{name}.conf").write_text((SITE % {"d": d, "own": own, "app": b.app}).replace("toko.lab", f"{name}.lab"))

    def opened(text=None, name="toko"):
        """Open since a while: the listener (text: as an older version wrote it) and the state."""
        f = public.conf_path(name)
        f.write_text(text or public.build_conf(name, b.port, (b.sites / f"{name}.conf").read_text()))
        public.write_state(name, {"port": b.port, "ttl_min": 0, "started": 1, "expires": 0, "url": "https://a-b.trycloudflare.com", "live": True})
        return f

    def start():
        class App(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                b.seen.append(self.headers.get_all("X-Forwarded-Proto"))
                self.send_response(200)
                self.end_headers()

            def log_message(self, *a):
                pass

        b.server = socketserver.TCPServer(("127.0.0.1", b.app), App)
        threading.Thread(target=b.server.serve_forever, daemon=True).start()
        b.proc = subprocess.Popen([NGINX, "-c", str(d / "nginx.conf")], stderr=subprocess.DEVNULL)
        for _ in range(100):
            with socket.socket() as c:
                if c.connect_ex(("127.0.0.1", b.port)) == 0:
                    return
            time.sleep(0.05)
        raise AssertionError((tmp_path / "err.log").read_text())

    def ask(path="/", method="GET", body=None, **h):
        c = http.client.HTTPConnection("127.0.0.1", b.port, timeout=5)
        c.request(method, path, body, {"Host": HOST, "User-Agent": "Mozilla/5.0", **h.pop("headers", {}), **h})
        r = c.getresponse()
        r.read()
        c.close()
        return r.status, r.getheader("Location")

    b.site, b.opened, b.start, b.ask = site, opened, start, ask
    site()
    yield b
    if b.proc:
        b.proc.terminate()
        b.proc.wait(10)
        b.server.shutdown()
        b.server.server_close()


def lab(*argv):
    cli.HANDLERS["public"](cli.build_parser().parse_args(["public", *argv]))


def older(b):
    """The listener as 1.9.0 wrote it."""
    return public.build_conf("toko", b.port, (b.sites / "toko.conf").read_text(), False)


# ---------------------------------------------------------------- a real nginx


@real
def test_http_goes_to_https_with_the_same_address(box):
    box.opened()
    box.start()
    for path in ("/", "/a/b%20c/?x=1&y=%2F&z=a+b", "/app/masuk?kembali=/beranda", "//ganda//x", "/?u=http://lain.com/"):
        for h in (HTTP, VISITOR("http"), HTTP | VISITOR("http"), {"CF-Visitor": '{ "scheme": "http"}'}):
            assert box.ask(path, headers=h) == (307, f"https://{HOST}{path}"), (path, h)
    assert box.ask("/app", "POST", b"sandi=x", headers=HTTP) == (307, f"https://{HOST}/app"), "307 keeps the method and what was sent"
    assert box.seen == []


@real
def test_only_a_plain_http_is_redirected(box):
    """Anything else has to answer: a redirect that comes back to the same answer never ends."""
    box.opened()
    box.start()
    for h in (
        {},
        HTTPS,
        VISITOR("https"),
        HTTPS | VISITOR("https"),
        HTTP | VISITOR("https"),
        HTTPS | VISITOR("http"),
        {"X-Forwarded-Proto": ""},
        {"X-Forwarded-Proto": "httpx"},
        {"CF-Visitor": "http"},
    ):
        assert box.ask("/x?y=1", headers=h) == (200, None), h


@real
def test_a_password_is_never_asked_for_over_http(box):
    box.site(LOCKED % box.dir)
    box.opened()
    box.start()
    assert box.ask("/", headers=HTTP) == (307, f"https://{HOST}/")
    assert box.ask("/", headers=HTTP | {"Authorization": "Basic dGltOnNhbmRp"}) == (307, f"https://{HOST}/")
    assert box.ask("/", headers=HTTPS)[0] == 401 and box.ask("/")[0] == 401
    assert box.ask("/", headers=HTTPS | {"Authorization": "Basic dGltOnNhbmRp"})[0] == 200


@real
def test_php_is_not_reached_over_http(box):
    box.site(f"location ~ \\.php$ {{ fastcgi_pass 127.0.0.1:{free()}; }}")  # nobody listens there, so reaching it is a 502
    box.opened()
    box.start()
    assert box.ask("/index.php?a=1", headers=HTTP) == (307, f"https://{HOST}/index.php?a=1") and box.ask("/index.php?a=1", headers=HTTPS)[0] == 502


@real
def test_a_redirect_of_the_site_itself_comes_later(box):
    box.site("return 302 http://lain.com/;")
    box.opened()
    box.start()
    assert box.ask("/x", headers=HTTP) == (307, f"https://{HOST}/x") and box.ask("/x", headers=HTTPS) == (302, "http://lain.com/")


@real
def test_the_guard_still_refuses_over_http(box):
    waf.set_rule(SimpleNamespace(what="add", kind="ua", value="AhrefsBot", only=False, note="", site=None))
    waf.set_ip(SimpleNamespace(what="block", ip="203.0.113.0/24", note="", site=None))
    box.opened()
    box.start()
    assert box.ask("/", headers=HTTP | {"User-Agent": "AhrefsBot/7"}) == (403, None)
    assert box.ask("/", headers=HTTP | {"CF-Connecting-IP": "203.0.113.5"}) == (403, None)
    assert box.ask("/", headers=HTTP | {"CF-Connecting-IP": "198.51.100.5"})[0] == 307
    assert box.ask("/", "TRACE", headers=HTTP)[0] == 405 and box.ask("/.env", headers=HTTPS)[0] == 404


@real
def test_the_app_hears_that_the_visitor_uses_https(box):
    """A site with a port takes its headers from snippets/proxy.conf, where `$scheme` is http behind the tunnel: the app then wrote http links."""
    box.opened()
    box.start()
    assert box.ask("/app", headers=HTTPS)[0] == 200 and box.ask("/app")[0] == 200
    assert box.seen == [["https"], ["https"]]


@real
def test_the_switch_works_while_the_site_is_open(box, capsys):
    f = box.opened()
    state = public.state_path("toko").read_text()
    box.start()
    assert box.ask("/a?b=c", headers=HTTP)[0] == 307
    lab("https", "toko", "off")
    assert box.ask("/a?b=c", headers=HTTP) == (200, None), "off = as it was before 1.9.1"
    assert f.read_text() == older(box)
    lab("https", "toko", "on")
    assert box.ask("/a?b=c", headers=HTTP) == (307, f"https://{HOST}/a?b=c")
    assert box.jobs == [] and public.state_path("toko").read_text() == state, "the tunnel and the address are left alone"
    assert capsys.readouterr().out.splitlines() == ["OK: alamat publik toko juga bisa dibuka lewat http", "OK: alamat publik toko selalu memakai https"]


@real
@pytest.mark.parametrize("path", [["nginx", "reload"], ["setup", "upgrade"]], ids=" ".join)
def test_a_site_that_was_open_before_the_update_gets_it(box, monkeypatch, path):
    """The listener and the state of 1.9.0, without a setting. The port, the state and the tunnel stay, and with that the address."""
    f = box.opened(older(box))
    state = public.state_path("toko").read_text()
    box.start()
    assert box.ask("/x?y=1", headers=HTTP) == (200, None)
    if path[0] == "setup":
        for k in ("panel_site", "jobs_via_panel", "refresh_panel_jobs"):
            monkeypatch.setattr(setup, k, lambda: None)
        monkeypatch.setattr(setup.backup, "BK_PLIST", box.dir / "none")
        setup.upgrade()
    else:
        monkeypatch.setattr(nginx, "sh", lambda cmd: SimpleNamespace(returncode=int(bool(nginx.reload_error())), stdout="", stderr=""))
        monkeypatch.setattr(nginx.isolaterun.core, "SITES", box.dir / "sites")  # an isolated site of this Mac has nothing to do with it
        nginx.nginx(SimpleNamespace(act="reload"))
    assert box.ask("/x?y=1", headers=HTTP) == (307, f"https://{HOST}/x?y=1")
    assert public.listens_on("toko") == box.port and public.state_path("toko").read_text() == state and box.jobs == [] and f.exists()


# ---------------------------------------------------------------- the setting


def rows(capsys):
    capsys.readouterr()
    lab("status", "--json")
    d = json.loads(capsys.readouterr().out)
    return {r["site"]: r["https"] for r in d["tunnels"]}, d["plain_http"]


def test_it_is_on_until_the_owner_turns_it_off(box, capsys):
    box.site(name="blog")
    f, other = box.opened(), box.opened(name="blog")
    keep = other.read_text()
    assert "return 307" in f.read_text() and rows(capsys) == ({"toko": True, "blog": True}, [])
    lab("https", "toko", "off")
    assert "return 307" not in f.read_text() and other.read_text() == keep
    assert rows(capsys) == ({"toko": False, "blog": True}, ["toko"])
    lab("https", "toko", "on")
    assert "return 307" in f.read_text() and rows(capsys) == ({"toko": True, "blog": True}, [])


def test_the_setting_outlives_the_address_and_goes_with_the_site(box, capsys):
    lab("https", "toko", "off")
    assert rows(capsys) == ({}, ["toko"]) and not public.conf_path("toko").exists(), "also before the site is opened"
    box.opened()
    lab("off", "toko")
    assert rows(capsys) == ({}, ["toko"])
    (box.sites / "toko.conf").rename(box.sites / "toko.conf.disabled")
    lab("https", "toko", "off")
    assert rows(capsys) == ({}, ["toko"]), "a paused site"
    (box.sites / "toko.conf.disabled").rename(box.sites / "toko.conf")
    assert "return 307" not in box.opened().read_text()
    waf.set_site(SimpleNamespace(name="toko", mode="block", rate=None, login=None))
    assert rows(capsys)[1] == ["toko"], "another setting of the same file keeps it"
    waf.forget("toko")
    assert rows(capsys)[1] == [] and "return 307" in public.build_conf("toko", box.port, (box.sites / "toko.conf").read_text())


@pytest.mark.parametrize("text", ["{", "[]", '{"public": 7}', '{"public": {"toko": 7}}', '{"public": {"toko": {"https": 0}}}', '{"public": {"toko": {"https": "off"}}}', '{"public": {"toko": {}}}'])
def test_a_damaged_setting_is_the_safe_one(box, text):
    waf.DIR.mkdir()
    waf.STATE.write_text(text)
    assert public.plain_sites() == set() and "return 307" in public.build_conf("toko", box.port, (box.sites / "toko.conf").read_text())


def test_when_nginx_refuses_nothing_changes(box, capsys):
    f = box.opened()
    before = f.read_text()
    box.bad = "[emerg] boom"
    with pytest.raises(SystemExit):
        lab("https", "toko", "off")
    assert "[emerg] boom" in capsys.readouterr().err
    assert f.read_text() == before and public.plain_sites() == set() and box.reloads == 0
    box.opened(older(box))
    assert public.renew() == "[emerg] boom" and f.read_text() == older(box), "after an update: a listener that nginx refuses does not stay"


def test_an_update_leaves_a_listener_that_is_right_alone(box):
    f = box.opened()
    os.utime(f, (1, 1))
    assert public.renew() == "" and box.reloads == 0 and f.stat().st_mtime == 1


@pytest.mark.parametrize("name, why", [("panel", "situs sistem"), ("mailpit", "situs sistem"), ("tidak-ada", "tidak ada"), ("../toko", "tidak ada"), ("", "tidak ada")])
def test_a_site_that_cannot_be_public_has_no_switch(box, capsys, name, why):
    with pytest.raises(SystemExit):
        lab("https", name, "off")
    assert why in capsys.readouterr().err and not waf.STATE.exists()


def test_only_a_file_that_uses_the_scheme_is_copied_in(box):
    (box.dir / "snippets/lain.conf").write_text("add_header X-Lain 1;\n")
    (box.dir / "snippets/dalam.conf").write_text(f"include {box.dir}/snippets/proxy.conf; # akhir")
    box.site(
        f"include {box.dir}/snippets/lain.conf; include {box.dir}/hilang.conf;\n    # include {box.dir}/snippets/proxy.conf;\n    location /d {{ include {box.dir}/snippets/dalam.conf; }}\n    set $a $scheme; set $b ${{scheme}}://; set $schemes 1;"
    )
    c = public.build_conf("toko", box.port, (box.sites / "toko.conf").read_text())
    assert f"include {box.dir}/snippets/lain.conf;" in c and f"include {box.dir}/hilang.conf;" in c and f"# include {box.dir}/snippets/proxy.conf;" in c
    assert c.count("proxy_set_header X-Forwarded-Proto https;") == 2 and "dalam.conf" not in c and "$scheme;" not in c
    assert "set $a https;" in c and "set $b https://;" in c and "set $schemes 1;" in c
