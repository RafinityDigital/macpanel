"""The pages that nginx shows itself (labcli/pages.py) and `macpanel pages`, for the most part in a real nginx: what a visitor, the owner and an attacker get."""

import base64
import io
import json
import shutil
import socket
import ssl
import subprocess
import time
import urllib.error
import urllib.request
from types import SimpleNamespace

import pytest
from labcli import nginx, pages, sitepages, waf
from labcli import site as sites

NGINX = shutil.which("nginx") or shutil.which("/opt/homebrew/bin/nginx")
real = pytest.mark.skipif(not NGINX, reason="needs nginx")
HTML = "text/html,application/xhtml+xml"
OWNER, LAN, STRANGER = "100.64.0.9", "192.168.1.20", "203.0.113.7"


@pytest.fixture
def ng(tmp_path, monkeypatch):
    d = tmp_path / "nginx"
    for x in ("sites", "snippets"):
        (d / x).mkdir(parents=True)
    for s in ("toko", "blog", "panel"):
        (d / f"sites/{s}.conf").write_text("server {}\n")
    (d / "snippets/tailnet_only.conf").write_text("allow 127.0.0.1;\nallow 100.64.0.0/10;\ndeny all;\n")
    (d / "nginx.conf").write_text(f"http {{\n    include {d}/sites/*.conf;\n}}\n")
    for k, v in {
        "NG": d, "DIR": d / "guard", "STATE": d / "guard/guard.json", "LOG": str(tmp_path / "sites.log"),
        "INCLUDE_HTTP": f"include {d}/guard/http[.]conf;", "INCLUDE_SERVER": f"include {d}/guard/server[.]conf;",
    }.items():  # fmt: skip
        monkeypatch.setattr(waf, k, v)
    monkeypatch.setattr(nginx, "NGINX_CONF", d / "nginx.conf")
    monkeypatch.setattr(nginx, "nginx_test", lambda: SimpleNamespace(returncode=0, stdout="", stderr=""))
    monkeypatch.setattr(nginx, "reload_error", lambda: "")
    return d


def maintenance(site, state, note=None):
    sitepages.maintenance(SimpleNamespace(site=site, state=state, note=note, note_stdin=False))


def own(monkeypatch, site, code, text):
    monkeypatch.setattr("sys.stdin", io.StringIO(text))
    sitepages.set_page(SimpleNamespace(site=site, code=code))


def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def web(tmp_path, monkeypatch, ng):
    """A real nginx. The address of the visitor comes from X-Test-IP, so that one Mac can play a stranger."""
    at, tls, app = port(), port(), port()
    (tmp_path / "www").mkdir()
    (tmp_path / "www/index.html").write_text("DEPAN")
    (tmp_path / "www/hilang.html").write_text("MILIK SITUS")
    for c, n in (("toko", "toko.lab"), ("blog", "blog.lab"), ("panel", "panel.lab")):
        (ng / f"sites/{c}.conf").write_text(
            f"server {{\n    listen 127.0.0.1:{at};\n    server_name {n};\n    include {ng}/snippets/tailnet_only.conf;\n    client_max_body_size 10;\n    root {tmp_path}/www;\n"
            + ("    error_page 404 /hilang.html;  # its own\n" if c == "blog" else "")
            + f"    location /mati {{ proxy_pass http://127.0.0.1:1; }}\n    location /app {{ proxy_pass http://127.0.0.1:{app}; }}\n    location /tutup {{ deny all; }}\n    location / {{ try_files $uri $uri/ =404; }}\n}}\n"
        )
    (ng / "sites/tunnel.conf").write_text(
        f"server {{\n    listen 127.0.0.1:{at};\n    server_name toko.public.invalid;\n    include {ng}/guard/server[.]conf;\n    root {tmp_path}/www;\n    location / {{ try_files $uri $uri/ =404; }}\n}}\n"
    )
    (ng / "nginx.conf").write_text(
        f"worker_processes 1; daemon off; pid {tmp_path}/n.pid; error_log {tmp_path}/err.log; events {{ worker_connections 64; }}\n"
        f"http {{\n  access_log off; server_tokens off; set_real_ip_from 127.0.0.1; real_ip_header X-Test-IP;\n"
        f"  client_body_temp_path {tmp_path}/b; proxy_temp_path {tmp_path}/p; fastcgi_temp_path {tmp_path}/f; uwsgi_temp_path {tmp_path}/u; scgi_temp_path {tmp_path}/s;\n"
        f'  server {{ listen 127.0.0.1:{app}; location / {{ return 404 "MILIK APLIKASI"; }} }}\n'
        f"    include {ng}/sites/*.conf;\n}}\n"
    )
    monkeypatch.setattr(pages, "LISTEN", f"listen 127.0.0.1:{tls} ssl;")
    monkeypatch.setattr(nginx, "NGINX", NGINX)  # the one that runs here; on Linux it is not the one of Homebrew, and older
    monkeypatch.setattr(nginx, "nginx_test", lambda: subprocess.run([NGINX, "-t", "-c", str(ng / "nginx.conf")], capture_output=True, text=True))
    p = None

    def start():
        nonlocal p
        assert waf.install() == ""
        p = subprocess.Popen([NGINX, "-c", str(ng / "nginx.conf")], stderr=subprocess.DEVNULL)
        for _ in range(100):
            with socket.socket() as c:
                if c.connect_ex(("127.0.0.1", at)) == 0:
                    return
            time.sleep(0.05)
        raise AssertionError((tmp_path / "err.log").read_text())

    def get(host, path="/", ip=OWNER, method="GET", data=None, accept=HTML, lang="id-ID,id;q=0.9", **headers):
        h = {"Host": host, "Accept": accept, "Accept-Language": lang, "X-Test-IP": ip, "User-Agent": "Mozilla/5.0", **{k.replace("_", "-"): v for k, v in headers.items()}}
        r = urllib.request.Request(f"http://127.0.0.1:{at}{path}", method=method, headers=h, data=data)
        try:
            with urllib.request.urlopen(r, timeout=5) as a:
                return SimpleNamespace(code=a.status, text=a.read().decode(), h=a.headers)
        except urllib.error.HTTPError as e:
            return SimpleNamespace(code=e.code, text=e.read().decode(), h=e.headers)

    def lines():
        time.sleep(0.05)
        return [json.loads(x) for x in (tmp_path / "sites.log").read_text().splitlines()]

    yield SimpleNamespace(start=start, get=get, lines=lines, tls=tls, dir=ng, err=tmp_path / "err.log")
    if p:
        p.terminate()
        p.wait(10)


NOTE = "Hanya terlihat dari perangkat Tailscale Anda"


@real
def test_every_error_of_nginx_has_a_page_and_those_of_the_app_stay(web):
    web.start()
    for path, code, title in (("/zz", 404, "Halaman ini tidak ada"), ("/mati", 502, "Situs ini sedang tidak menjawab"), ("/tutup", 403, "Anda tidak bisa membuka halaman ini")):
        r = web.get("toko.lab", path)
        assert (r.code, r.h["Content-Type"], r.h["Cache-Control"]) == (code, "text/html; charset=utf-8", "no-store")
        assert f"<h1>{title}</h1>" in r.text and f"<dd>{code}</dd>" in r.text and "<dd>toko.lab</dd>" in r.text and "nginx/" not in r.text and "$" not in r.text
        assert web.get("toko.lab", path, method="HEAD").text == ""
    r = web.get("toko.lab", "/", method="POST", data=b"x" * 50)
    assert r.code == 413 and "Berkasnya terlalu besar" in r.text
    r = web.get("toko.lab", "/app")
    assert (r.code, r.text) == (404, "MILIK APLIKASI")
    assert web.get("toko.lab").text == "DEPAN"


@real
def test_the_browser_still_asks_for_the_password_of_a_site(web, tmp_path):
    """Without WWW-Authenticate next to our page for 401 no browser would show its password dialog."""
    (tmp_path / "users").write_text("rani:{PLAIN}rahasia\n")
    f = web.dir / "sites/toko.conf"
    f.write_text(f.read_text().replace("    location /mati", f'    auth_basic "Restricted";\n    auth_basic_user_file {tmp_path}/users;\n    location /mati', 1))
    web.start()
    for method, accept in (("GET", HTML), ("HEAD", HTML), ("POST", HTML), ("GET", "application/json")):
        r = web.get("toko.lab", "/", method=method, accept=accept)
        assert (r.code, r.h.get_all("WWW-Authenticate")) == (401, ['Basic realm="Restricted"']), (method, accept)
        assert ("Situs ini dikunci" in r.text) == (method != "HEAD" and accept == HTML)
    key = {"Authorization": "Basic " + base64.b64encode(b"rani:rahasia").decode()}
    assert web.get("toko.lab", "/", **key).text == "DEPAN"
    r = web.get("toko.lab", "/zz", **key)
    assert r.code == 404 and "WWW-Authenticate" not in r.h


@real
@pytest.mark.parametrize("version", ["", "nginx version: nginx/1.28.0\n"], ids=["installed", "older"])
def test_the_headers_of_the_site_are_also_on_our_pages(web, monkeypatch, version):
    """nginx drops the add_header lines of the server where a location has one of its own: a browser app on another address saw a CORS error instead of 502."""
    if version:
        monkeypatch.setattr(nginx, "sh", lambda _: SimpleNamespace(stdout="", stderr=version, returncode=0))
    f = web.dir / "sites/toko.conf"
    f.write_text(f.read_text().replace("    location /mati", "    add_header Access-Control-Allow-Origin * always;\n    add_header X-Biasa ya;\n    location /mati", 1))
    kept = nginx.version() >= (1, 29, 3)
    web.start()
    for path, code in (("/mati", 502), ("/zz", 404), ("/", 200)):
        r = web.get("toko.lab", path)
        assert (r.code, r.h["Access-Control-Allow-Origin"], r.h["X-Biasa"]) == (code, "*" if kept or code == 200 else None, "ya" if code == 200 else None)
        assert r.h["Cache-Control"] == (None if code == 200 else "no-store")
    assert web.get("blog.lab", "/mati").h["Access-Control-Allow-Origin"] is None


def test_the_pages_are_written_also_while_nginx_is_not_installed(ng, monkeypatch):
    """Asking nginx for its version stopped everything after it without a word: no log, no block list, no page."""
    monkeypatch.setattr(nginx, "NGINX", "/tidak/ada/nginx")
    assert nginx.version() == () and waf.install() == ""
    assert "@mp404" in (ng / "guard/server.conf").read_text() and "add_header_inherit" not in (ng / "guard/server.conf").read_text()


@real
def test_the_language_follows_the_browser_and_a_program_gets_plain_text(web):
    web.start()
    assert "This page does not exist" in web.get("toko.lab", "/zz", lang="de,en;q=0.5").text and 'lang="en"' in web.get("toko.lab", "/zz", lang="").text
    r = web.get("toko.lab", "/zz", accept="application/json")
    assert r.code == 404 and r.text.startswith("404\nRequest: ") and "<" not in r.text


@real
def test_only_the_owner_sees_what_is_wrong_and_where_to_repair_it(web):
    web.start()
    r = web.get("toko.lab", "/mati")
    assert NOTE in r.text and 'href="https://panel.lab/#/website/toko"' in r.text
    for who in (
        dict(host="toko.lab", ip=STRANGER),
        dict(host="toko.lab", ip="127.0.0.1", X_Forwarded_For=STRANGER),
        dict(host="toko.public.invalid", ip=OWNER),
        dict(host="toko.public.invalid", ip="127.0.0.1"),
    ):
        t = web.get(path="/zz", **who).text
        assert "panel.lab" not in t and NOTE not in t and "WAF" not in t, who
    r = web.get("toko.lab", "/", ip=LAN)
    assert r.code == 403 and "Nyalakan Tailscale" in r.text and "panel.lab" not in r.text
    r = web.get("panel.lab", "/tutup")
    assert "tidak ada di daftar perangkat" in r.text and "href" not in r.text
    r = web.get("panel.lab", "/mati")
    assert "MacPanel sedang dimulai ulang" in r.text and 'http-equiv="refresh"' in r.text and NOTE not in r.text


@real
def test_a_blocked_visitor_gets_the_page_also_for_a_form(web):
    waf.set_ip(SimpleNamespace(what="block", ip=STRANGER, note="", site=None))
    waf.set_ip(SimpleNamespace(what="block", ip=OWNER, note="", site=None))
    web.start()
    for m, d in (("GET", None), ("POST", b"a=1")):
        r = web.get("toko.public.invalid", "/login", ip=STRANGER, method=m, data=d)
        assert r.code == 403 and "Anda tidak bisa membuka halaman ini" in r.text and "WAF" not in r.text
    t = web.get("toko.lab", "/").text
    assert "WAF menolak permintaan ini" in t and 'https://panel.lab/#/waf"' in t
    number = t.split("Nomor permintaan</dt><dd>")[1][:8]
    assert web.lines()[-1]["i"] == number and web.lines()[-1]["v"] == "ip", "the number on the page is the one in the log"


@real
def test_a_false_host_or_address_does_not_reach_the_page(web):
    web.start()
    for h in ("toko.lab<script>", "x" * 200 + ".lab"):
        assert "<script" not in web.get(h, "/zz", ip=STRANGER).text and "x" * 200 not in web.get(h, "/zz").text
    assert "alert(1)" not in web.get("toko.lab", "/%3Cscript%3Ealert(1)%3C/script%3E").text


@real
def test_an_error_page_of_the_site_wins_and_ours_fill_the_rest(web):
    f = web.dir / "sites/blog.conf"
    old = f.read_text()
    web.start()
    r = web.get("blog.lab", "/zz")
    assert (r.code, r.text) == (404, "MILIK SITUS")
    assert "Situs ini sedang tidak menjawab" in web.get("blog.lab", "/mati").text
    waf.set_ip(SimpleNamespace(what="block", ip=OWNER, note="", site=None))
    f.write_text(f.read_text().replace("error_page 404 ", "error_page 403 404 503 "))
    subprocess.run(
        [NGINX, "-s", "reload", "-e", str(web.dir / "signal.log"), "-c", str(web.dir / "nginx.conf")], check=True, capture_output=True
    )  # -e: otherwise this is noted in the log of the nginx of this Mac
    time.sleep(0.6)
    r = web.get("blog.lab")
    assert r.code == 403 and "MILIK SITUS" not in r.text, "someone who is blocked does not even get the page of the site: it can be the app"
    f.write_text(f.read_text().replace("error_page 403 404 503 ", "error_page 404 "))
    now = f.read_text()
    assert sorted(now.split()) == sorted(old.split()) and now.index("error_page") < now.index("tailnet_only"), "the same lines in another order"
    assert next(web.dir.glob("blog.conf.bak-*")).read_text() == old
    assert waf.own_first(now) == now and (web.dir / "sites/toko.conf").read_text().count("error_page 4") == 0


@real
def test_maintenance_is_for_visitors_and_not_for_the_owner(web):
    maintenance("toko", "on", 'Kembali pukul 10.00 <b>"ya"</b> $host \\n\nbaris dua')
    web.start()
    for who in (dict(host="toko.public.invalid", ip=STRANGER), dict(host="toko.public.invalid", ip=OWNER), dict(host="toko.lab", ip=LAN)):
        r = web.get(**who)
        assert r.code == 503 and "Situs ini sedang dalam perawatan" in r.text and r.h["Retry-After"] == "600", who
        assert "Nomor permintaan" in r.text and web.get(**who, accept="*/*").text.startswith("503\nRequest: "), "these are in the log"
        assert "Kembali pukul 10.00 &lt;b&gt;&quot;ya&quot;&lt;/b&gt; $host \\n\nbaris dua" in r.text
    assert web.get("toko.public.invalid", "/login", ip=STRANGER, method="POST", data=b"a").code == 503
    assert web.get("toko.lab").text == "DEPAN" and web.get("blog.lab", ip=STRANGER).code == 403


@real
def test_a_maintenance_page_of_the_site_itself_is_used(web):
    f = web.dir / "sites/tunnel.conf"  # what `macpanel public` makes: no access list, and the pages of the site before the guard
    f.write_text(f.read_text().replace("    include", "    error_page 503 /hilang.html;\n    include"))
    maintenance("toko", "on")
    web.start()
    r = web.get("toko.public.invalid", "/keranjang", ip=STRANGER, method="POST", data=b"a")
    assert (r.code, r.text) == (503, "MILIK SITUS")


@real
def test_the_owner_can_look_at_a_page_as_a_visitor(web):
    maintenance("blog", "off", "Nanti malam")
    web.start()
    for c, title in (("403", "Anda tidak bisa"), ("404", "tidak ada"), ("502", "tidak menjawab"), ("503", "tidak tersedia"), ("maint", "dalam perawatan")):
        r = web.get("toko.lab", pages.PEEK + c)
        assert r.code == (503 if c == "maint" else int(c)) and title in r.text and NOTE not in r.text
    assert "Nanti malam" in web.get("blog.lab", pages.PEEK + "maint").text and web.get("blog.lab", pages.PEEK + "404").text == "MILIK SITUS"
    assert web.get("toko.public.invalid", pages.PEEK + "maint", ip=OWNER).code == 404 and web.get("toko.lab", pages.PEEK + "maint", ip=STRANGER).code == 403
    assert len(web.lines()) == 2, "looking at a page is no visit"


@real
def test_a_page_of_the_owner_is_sent_as_it_is(web, monkeypatch, capsys):
    text = '<h1>Toko "kami" \\ $host ${uri} é</h1>\n<p>{site} {code} {request}</p>"; } server { listen 1; }\n<script>let a = `${1}`;</script>' + '<!-- é$"\\ -->' * 1500
    own(monkeypatch, "toko", "404", text)
    own(monkeypatch, "toko", "502", "<p>sebentar</p>")
    own(monkeypatch, "toko", "503", "<p>tutup dulu</p>")
    web.start()
    r = web.get("toko.lab", "/zz", ip=OWNER)
    number = r.text.split(" 404 ")[1][:8]
    assert r.code == 404 and r.text == text.replace("{site}", "toko.lab").replace("{code}", "404").replace("{request}", number)
    assert web.get("toko.lab", "/mati").text == "<p>sebentar</p>" and web.get("toko.public.invalid", "/zz", ip=STRANGER).text.startswith("<h1>Toko")
    assert web.get("toko.lab", "/tutup").text.startswith("<!doctype") and web.get("panel.lab", "/zz").text.startswith("<!doctype")
    capsys.readouterr()
    sitepages.show(SimpleNamespace(site="toko", code="404"))
    assert capsys.readouterr().out == text + "\n"


@real
def test_a_paused_site_says_so_and_a_lost_certificate_harms_no_other_site(web, tmp_path):
    pem, key = tmp_path / "tidur.pem", tmp_path / "tidur-key.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", key, "-out", pem, "-days", "2", "-subj", "/CN=tidur.lab"], check=True, capture_output=True)
    conf = "server {{\n    listen 80;\n    server_name {n}.lab;\n    return 301 https://$host$request_uri;\n}}\nserver {{\n    listen 443 ssl;\n    server_name {n}.lab www.{n}.lab;  # two\n    include {d}/snippets/tailnet_only.conf;\n    ssl_certificate {p};\n    ssl_certificate_key {k};\n    root /x;\n}}\n"
    (web.dir / "sites/tidur.conf.disabled").write_text(conf.format(n="tidur", d=web.dir, p=pem, k=key))
    (web.dir / "sites/rusak.conf.disabled").write_text(conf.format(n="rusak", d=web.dir, p="/tidak/ada.pem", k="/tidak/ada-key.pem"))
    (web.dir / "sites/aneh.conf.disabled").write_text("server { listen 443 ssl; server_name a;b; ssl_certificate $x; }")
    assert sorted(waf.paused_sites()) == ["rusak", "tidur"]
    waf.set_site(SimpleNamespace(name="tidur", mode="off", rate=None, login=None))
    waf.set_ip(SimpleNamespace(what="block", ip="100.64.0.10", note="", site=None))
    web.start()

    def ask(name, ip, accept="text/html", lang="id"):
        c = ssl._create_unverified_context()
        with socket.create_connection(("127.0.0.1", web.tls), 5) as s, c.wrap_socket(s, server_hostname=name) as w:
            w.sendall(f"GET / HTTP/1.0\r\nHost: {name}\r\nAccept: {accept}\r\nAccept-Language: {lang}\r\nX-Test-IP: {ip}\r\n\r\n".encode())
            return b"".join(iter(lambda: w.recv(65536), b"")).decode()

    assert web.get("toko.lab").text == "DEPAN"
    r = ask("tidur.lab", OWNER)
    assert " 503 " in r.splitlines()[0] and "Situs ini sedang dijeda" in r and "Aktifkan lagi dari MacPanel" in r and "/#/website/tidur" in r
    assert " 503 " in ask("tidur.lab", "100.64.0.10").splitlines()[0] and web.get("toko.lab", ip="100.64.0.10").code == 403, "nothing is refused by the WAF while a site is paused"
    en = ask("tidur.lab", OWNER, lang="en")
    assert "Nomor permintaan" not in r and "<dt>Kode</dt><dd>503</dd>" in r and "Request number" not in en and "<dt>Time</dt>" in en, "nothing is logged there, so there is nothing to look up"
    assert ask("tidur.lab", OWNER, accept="*/*").endswith("\r\n\r\n503\n"), "the same for a program"
    r = ask("tidur.lab", STRANGER)
    assert " 403 " in r.splitlines()[0] and "dijeda" not in r, "a paused site tells an outsider nothing"
    assert "Nomor permintaan" in r and "\nRequest: " in ask("tidur.lab", STRANGER, accept="*/*"), "also not by a number that is missing"
    with pytest.raises((ssl.SSLError, ConnectionError)):
        ask("rusak.lab", OWNER)
    assert web.get("toko.lab").text == "DEPAN" and not any(x["h"].startswith("tidur") for x in web.lines())


# ---------------------------------------------------------------- settings


def test_a_choice_is_kept_and_forgotten_with_the_site(ng, monkeypatch, capsys):
    assert waf.install() == ""
    maintenance("toko", "on", " Kembali  pukul 10.00\t\n ")
    own(monkeypatch, "toko", "404", "<p>x</p>\r\n")
    maintenance("toko", "off")
    capsys.readouterr()
    sitepages.status("toko", True)
    d = json.loads(capsys.readouterr().out)
    assert d["sites"] == [{"name": "toko", "maint": False, "note": "Kembali pukul 10.00", "own": ["404"]}] and d["codes"] == ["403", "404", "502", "503"]
    monkeypatch.setattr("sys.stdin", io.StringIO("--baris satu\ndua"))
    sitepages.maintenance(SimpleNamespace(site="toko", state="on", note=None, note_stdin=True))
    assert waf.load()["pages"]["toko"]["note"] == "--baris satu\ndua"
    sitepages.reset(SimpleNamespace(site="toko", code="404"))
    maintenance("toko", "off", "")
    assert waf.load()["pages"] == {}
    maintenance("toko", "on")
    waf.forget("toko")
    assert waf.load()["pages"] == {} and "maint" not in [ln.split('"')[3] for ln in (ng / "guard/http.conf").read_text().splitlines() if "toko" in ln]


@pytest.fixture
def toggle(ng, monkeypatch):
    for k, v in {"SITES_DIR": ng / "sites", "nginx_test": lambda: nginx.nginx_test(), "reload_error": lambda: "", "close_public": lambda _: None, "tld": lambda: "lab"}.items():
        monkeypatch.setattr(sites, k, v)
    return sites.site_toggle


@pytest.mark.parametrize("line", ["include sites/*.conf;", "include {d}/sites/toko.conf;"])
def test_a_site_can_be_paused_with_an_nginx_conf_of_ones_own(ng, toggle, line):
    """There the guard cannot be put in, so there is no page for a paused site. Pausing was refused altogether, with "reload gagal"."""
    main = f"http {{\n    {line.format(d=ng)}\n}}\n"
    (ng / "nginx.conf").write_text(main)
    toggle("toko", False)
    assert (ng / "sites/toko.conf.disabled").exists()
    toggle("toko", True)
    assert (ng / "sites/toko.conf").exists() and (ng / "nginx.conf").read_text() == main and not (ng / "guard").exists()


def test_a_site_whose_page_cannot_be_put_up_is_not_paused(ng, toggle, monkeypatch, capsys):
    assert waf.install() == ""
    monkeypatch.setattr(waf, "install", lambda **_: "[emerg] no")
    with pytest.raises(SystemExit):
        toggle("toko", False)
    assert (ng / "sites/toko.conf").exists() and "dikembalikan" in capsys.readouterr().err


@pytest.mark.parametrize("case", ["with a page", "without a certificate", "an nginx.conf of one's own"])
def test_pausing_a_site_loads_nginx_once_with_everything_in_place(ng, toggle, monkeypatch, case):
    """It was loaded without the site first and with its page after that. A visitor in between got a refused connection instead of the page."""
    f = ng / "sites/toko.conf"
    if case == "with a page":
        f.write_text("server {\n    server_name toko.lab;\n    ssl_certificate /a.pem;\n    ssl_certificate_key /a-key.pem;\n}\n")
    if case == "an nginx.conf of one's own":
        (ng / "nginx.conf").write_text("http {\n    include sites/*.conf;\n}\n")
    else:
        assert waf.install() == ""
    http, loads = ng / "guard/http.conf", []

    def load():
        loads.append((f.exists(), http.exists() and "/a.pem" in http.read_text()))
        return ""

    monkeypatch.setattr(nginx, "reload_error", load)
    monkeypatch.setattr(sites, "reload_error", load)
    toggle("toko", False)
    assert loads == [(False, case == "with a page")]
    loads.clear()
    toggle("toko", True)
    assert loads == [(True, False)]


def test_a_new_site_does_not_inherit_the_settings_of_an_old_one(ng, monkeypatch):
    """`addsite.sh --remove` in the terminal, or a removal while another configuration was broken, leaves them: the new site started in maintenance mode."""
    monkeypatch.setattr(sites, "SITES_DIR", ng / "sites")
    monkeypatch.setattr(sites, "stream", lambda _: 0)
    waf.install()
    for n in ("toko", "blog"):
        maintenance(n, "on")
    waf.set_ip(SimpleNamespace(what="block", ip=STRANGER, note="", site=["toko"]))
    (ng / "sites/toko.conf").unlink()
    add = lambda n: sites.site(SimpleNamespace(act="add", name=n, target="3000", php=None))
    add("toko")
    add("blog")  # is there: addsite.sh refuses it
    s = waf.load()
    assert list(s["pages"]) == ["blog"] and s["ips"] == []


@real
def test_a_site_that_is_only_for_the_devices_of_the_owner_loads_the_guard_once(web):
    """The site got a line of its own while the device list did not bring the guard. With both, nginx refused the whole configuration and the update undid itself."""
    (web.dir / "snippets/panel_devices.conf").write_text("allow 127.0.0.1;\nallow 100.64.0.9;\ndeny all;\n")
    f = web.dir / "sites/toko.conf"
    f.write_text(f.read_text().replace("tailnet_only", "panel_devices"))
    f.write_text(waf.with_guard(f.read_text()).replace(f"include {web.dir}/snippets", f"{waf.NOTE_SERVER}\n    {waf.INCLUDE_SERVER}\n    include {web.dir}/snippets"))
    assert f.read_text().count(waf.INCLUDE_SERVER) == 1
    (web.dir / "sites/tidur.conf.disabled").write_text(
        f.read_text().replace("toko.lab", "tidur.lab").replace("root ", "ssl_certificate /tidak/ada.pem;\n    ssl_certificate_key /tidak/ada-key.pem;\n    root ")
    )
    web.start()
    assert waf.INCLUDE_SERVER not in f.read_text() and waf.NOTE_SERVER not in f.read_text() and "client_max_body_size 10;" in f.read_text()
    assert waf.INCLUDE_SERVER not in " ".join(waf.paused_sites()["tidur"][1])
    assert web.get("toko.lab").text == "DEPAN" and "Halaman ini tidak ada" in web.get("toko.lab", "/zz").text
    assert web.get("toko.lab", ip="100.64.0.8").code == 403 and web.lines()[-1]["h"] == "toko.lab"
    old = f.read_text()
    assert waf.install() == "" and f.read_text() == old


@real
@pytest.mark.parametrize("path", ['"{d}/snippets/tailnet_only.conf"', "snippets/tailnet_only.conf", "'snippets/tailnet_*.conf'"], ids=["quotes", "relative", "pattern"])
def test_an_access_list_that_is_included_another_way_brings_the_guard_once(web, path):
    """The site got a second guard, nginx refused the whole configuration, and no site had statistics or a WAF."""
    f = web.dir / "sites/toko.conf"
    f.write_text(f.read_text().replace(f"include {web.dir}/snippets/tailnet_only.conf;", f"# include x;\n    include {path.format(d=web.dir)};\n    error_page 404 /hilang.html;"))
    web.start()
    assert waf.INCLUDE_SERVER not in f.read_text() and web.get("toko.lab", "/zz").text == "MILIK SITUS"
    assert web.lines()[-1]["h"] == "toko.lab"


def test_a_list_of_devices_for_the_panel_gets_the_pages_too(ng):
    """Otherwise a device that is not on the list sees the bare page of nginx, and so does everyone while the panel restarts."""
    f = ng / "snippets/panel_devices.conf"
    f.write_text("allow 127.0.0.1;\ndeny all;\n")
    assert waf.install() == "" and waf.install() == ""
    assert f.read_text() == f"allow 127.0.0.1;\ndeny all;\n{waf.NOTE_SERVER}\n{waf.INCLUDE_SERVER}\n"


@pytest.mark.parametrize("text", ["", "halo", "<p>\x00</p>", "<p>" + "a" * pages.MAX_HTML, "<p>" + "{site}" * 101], ids=["empty", "no-html", "nul", "large", "places"])
def test_what_is_no_page_is_refused_and_nothing_changes(ng, monkeypatch, text):
    waf.install()
    old = (ng / "guard/http.conf").read_text()
    with pytest.raises(SystemExit):
        own(monkeypatch, "toko", "404", text)
    with pytest.raises(SystemExit):
        maintenance("panel", "on")
    with pytest.raises(SystemExit):
        maintenance("tidak-ada", "on")
    assert (ng / "guard/http.conf").read_text() == old


def test_a_damaged_settings_file_is_read_as_nothing(ng):
    waf.DIR.mkdir()
    for bad in ('{"pages": 3}', '{"pages": {"a;b": {"maint": true}, "toko": 5, "blog": {"maint": "ya", "note": 7, "html": {"404": 5, "200": "<p>", "403": "x"}}}}'):
        waf.STATE.write_text(bad)
        assert waf.load()["pages"] in ({}, {"blog": {"maint": False, "note": "", "html": {}}})


def test_the_font_and_the_words_of_every_page(ng):
    letters = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 .,?'-")
    for key, v in pages.SAY.items():
        assert all(v[:4]) and set(v[0] + v[1]) <= letters, f"{key}: a letter that scripts/page-font.py did not keep"
    assert all(len(ln.encode()) < 4096 for ln in waf.http_conf(waf.load()).splitlines())
