# ruff: noqa: F811 - the fixture of formkit.py
"""`macpanel public attack` at a real nginx, for an app, files and PHP, in the three modes for the contents of forms (formkit.py). A stand-in signs the passes.

Nothing here attacks anything: ordinary requests, cookies that are exchanged, and addresses that are meant for examples."""

import hashlib
import json
import re
import socket
import subprocess
import threading
import time
from collections import Counter
from urllib.parse import quote

import pytest
from formkit import IP, MODES, NGINX, WORD, forms, real, sign, until  # noqa: F401
from labcli import attackpage, attackset, cli, emergency, public, waf

pytestmark = real
OTHER = "203.0.113.8"
CHECK = attackpage.CHECK
PAGE = {"Accept": "text/html"}
ANSWER = emergency.answer  # before conftest.py replaces it


def go(*argv):
    return cli.HANDLERS["public"](cli.build_parser().parse_args(["public", "attack", *argv]))


def solve(b, name, ip=IP, spoil=False, **h):
    q = b.ask(name, CHECK, CF_Connecting_IP=ip, **h).json
    n = 0
    while int.from_bytes(hashlib.sha256(f"{q['c']}:{n}".encode()).digest()[:4], "big") >> (32 - q["b"]):
        n += 1
    while spoil and not int.from_bytes(hashlib.sha256(f"{q['c']}:{n}".encode()).digest()[:4], "big") >> (32 - q["b"]):
        n += 1
    return q["c"], n


def send(b, name, c, n, ip=IP, **h):
    """(status, the cookie that lets somebody in)."""
    r = b.ask(name, CHECK, "POST", json.dumps({"c": c, "n": n}), CF_Connecting_IP=ip, **h)
    got = [v.split(";")[0] for k, v in r.head if k == "set-cookie"]
    return r.status, next((x for x in got if x.startswith("mp_pass=")), "")


def passed(b, name, ip=IP, **h):
    code, cookie = send(b, name, *solve(b, name, ip, **h), ip, **h)
    assert code == 200 and cookie
    return cookie


def held(r):
    return r.status == 503 and r.get("X-MacPanel-Check") == "1"


def edit(name, old, new):
    """Another line in the configuration of a site, and the block that follows from it."""
    f = public.SITES / f"{name}.conf"
    text = f.read_text()
    assert old in text
    f.write_text(text.replace(old, new))


def log_of(b):
    return [json.loads(x) for x in b.log.read_text().splitlines()] if b.log.exists() else []


@pytest.fixture(params=["app", "statis", "php"])
def three(request, forms):
    """The same site in the three modes, under attack. What it answers after the check is in want."""
    if request.param == "php":
        forms.php()
    forms.add_all(request.param, own="add_header Content-Security-Policy \"default-src 'self'\" always;")
    forms.start()
    for m in MODES:
        go("on", f"{request.param}-{m}")
    forms.names = [f"{request.param}-{m}" for m in MODES]
    return forms


def test_everybody_is_checked_first_and_then_gets_the_site(three):
    for name in three.names:
        r = three.ask(name, "/", **PAGE, Accept_Language="id")
        text = r.body.decode()
        assert held(r) and "Memeriksa browser Anda" in text and "<dt>Kode</dt><dd>503</dd>" in text and name.split("-")[1] in MODES
        assert r.get("Cache-Control") == "no-store" and r.get("Retry-After") and r.get("Content-Type") == "text/html; charset=utf-8"
        assert [v for k, v in r.head if k == "content-security-policy"] == [attackpage.POLICY], "the policy of the site would stop the script"
        assert "Checking your browser" in three.ask(name, "/", **PAGE).body.decode()
        short = three.ask(name, "/", Accept="*/*")
        assert held(short) and len(short.body) < 200 and short.body.startswith(b"503\n")
        assert held(three.ask(name, "/simpan?a=1", "POST", b"a=" + b"x" * 200_000)) and held(three.ask(name, "/", "HEAD"))
        cookie = passed(three, name)
        r = three.ask(name, "/", Cookie=cookie, **PAGE)
        assert r.status == 200 and r.get("X-MacPanel-Check") is None and r.get("Content-Security-Policy") == "default-src 'self'", name
        want = 405 if name.startswith("statis") else 200
        assert three.ask(name, "/simpan" if want == 200 else "/", "POST", b"a=1", Cookie=cookie).status == want
    until(lambda: {x.m for x in three.inspector.saw} >= {"GET", "POST"})  # the copies of `log` come a moment later
    assert all("mp_pass=" in x.head.get("cookie", "") for x in three.inspector.saw), "nobody looks at the forms of somebody who was not checked"


def test_a_pass_is_for_one_visitor_one_site_and_its_time(three):
    now = int(time.time())
    for name in three.names:
        cookie = passed(three, name)
        value, end = cookie[len("mp_pass=") :].split(",")
        assert held(three.ask(name, "/", Cookie=cookie, CF_Connecting_IP=OTHER)), "another address"
        assert held(three.ask(name, "/", Cookie=f"mp_pass={value},{int(end) + 9999}")) and held(three.ask(name, "/", Cookie=f"mp_pass={value},{now - 5}"))
        key = public.pass_sites()[name]["key"]
        assert held(three.ask(name, "/", Cookie=f"mp_pass={sign(key, name, IP, now - 5)}")), "signed, and over"
        assert three.ask(name, "/", Cookie=f"mp_pass={sign(key, name, IP, now + 60)}").status == 200
        assert held(three.ask(name, "/", Cookie=f"mp_pass={sign(key, 'lain', IP, now + 60)}")) and held(three.ask(name, "/", Cookie=f"mp_pass={sign('', name, IP, now + 60)}"))
        for junk in ("mp_pass=", "mp_pass=,", "mp_pass=1", f"mp_pass=,{now + 99}", "mp_seen=1", f"mp_pass={'a' * 3000},{now + 99}"):
            assert held(three.ask(name, "/", Cookie=junk)), junk
    a, b = three.names[:2]
    assert held(three.ask(b, "/", Cookie=passed(three, a))), "another site"


def test_a_question_is_answered_by_whoever_got_it(three):
    for name in three.names:
        c, n = solve(three, name)
        assert send(three, name, c, n, OTHER)[0] == 403 and send(three, name, c, n)[0] == 200
        c, n = solve(three, name, spoil=True)
        assert send(three, name, c, n) == (403, "")
        at, mac = c.split(".")
        assert send(three, name, f"{int(at) + 50}.{mac}", n)[0] == 403
        assert three.ask(name, CHECK, "POST", b"x" * 300).status == 403 and three.ask(name, CHECK, "POST", b"x" * 3000).status == 413
    first = next(x for x in three.inspector.heads if x["x-mp-ip"] == IP)  # before it came the question of `attack on` itself
    assert first["x-mp-https"] == "1" and first["x-mp-site"] == three.names[0]
    three.ask(three.names[0], CHECK, Cookie="sesi=rahasia", Authorization="Basic eDp5", X_Mp_Site="lain", X_Mp_Ip=OTHER)
    last = three.inspector.heads[-1]
    assert "cookie" not in last and "authorization" not in last and last["x-mp-site"] == three.names[0] and last["x-mp-ip"] == IP


def test_excluded_addresses_pass_and_nothing_that_looks_like_one(three):
    for name in three.names:
        go("free", name, "--set", "/api/, /hook/git%20hub,/api")
        site = lambda path, *a, **h: three.ask(name, path, *a, **h)
        for path in ("/api", "/api/", "/api/x?b=1", "//api//x", "/%61pi/x", "/hook/git%20hub", "/lain/../api/x"):
            assert not held(site(path)), path
        assert not held(site("/api/x", "POST", b"a=1"))
        for path in (
            "/apix",
            "/api.json",
            "/API/x",
            "/x/api/",
            "/api/../rahasia",
            "/api/%2e%2e/rahasia",
            "/api/..%2frahasia",
            "//rahasia?/api/",
            "/rahasia?x=/api/",
            "/rahasia#/api/",
            "/hook",
            "/hook/git",
        ):
            assert held(site(path)), path
        for path in ("/api/..%5crahasia", "/api/%252e%252e/rahasia", "/api/..;/rahasia", "/api%0a", "/api/x%0a/../../rahasia", "/index.php/api/x"):
            assert held(site(path)) or site(path).status == 400, f"an app can read it in another way than nginx: {path}"


def test_the_guard_maintenance_and_https_come_before_it_and_the_password_after(forms):
    forms.add_all("app")
    public.AUTH_DIR.mkdir(parents=True)
    s = waf.load()
    for m in MODES:
        public.auth_file(f"app-{m}").write_text("tim:{PLAIN}sandi\n")
        s["public"][f"app-{m}"] = {"https": True, "auth": True}
        s["sites"][f"app-{m}"] = {"mode": "block", "rate": 0, "login": False}
    s["ips"] = [{"ip": OTHER, "act": "deny", "sites": [], "note": "", "at": 0}]
    assert waf.apply(s) == "" and public.sync()
    forms.start()
    basic = {"Authorization": "Basic dGltOnNhbmRp"}
    for m in MODES:
        name = f"app-{m}"
        assert forms.ask(name, "/").status == 401
        go("on", name)
        assert held(forms.ask(name, "/")) and held(forms.ask(name, "/", **basic)), "a stranger cannot try passwords"
        assert forms.ask(name, "/", CF_Connecting_IP=OTHER).status == 403 and forms.ask(name, CHECK, CF_Connecting_IP=OTHER).status == 403
        assert forms.ask(name, "/", User_Agent="sqlmap").status == 403, "what the rules refuse stays refused"
        r = forms.ask(name, "/a?b=1", X_Forwarded_Proto="http")
        assert (r.status, r.get("Location")) == (307, "https://toko.contoh.com/a?b=1") and forms.ask(name, CHECK, X_Forwarded_Proto="http").status == 307
        assert forms.ask(name, "/", "TRACE").status == 405
        cookie = passed(forms, name)
        assert forms.ask(name, "/", Cookie=cookie).status == 401 and forms.ask(name, "/", Cookie=cookie, **basic).status == 200
    assert not [x for x in forms.inspector.saw if "authorization" not in x.head]


def test_maintenance_wins_also_with_a_page_of_the_site_itself(forms, monkeypatch):
    forms.add_all("statis")
    forms.add("sendiri", "statis", "off", own="error_page 503 /tutup.html;")
    forms.add("nakal", "statis", "off", own="error_page 405 404 /sub/index.html;")
    (forms.www / "tutup.html").write_text("TUTUP DULU")
    forms.start(app=False)
    names = [f"statis-{m}" for m in MODES]
    for name in (*names, "sendiri", "nakal"):
        go("on", name)
    for path, method in (("/", "TRACE"), ("/tidak-ada", "GET")):
        r = forms.ask("nakal", path, method)
        assert r.status != 200 and b"sub" not in r.body, "a page for errors is no way around the check"
    assert all(ANSWER(forms.ports[n]) == 0 for n in names), "the check is no maintenance"
    s = waf.load()
    s["urgent"] = {"level": "maint", "at": int(time.time())}
    assert waf.apply(s) == ""
    for name in names:
        r = forms.ask(name, "/", **PAGE, Accept_Language="id")
        assert r.status == 503 and not held(r) and "dalam perawatan" in r.body.decode() and ANSWER(forms.ports[name]) == 503
    r = forms.ask("sendiri", "/", **PAGE)
    assert (r.status, r.body) == (503, b"TUTUP DULU")
    monkeypatch.setattr(emergency, "answer", ANSWER)
    monkeypatch.setattr(emergency, "SHOWN_S", 0.2)
    assert emergency.still_shown() == []
    s = waf.load()
    s["urgent"] = {"level": "", "at": 0}
    assert waf.apply(s) == "" and emergency.still_shown() == sorted([*names, "sendiri", "nakal"]), "nginx that keeps its old configuration is found out"
    assert held(forms.ask(names[0], "/"))


def test_without_https_the_cookie_is_one_for_http(forms):
    forms.add("toko")
    s = waf.load()
    s["public"]["toko"] = {"https": False, "auth": False}
    assert waf.apply(s) == "" and public.sync()
    forms.start()
    go("on", "toko")
    for h, safe in (
        ({"X_Forwarded_Proto": "http"}, False),
        ({"X_Forwarded_Proto": "https"}, True),
        ({"X_Forwarded_Proto": None, "CF_Visitor": '{"scheme":"https"}'}, True),
        ({"X_Forwarded_Proto": None}, False),
    ):
        c, n = solve(forms, "toko", **h)
        r = forms.ask("toko", CHECK, "POST", json.dumps({"c": c, "n": n}), **h)
        assert r.status == 200 and ["Secure" in v for k, v in r.head if k == "set-cookie"] == [safe] * 2, h


def test_a_websocket_needs_the_pass_too(forms):
    forms.add_all("app")
    forms.start()
    head = "GET /ws HTTP/1.1\r\nHost: toko\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nSec-WebSocket-Version: 13\r\nX-Forwarded-Proto: https\r\n"
    for m in MODES:
        name = f"app-{m}"
        go("on", name)
        cookie = passed(forms, name)
        for who, good in (("", False), (f"CF-Connecting-IP: {OTHER}\r\nCookie: {cookie}\r\n", False), (f"CF-Connecting-IP: {IP}\r\nCookie: a=b; {cookie}\r\n", True)):
            with socket.create_connection(("127.0.0.1", forms.ports[name]), 5) as c:
                c.sendall(f"{head}{who}\r\n".encode())
                a = c.recv(4000)
                assert (b"101 Switching" in a) == good and (b" 503 " in a) != good, (m, who)
                if good:
                    c.sendall(b"halo")
                    assert c.recv(100) == b"gema:halo", m


def test_it_ends_by_itself_and_what_is_left_is_cleared_later(forms, monkeypatch, capsys):
    forms.add_all("app")
    forms.start()
    plain = {m: public.conf_path(f"app-{m}").read_text() for m in MODES}
    monkeypatch.setitem(attackset.LENGTHS, "1h", 3)
    for m in MODES:
        go("on", f"app-{m}")
        assert held(forms.ask(f"app-{m}", "/"))
    blocks = {m: public.conf_path(f"app-{m}").read_text() for m in MODES}
    until(lambda: all(forms.ask(f"app-{m}", "/").status == 200 for m in MODES), 8)
    for m in MODES:
        assert forms.ask(f"app-{m}", "/").status == 200 and forms.ask(f"app-{m}", CHECK).status == 404
    assert blocks == {m: public.conf_path(f"app-{m}").read_text() for m in MODES}, "nobody but nginx did that"
    go("_tidy")
    assert "berakhir di app-block, app-log, app-off" in capsys.readouterr().out and public.attacks() == {} and forms.inspector.gates == {}
    # formkit.py gives a copy more time than nginx does
    assert {m: t.replace("_timeout 10s;", "_timeout 200ms;") for m, t in plain.items()} == {m: public.conf_path(f"app-{m}").read_text() for m in MODES}, "the block of before"
    assert forms.ask("app-log", "/").status == 200


def rate(b, name, n, path="/", **h):
    """The answers to so many requests in a row, and how many seconds they took."""
    t = time.perf_counter()
    got = [b.ask(name, path, **h).status for _ in range(n)]
    return got, time.perf_counter() - t


def within(got, secs, kind, good=200):
    """The burst, one more, and what came back into the bucket meanwhile. On a slow machine more get through."""
    a_second, burst = attackset.ZONES[kind]
    assert set(got) <= {good, 429} and burst + 1 <= got.count(good) <= burst + 2 + a_second * secs, (kind, got.count(good), secs)


def test_every_visitor_is_slowed_down(forms):
    forms.add_all("app")
    forms.start()
    for m in MODES:
        name = f"app-{m}"
        go("free", name, "--set", "/api")
        go("on", name)
        cookie = passed(forms, name)
        within(*rate(forms, name, 160, Cookie=cookie), "pass")
        within(*rate(forms, name, 40, "/api/x"), "free")
        assert forms.ask(name, "/api/x", CF_Connecting_IP=OTHER).status == 200, "for each visitor"
        got, secs = rate(forms, name, 40, CHECK, CF_Connecting_IP=OTHER)
        within(got, secs, "ask")
        assert rate(forms, name, 60)[0] == [503] * 60, "the check itself costs nothing, so nobody waits for it"
    assert "limiting requests" not in "".join(x for x in forms.err.read_text().splitlines() if "[error]" in x or "[warn]" in x)


def test_a_page_with_limits_of_its_own_has_these_too(forms):
    (forms.dir / "nginx.conf").write_text((forms.dir / "nginx.conf").read_text().replace("http {", "http {\n  limit_req_zone $server_name zone=milik:1m rate=500r/s;"))
    serve = "    location / { limit_req zone=milik burst=500 nodelay; proxy_pass http://127.0.0.1:%(app)d; }\n}\n"
    for m in MODES:
        forms.add(f"app-{m}", mode=m, serve=serve)
    forms.start()
    for m in MODES:
        go("on", f"app-{m}")
        within(*rate(forms, f"app-{m}", 160, Cookie=passed(forms, f"app-{m}")), "pass")


def test_without_the_program_only_the_limits_are_left(forms, capsys):
    forms.add_all("app")
    forms.start()
    forms.why = "programnya tidak berjalan"
    for m in MODES:
        go("on", f"app-{m}")
        out = capsys.readouterr().out
        assert f"OK: mode Sedang diserang menyala di app-{m}" in out and "PERINGATAN: halaman pemeriksa belum bisa dipasang, jadi hanya pembatas laju yang bekerja: programnya tidak berjalan" in out
    for m in MODES:
        assert forms.ask(f"app-{m}", CHECK).status == 404
        within(*rate(forms, f"app-{m}", 70), "down")
    assert waf.load()["attack"]["down"] > 0


def test_a_flood_does_not_fill_the_disk(forms):
    forms.add("toko", mode="log", own="access_log %(d)s/%(name)s.log;")
    forms.start()
    go("on", "toko")
    files = [forms.log, forms.dir / "toko.log", forms.err]
    size = lambda: sum(f.stat().st_size for f in files if f.exists())
    before = size()

    def flood(ip, proto="https", cookie="a=b", path=f"/{'a' * 300}"):
        """50,000 requests over 100 connections: {status: how many}."""
        one = f"GET {path} HTTP/1.1\r\nHost: toko.contoh.com\r\nUser-Agent: {'b' * 2000}\r\nCF-Connecting-IP: {ip}\r\nX-Forwarded-Proto: {proto}\r\nCookie: {cookie}\r\n"
        text = f"{one}\r\n".encode() * 499 + f"{one}Connection: close\r\n\r\n".encode()
        codes = Counter()
        for _ in range(100):
            with socket.create_connection(("127.0.0.1", forms.ports["toko"]), 20) as c:
                t = threading.Thread(target=c.sendall, args=(text,))  # both ways at once, or each side waits for the other to read
                t.start()
                got = b"".join(iter(lambda: c.recv(1 << 20), b""))
                t.join()
            codes.update(map(int, re.findall(rb"HTTP/1\.1 (\d+) ", got)))
        return codes

    codes = flood("198.51.100.1")
    assert codes == {503: 50_000}
    time.sleep(0.3)
    grown = size() - before
    rows = [x for x in log_of(forms) if x["v"] == "check"]
    assert 700 < len(rows) < 1300 and grown < 2_000_000, (len(rows), grown)
    assert not (forms.dir / "toko.log").exists() or not (forms.dir / "toko.log").read_text(), "the log of the site has visits only"
    assert all((x["h"], x["s"], x["p"], x["q"], x["r"], len(x["a"])) == ("toko.public.invalid", 503, 0, 0, "", attackset.LONGEST) for x in rows)
    forms.log.write_text("")
    lines = lambda: [f.read_text().count("\n") for f in files[:2]]

    def sampled(was, more=0):
        time.sleep(0.3)
        assert all(700 < b - a < 1300 + more for a, b in zip(was, lines())), (was, lines())
        return lines()

    was = lines()
    assert flood("198.51.100.2", "http") == {307: 50_000}
    was = sampled(was)
    cookie = passed(forms, "toko", "198.51.100.3")
    t = time.monotonic()
    codes = flood("198.51.100.3", cookie=cookie)
    assert codes[429] > 30_000
    was = sampled(was, 120 + 20 * (time.monotonic() - t))  # the visits that got through are told one by one
    assert flood("198.51.100.4", path=CHECK)[429] > 30_000
    time.sleep(0.3)
    assert lines()[0] - was[0] < 1300
    # formkit.py asks for `info`; nginx.conf of MacPanel does not, and has `error`
    assert set(re.findall(r"^\S+ \S+ \[(\w+)\]", forms.err.read_text(), re.M)) <= {"info", "notice"}


def test_a_line_about_the_check_has_what_the_others_have(forms):
    forms.add("toko")
    forms.start()
    forms.ask("toko", "/")
    go("on", "toko")
    until(lambda: [forms.ask("toko", "/rahasia?token=abc") for _ in range(50)] and any(x["v"] == "check" for x in log_of(forms)), 20)
    rows = log_of(forms)
    a, b = rows[0], next(x for x in rows if x["v"] == "check")
    assert list(a) == list(b) and {k: type(v) for k, v in a.items()} == {k: type(v) for k, v in b.items()} and b["u"] == "/rahasia?token=***" and len(b["i"]) == 8


def test_signed_links_of_the_site_itself_stay_closed(forms, capsys):
    """One request has one $secure_link. A visitor who passed the check must not open the files that the site gives out with a signed link."""
    own = 'location /unduh { secure_link $arg_t; secure_link_md5 "rahasia-situs"; if ($secure_link = "") { return 403; } return 200 "berkas"; }'
    forms.add_all("app", own=own)
    forms.start()
    for m in MODES:
        name = f"app-{m}"
        assert forms.ask(name, "/unduh").status == 403
        go("on", name)
        warned = f"PERINGATAN: {name} memakai tautan bertanda sendiri (secure_link)" in capsys.readouterr().out
        assert warned == (m != "block") and held(forms.ask(name, "/")) != warned
        cookie = passed(forms, name) if not warned else ""
        assert forms.ask(name, "/unduh", Cookie=cookie).status == 403, m
    within(*rate(forms, "app-off", 70), "down")
    assert cli.HANDLERS["waf"](cli.build_parser().parse_args(["waf", "body", "set", "app-off", "block"])) in (None, 0)
    until(lambda: held(forms.ask("app-off", "/")))  # as the warning says, and without turning it on again


def test_rules_of_the_site_about_addresses_do_not_reach_the_check(forms):
    forms.add_all("app", own="rewrite ^/(?!dalam)(.*)$ /dalam/$1 last; proxy_cookie_path / /lain; proxy_hide_header Set-Cookie; proxy_cookie_flags ~ httponly;")
    forms.start()
    for m in MODES:
        go("on", f"app-{m}")
        c, n = solve(forms, f"app-{m}")
        r = forms.ask(f"app-{m}", CHECK, "POST", json.dumps({"c": c, "n": n}))
        cookies = [v for k, v in r.head if k == "set-cookie"]
        assert r.status == 200 and len(cookies) == 2 and all("Path=/;" in x for x in cookies) and "HttpOnly" not in cookies[1], cookies
        r = forms.ask(f"app-{m}", "/x", Cookie=cookies[0].split(";")[0])
        assert r.status == 200 and r.json["u"] in ("/x", "/dalam/x"), "and they hold for everything else"


def test_a_new_key_each_time(forms):
    forms.add("toko")
    forms.start()
    go("on", "toko")
    cookie = passed(forms, "toko")
    first = public.pass_sites()["toko"]
    go("on", "toko", "--for", "manual")
    second = public.pass_sites()["toko"]
    assert second["key"] != first["key"] and second["since"] > first["since"] and held(forms.ask("toko", "/", Cookie=cookie))
    cookie = passed(forms, "toko")
    s = waf.load()
    s["sites"]["toko"] = {"mode": "block", "rate": 5, "login": False}
    assert waf.apply(s) == "" and public.sync() == {} and forms.ask("toko", "/", Cookie=cookie).status == 200, "another change leaves the passes alone"
    assert re.fullmatch(r"[0-9a-f]{64}", second["key"])
    f = public.attack_file()
    assert second["key"] in f.read_text() and f.stat().st_mode & 0o777 == 0o600 and second["key"] not in public.conf_path("toko").read_text()


def test_the_forms_are_looked_at_after_the_check(forms):
    forms.add_all("app")
    forms.start()
    for m in MODES:
        go("on", f"app-{m}")
        cookie = passed(forms, f"app-{m}")
        r = forms.ask(f"app-{m}", "/x", "POST", b"isi=" + WORD, Cookie=cookie)
        assert r.status == (403 if m == "block" else 200)
    assert [x.n for x in forms.inspector.of("app-log", n=1)] == [4 + len(WORD)] and not forms.inspector.of("app-off")


def test_the_longest_names_and_the_longest_list(forms):
    name = "s" + "a-" * 19 + "b"
    assert len(name) == 40
    forms.add(name)
    forms.start()
    pages = [f"/{i:02d}" + "é(%24)[x]+~" + "a" * 180 for i in range(attackset.MAX_FREE)]
    go("free", name, "--set", ",".join(pages))
    go("on", name, "--for", "24h")
    assert held(forms.ask(name, "/")) and forms.ask(name, "/", Cookie=passed(forms, name)).status == 200
    for p in (pages[0], pages[-1]):
        assert forms.ask(name, quote(p, safe="/%()[]+~") + "/x").status == 200 and held(forms.ask(name, quote(p, safe="/%()[]+~") + "x"))


def test_a_version_that_does_not_know_it_can_take_over(forms):
    """1.16.1 writes its own files in guard/, and nothing in public/ but the blocks. nginx has to take what stays behind."""
    forms.add_all("app")
    forms.start()
    for m in MODES:
        go("on", f"app-{m}")
    s = waf.load()
    del s["attack"]
    (waf.DIR / "http.conf").write_text(waf.http_conf(s))
    assert forms.reload() == "" and held(forms.ask("app-log", "/"))
    for m in MODES:
        public.conf_path(f"app-{m}").write_text(public.build_conf(f"app-{m}", forms.ports[f"app-{m}"], (public.SITES / f"app-{m}.conf").read_text(), hold={}))
    assert forms.reload() == "" and forms.ask("app-log", "/").status == 200


def test_the_lan_side_never_sees_it(forms):
    forms.add("toko", mode="log")
    forms.ports["toko.lab"] = port = forms.ports["toko"] + 1
    (forms.dir / "sites/lab.conf").write_text(f"server {{ listen 127.0.0.1:{port}; server_name toko.lab; {public.GUARD_SERVER} location / {{ proxy_pass http://127.0.0.1:{forms.app}; }} }}\n")
    forms.start()
    go("on", "toko")
    assert held(forms.ask("toko", "/")) and forms.ask("toko.lab", "/").status == 200 and forms.ask("toko.lab", CHECK).status == 200, "the app gets what is no address of MacPanel there"


def test_nginx_has_nothing_to_warn_about(forms):
    forms.add_all("app")
    forms.start()
    for m in MODES:
        go("on", f"app-{m}")
    r = subprocess.run([NGINX, "-t", "-c", str(forms.dir / "nginx.conf")], capture_output=True, text=True)
    assert r.returncode == 0 and "[warn]" not in r.stderr, r.stderr
    forms.ask("app-off", "/", **PAGE)
    assert "uninitialized" not in forms.err.read_text()
