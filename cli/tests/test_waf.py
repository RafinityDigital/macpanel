"""lab waf: the settings, the generated nginx files, and what a real nginx makes of them (skipped where nginx is not installed)."""

import json
import re
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest
from labcli import nginx, waf

NGINX = shutil.which("nginx") or shutil.which("/opt/homebrew/bin/nginx")
real = pytest.mark.skipif(not NGINX, reason="needs nginx")


@pytest.fixture
def ng(tmp_path, monkeypatch):
    """server/nginx with two sites and the panel; nginx itself always agrees unless n.bad is set."""
    d = tmp_path / "nginx"
    for x in ("sites", "snippets", "guard"):
        (d / x).mkdir(parents=True)
    (d / "guard").rmdir()
    for s in ("toko", "blog", "panel"):
        (d / f"sites/{s}.conf").write_text("server {}\n")
    (d / "sites/tua.conf.disabled").write_text("")
    (d / "snippets/tailnet_only.conf").write_text("allow 127.0.0.1;\ndeny all;\n")
    (d / "nginx.conf").write_text(f"http {{\n    include {d}/sites/*.conf;\n}}\n")
    n = SimpleNamespace(dir=d, guard=d / "guard", bad="", reloads=0)
    for k, v in {"NG": d, "DIR": d / "guard", "STATE": d / "guard/guard.json", "INCLUDE_HTTP": f"include {d}/guard/http[.]conf;", "INCLUDE_SERVER": f"include {d}/guard/server[.]conf;"}.items():
        monkeypatch.setattr(waf, k, v)
    monkeypatch.setattr(nginx, "NGINX_CONF", d / "nginx.conf")
    monkeypatch.setattr(nginx, "nginx_test", lambda: SimpleNamespace(returncode=int(bool(n.bad)), stdout="", stderr=n.bad))

    def reload():
        n.reloads += 1
        return ""

    monkeypatch.setattr(nginx, "reload_error", reload)
    return n


def site(name, mode=None, rate=None, login=None):
    waf.set_site(SimpleNamespace(name=name, mode=mode, rate=rate, login=login))


def ip(act, addr, note=""):
    waf.set_ip(SimpleNamespace(what=act, ip=addr, note=note))


def snapshot(d):
    return {str(f.relative_to(d)): f.read_text() for f in d.rglob("*") if f.is_file() and ".bak." not in f.name and f.name != ".lock"}


def test_install_adds_its_two_lines_once_and_leaves_the_sites_alone(ng):
    sites = snapshot(ng.dir / "sites")
    assert waf.install() == "" and waf.install() == ""
    main = (ng.dir / "nginx.conf").read_text()
    assert main.count("guard/http[.]conf") == 1 and main.index("guard/http") < main.index("sites/*.conf"), "the log format must be known before a site uses it"
    assert (ng.dir / "snippets/tailnet_only.conf").read_text().count("guard/server[.]conf") == 1
    assert snapshot(ng.dir / "sites") == sites and len(list(ng.dir.glob("nginx.conf.bak.*"))) == 1


OWN_LIST = """# server { listen 443; } only in a comment
server {
    listen 80; listen [::]:80;
    server_name khusus.lab;
    return 301 https://$host$request_uri;
}
server {
    listen 443 ssl; listen [::]:443 ssl;
    server_name khusus.lab;
    include %s/snippets/devices.conf;
    location / { proxy_pass http://127.0.0.1:8899; }
}
# end
"""


def covered(capsys):
    capsys.readouterr()
    waf.status(True)
    return {s["name"]: s["covered"] for s in json.loads(capsys.readouterr().out)["sites"]}


def test_a_site_with_its_own_access_list_is_covered_too(ng, capsys):
    """It does not load tailnet_only.conf, so blocked addresses could open it and its visits were not counted."""
    (ng.dir / "snippets/devices.conf").write_text("allow 127.0.0.1;\ndeny all;\n")
    f, old = ng.dir / "sites/khusus.conf", OWN_LIST % ng.dir
    f.write_text(old)
    plain = "server { listen [::]:8443 ssl; location / { return 200; } }"
    (ng.dir / "sites/polos.conf.disabled").write_text(plain)
    before = snapshot(ng.dir / "sites")
    assert covered(capsys) == {"blog": True, "khusus": False, "polos": False, "toko": True, "tua": True}
    ng.bad = "[emerg] no"
    assert waf.install() and snapshot(ng.dir / "sites") == before
    ng.bad = ""
    assert waf.install() == "" and waf.install() == ""
    line = f"    {waf.NOTE_SERVER}\n    {waf.INCLUDE_SERVER}\n"
    now = f.read_text()
    assert now.count(waf.INCLUDE_SERVER) == 1 and now.replace(line, "") == old and now.index(waf.INCLUDE_SERVER) > now.index("return 301"), "one line, in the block that answers"
    assert (ng.dir / "sites/polos.conf.disabled").read_text().count(waf.INCLUDE_SERVER) == 1
    assert all(covered(capsys).values())
    assert next(ng.dir.glob("khusus.conf.bak-*")).read_text() == old
    assert "guard" not in (ng.dir / "sites/panel.conf").read_text()


def test_a_public_copy_of_such_a_site_loads_the_guard_once(ng, monkeypatch):
    from labcli import public

    (ng.dir / "snippets/devices.conf").write_text("allow 127.0.0.1;\ndeny all;\n")
    monkeypatch.setattr(public, "GUARD_SERVER", waf.INCLUDE_SERVER)
    c = public.build_conf("khusus", 8450, waf.with_guard(OWN_LIST % ng.dir))
    assert c.count(waf.INCLUDE_SERVER) == 1 and "devices.conf" not in c


def test_an_older_file_becomes_exactly_the_one_of_this_release(ng):
    """Otherwise install.sh takes it for a file that its owner changed and never updates it again."""
    repo = Path(__file__).parents[2] / "nginx"
    for rel, note in (("nginx.conf", waf.NOTE_HTTP), ("snippets/tailnet_only.conf", waf.NOTE_SERVER)):
        now = (repo / rel).read_text().replace("__ROOT__/server/nginx", str(ng.dir))
        assert note in now
        (ng.dir / rel).write_text(re.sub(rf"^ *{re.escape(note)}\n.*\n", "", now, flags=re.M))
        assert waf.install() == "" and (ng.dir / rel).read_text() == now


def test_when_nginx_refuses_everything_is_as_before(ng, capsys):
    old = snapshot(ng.dir)
    ng.bad = "[emerg] unknown"
    assert "unknown" in waf.install() and snapshot(ng.dir) == old
    ng.bad = ""
    waf.install()
    site("toko", mode="block")
    old = snapshot(ng.dir)
    ng.bad = "[emerg] no"
    with pytest.raises(SystemExit):
        ip("block", "203.0.113.7")
    assert snapshot(ng.dir) == old and "pengaturan lama dikembalikan" in capsys.readouterr().err


def test_an_nginx_conf_without_the_sites_is_named(ng):
    (ng.dir / "nginx.conf").write_text("http {}\n")
    old = snapshot(ng.dir)
    assert "tambahkan sendiri" in waf.install() and snapshot(ng.dir) == old
    (ng.dir / "nginx.conf").unlink()
    assert waf.install() == ""


def test_a_choice_changes_only_itself(ng, capsys):
    site("toko", mode="block", rate=5, login="on")
    site("toko", rate=0)
    ip("block", " 203.0.113.9/24 ", "scan <b>")
    ip("allow", "::ffff:198.51.100.4")
    ip("block", "2001:DB8::1")
    ip("allow", "203.0.113.0/24")
    capsys.readouterr()
    waf.status(True)
    d = json.loads(capsys.readouterr().out)
    assert d["on"] and [(s["name"], s["mode"], s["rate"], s["login"]) for s in d["sites"]] == [("blog", "log", 0, False), ("toko", "block", 0, True), ("tua", "log", 0, False)]
    assert [(x["ip"], x["act"]) for x in d["ips"]] == [("198.51.100.4", "allow"), ("2001:db8::1", "deny"), ("203.0.113.0/24", "allow")]
    ip("remove", "2001:db8:0::1")
    assert len(waf.load()["ips"]) == 2
    waf.forget("toko")
    assert "toko" not in waf.load()["sites"]


@pytest.mark.parametrize(
    "f",
    [
        lambda: site("panel", mode="block"),
        lambda: site("../x", mode="off"),
        lambda: site("tidak-ada", mode="off"),
        lambda: ip("block", "127.0.0.1"),
        lambda: ip("block", "127.0.0.0/8"),
        lambda: ip("block", "::1"),
        lambda: ip("block", "0.0.0.0/0"),
        lambda: ip("block", "::/0"),
        lambda: ip("block", "203.0.113.7; deny all"),
        lambda: ip("block", ""),
        lambda: ip("remove", "203.0.113.7"),
    ],
)
def test_what_may_not_happen_does_not(ng, f):
    waf.install()
    old = snapshot(ng.dir)
    with pytest.raises(SystemExit):
        f()
    assert snapshot(ng.dir) == old


def test_a_damaged_settings_file_cannot_write_nginx_code(ng):
    waf.DIR.mkdir()
    for bad in (
        "",
        "[]",
        "{",
        json.dumps(
            {"sites": {"a;b": {"mode": "block"}, "toko": {"mode": "x;", "rate": "9", "login": "yes"}, "blog": 3}, "ips": [{"ip": "1.1.1.1; return 200"}, {"ip": "1.1.1.1", "act": "} evil"}, 5, {}]}
        ),
    ):
        waf.STATE.write_text(bad)
        s = waf.load()
        assert waf.site(s, "toko") == {"mode": "log", "rate": 0, "login": False} and [x["ip"] for x in s["ips"]] in ([], ["1.1.1.1"])
        assert "evil" not in waf.http_conf(s) and "a;b" not in waf.http_conf(s)


# ---------------------------------------------------------------- a real nginx


@pytest.fixture
def web(tmp_path, monkeypatch, ng):
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    log = tmp_path / "sites.log"
    monkeypatch.setattr(waf, "LOG", str(log))
    (tmp_path / "www").mkdir()
    for n in ("index.html", "login"):
        (tmp_path / "www" / n).write_text("ok")
    for h, name in (("toko", "toko.lab"), ("blog", "blog.test *.blog.test"), ("panel", "panel.lab")):
        (ng.dir / f"sites/{h}.conf").write_text(
            f"server {{ listen 127.0.0.1:{port}; server_name {name}; include {ng.dir}/snippets/tailnet_only.conf; root {tmp_path}/www; location / {{ error_page 405 =200 $uri; try_files $uri /index.html; }} }}\n"
        )
    (ng.dir / "sites/tunnel.conf").write_text(
        f"server {{ listen 127.0.0.1:{port}; server_name toko.public.invalid; set_real_ip_from 127.0.0.1; real_ip_header CF-Connecting-IP; include {ng.dir}/guard/server[.]conf; root {tmp_path}/www; }}\n"
    )
    (ng.dir / "nginx.conf").write_text(
        f"worker_processes 1; daemon off; pid {tmp_path}/n.pid; error_log {tmp_path}/err.log; events {{ worker_connections 64; }}\n"
        f"http {{\n  access_log off;\n  client_body_temp_path {tmp_path}/b; proxy_temp_path {tmp_path}/p; fastcgi_temp_path {tmp_path}/f; uwsgi_temp_path {tmp_path}/u; scgi_temp_path {tmp_path}/s;\n    include {ng.dir}/sites/*.conf;\n}}\n"
    )
    monkeypatch.setattr(nginx, "nginx_test", lambda: subprocess.run([NGINX, "-t", "-c", str(ng.dir / "nginx.conf")], capture_output=True, text=True))
    p = None

    def start():
        nonlocal p
        assert waf.install() == ""
        p = subprocess.Popen([NGINX, "-c", str(ng.dir / "nginx.conf")], stderr=subprocess.DEVNULL)
        for _ in range(100):
            with socket.socket() as c:
                if c.connect_ex(("127.0.0.1", port)) == 0:
                    return
            time.sleep(0.05)
        raise AssertionError((tmp_path / "err.log").read_text())

    def get(host, path="/", method="GET", **headers):
        r = urllib.request.Request(
            f"http://127.0.0.1:{port}{path}",
            method=method,
            headers={"Host": host, "User-Agent": "Mozilla/5.0", **{k.replace("_", "-"): v for k, v in headers.items()}},
            data=b"" if method == "POST" else None,
        )
        try:
            with urllib.request.urlopen(r, timeout=5) as a:
                return a.status
        except urllib.error.HTTPError as e:
            return e.code

    def lines():
        time.sleep(0.05)
        return [json.loads(x) for x in log.read_text().splitlines()] if log.exists() else []

    yield SimpleNamespace(start=start, get=get, lines=lines)
    if p:
        p.terminate()
        p.wait(10)


ATTACKS = {
    "secret": ["/.env", "/app/.git/config", "/%2eenv".replace("%2e", "."), "/.env.local", "/wp-config.php.bak"],
    "traversal": ["/x?f=../../a", "/x?f=..%2f..%2fetc%2fpasswd", "/x?f=%2e%2e%2fa", "/x?f=/etc/passwd"],
    "sqli": ["/?id=1+UNION+SELECT+1", "/?id=1%20union%20all%20select%202", "/?q=%27%20or%201=1", "/?q=1%27+AND+sleep(5)", "/?t=information_schema.tables", "/?id=1/**/union/**/select/**/1"],
    "xss": ["/?q=%3Cscript%3Ealert(1)", "/?q=%3Cimg%20src=x%20onerror=alert(1)", "/?u=javascript:alert(1)"],
    "code": ["/?f=php://input", "/?x=$%7Bjndi:ldap://a", "/?c=;wget+http://x", "/vendor/phpunit/src/Util/PHP/eval-stdin.php"],
}
FINE = [
    "/", "/login", "/products/union-jack-select-shoes", "/?q=select+a+union", "/?q=rock+%27n%27+roll", "/?q=it%27s+orange", "/?q=script+writer", "/a..b/c", "/v1.2..3/x", "/.well-known/acme-challenge/x",
    "/?next=/dashboard%3Fa%3D1", "/environment", "/files/report.env-2026.pdf".replace(".env", "-env"), "/?name=O%27Brien+and+sons", "/build/assets/app-sleep.js", "/?q=curl+hair", "/node_modules/.vite/deps/a.js", "/?q=caf%C3%A9",
]  # fmt: skip


@real
def test_rules_catch_attacks_and_leave_ordinary_addresses_alone(web, ng):
    site("toko", mode="block")
    web.start()
    for rid, paths in ATTACKS.items():
        for p in paths:
            assert web.get("toko.lab", p) == 403, (rid, p)
            assert web.get("blog.test", p) != 403, "log mode only watches"
            a, b = web.lines()[-2:]
            assert (a["r"], a["v"], b["r"], b["v"]) == (rid, "block", rid, "log"), p
    for p in FINE:
        assert web.get("toko.lab", p) == 200, p
        assert web.lines()[-1]["r"] == "", p
    assert web.get("toko.lab", User_Agent="sqlmap/1.7") == 403
    assert web.get("panel.lab", "/.env") == 200 and web.lines()[-1]["h"] != "panel.lab", "the panel is neither blocked nor logged"
    n = len(web.lines())
    web.get("toko.lab", User_Agent="panel-probe")
    assert len(web.lines()) == n


@real
def test_a_blocked_address_cannot_open_a_site_with_its_own_access_list(web, ng):
    f = ng.dir / "sites/blog.conf"
    (ng.dir / "snippets/devices.conf").write_text("allow 127.0.0.1;\ndeny all;\n")
    f.write_text(f.read_text().replace("tailnet_only.conf", "devices.conf"))
    ip("block", "2001:db8:1:2::/64")
    web.start()
    assert web.get("blog.test", X_Forwarded_For="2001:db8:1:2::9") == 403 and web.get("blog.test", X_Forwarded_For="2001:db8:1:3::9") == 200
    assert [(x["h"], x["v"]) for x in web.lines()] == [("blog.test", "ip"), ("blog.test", "")]


@real
def test_addresses_behind_a_proxy_are_the_real_ones(web, ng):
    ip("block", "203.0.113.0/24")
    ip("allow", "203.0.113.9")
    ip("block", "2001:db8::/32")
    site("toko", mode="block")
    web.start()
    fwd = lambda x, path="/", host="toko.lab": web.get(host, path, X_Forwarded_For=x)
    assert [fwd("203.0.113.5"), fwd("203.0.113.9"), fwd("2001:db8::7"), fwd("198.51.100.1")] == [403, 200, 403, 200]
    assert fwd("203.0.113.5", host="sub.blog.test") == 403, "a blocked address is blocked everywhere, on subdomains too"
    assert fwd("203.0.113.5, 198.51.100.1") == 200 and web.lines()[-1]["ip"] == "198.51.100.1", "only the last address was added by the tunnel; the rest is what the visitor claims"
    assert fwd("203.0.113.9", "/.env") == 200, "an allowed address is not looked at"
    assert web.get("toko.public.invalid", CF_Connecting_IP="203.0.113.5") == 403 and web.get("toko.public.invalid", "/.env", CF_Connecting_IP="198.51.100.2") == 403
    assert web.lines()[-1]["ip"] == "198.51.100.2" and web.lines()[-1]["h"] == "toko.public.invalid"


@real
def test_limits_count_per_visitor_and_never_slow_this_mac_down(web, ng):
    site("toko", rate=2, login="on")
    web.start()
    many = lambda n, **k: [web.get("toko.lab", **k) for _ in range(n)]
    got = many(14, X_Forwarded_For="198.51.100.1")
    assert got[:9] == [200] * 9 and got[-1] == 429 and web.lines()[-1]["l"] == "REJECTED"
    assert many(3, X_Forwarded_For="198.51.100.2") == [200] * 3
    assert many(20) == [200] * 20
    assert [web.get("blog.test", X_Forwarded_For="198.51.100.1") for _ in range(20)] == [200] * 20
    tries = [web.get("toko.lab", "/login?x=1", "POST", X_Forwarded_For="198.51.100.3") for _ in range(8)]
    assert tries[:6].count(429) == 0 and tries[-1] == 429
    ip("allow", "198.51.100.1")
    assert re.search(r"mp_ip\|\$server_name", (ng.guard / "http.conf").read_text())


@real
def test_every_size_of_settings_is_accepted(web, ng):
    for i in range(60):
        (ng.dir / f"sites/situs-dengan-nama-panjang-{i}.conf").write_text("")
    s = waf.load()
    s["sites"] = {f"situs-dengan-nama-panjang-{i}": {"mode": waf.MODES[i % 3], "rate": waf.RATES[i % 5], "login": True} for i in range(60)}
    s["ips"] = [{"ip": f"203.0.{i // 250}.{i % 250}", "act": "deny", "note": "", "at": 0} for i in range(waf.MAX_IPS)]
    waf.DIR.mkdir(exist_ok=True)
    assert waf.apply(s) == ""
