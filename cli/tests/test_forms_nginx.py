# ruff: noqa: F811 - the fixture of formkit.py
"""`macpanel waf body` at a real nginx: a public site has to answer the same whether forms are not looked at, only noted, or refused (formkit.py)."""

import hashlib
import json
import os
import re
import socket
import time

import pytest
from formkit import IP, MODES, WORD, forms, real  # noqa: F401
from labcli import formset, public, waf

pytestmark = real
LIMIT = formset.LIMIT


# Different for every request, or a matter of the connection between nginx and the app.
OF_ITS_OWN = ("REMOTE_PORT", "SERVER_PORT", "REQUEST_TIME", "REQUEST_TIME_FLOAT", "HTTP_CONNECTION")


def plain(name, r):
    """An answer without the name of the site and the number of the request."""
    text = re.sub(rb"(Request: |<dt>(?:Request number|Nomor permintaan)</dt><dd>)[0-9a-f]{8}", rb"\1_", r.body.replace(name.encode(), b"_"))
    if text.startswith(b"{") and "server" in (d := json.loads(text)):
        text = {**d, "server": {k: v for k, v in d["server"].items() if k not in OF_ITS_OWN}}
    return r.status, [h for h in r.head if h[0] != "content-length" or type(text) is bytes], text


def same(b, kind, path="/", *a, **kw):
    """Ask the site in all three modes; returns the answers, which have to be the same."""
    got = [b.ask(f"{kind}-{m}", path, *a, **kw) for m in MODES]
    first, *others = [plain(f"{kind}-{m}", r) for m, r in zip(MODES, got)]
    for m, o in zip(MODES[1:], others):
        assert first == o, (m, path)
    return got


def test_an_app_answers_the_same_in_every_mode(forms):
    forms.add_all("app")
    forms.start()
    for method in ("GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"):
        b = None if method in ("GET", "OPTIONS") else os.urandom(100_000)
        r = same(forms, "app", "/x%2Fy;a//b?b=1&c=%zz&d=a+b", method, b)[0]
        assert (r.status, r.json["m"], r.json["h"], r.json["u"]) == (200, method, hashlib.sha256(b or b"").hexdigest(), "/x%2Fy;a//b?b=1&c=%zz&d=a+b")
    assert same(forms, "app", "/x", "HEAD")[0].body == b""
    assert same(forms, "app", "/alih")[0].get("Location") == "/tujuan"
    assert same(forms, "app", "/galat")[0].body == b"galat dari aplikasi", "an error of the app stays its own"
    assert same(forms, "app", "/x", "TRACE")[0].status == 405
    assert same(forms, "app", "/.env")[0].status == 404 and same(forms, "app", "/.git/config")[0].status == 404


def test_the_app_gets_the_same_request(forms):
    """Also without the headers that nginx uses between its blocks, and with none that a visitor made up."""
    forms.add_all("app")
    forms.start()
    head = dict(same(forms, "app", "/x", "POST", b"a=1", Cookie="a=b", X_Forwarded_For="198.51.100.1", CF_IPCountry="ID")[2].json["head"])
    assert head["host"] == "toko.contoh.com" and head["x-real-ip"] == IP and head["x-forwarded-for"] == f"198.51.100.1, {IP}" and head["x-forwarded-proto"] == "https"
    assert not [k for k in head if k.startswith("x-mp-")]
    r = forms.ask("app-block", "/x", X_Mp_Key="a", X_Mp_Id="0" * 32, X_Mp_Site="lain", X_Mp_Ip="198.51.100.9")
    assert "x-mp-key" not in dict(r.json["head"]) and "x-mp-id" not in dict(r.json["head"])
    saw = forms.inspector.of("app-block")[-1].head
    assert saw["x-mp-ip"] == IP and saw["x-mp-id"] != "0" * 32 and not forms.inspector.of("lain")


def test_php_answers_the_same_in_every_mode(forms):
    forms.php()
    forms.add_all("php")
    forms.start()
    r = same(forms, "php", "/tulisan/simpan?a=1", "POST", b"judul=satu&isi=dua", Content_Type="application/x-www-form-urlencoded", Cookie="sesi=1")[2]
    assert r.json["post"] == {"judul": "satu", "isi": "dua"} and r.json["server"]["REMOTE_ADDR"] == IP and r.json["server"]["SERVER_NAME"] == "php-block.public.invalid"
    assert not [k for k in r.json["server"] if k.startswith("HTTP_X_MP")]
    b = os.urandom(300_000)
    assert same(forms, "php", "/unggah", "PUT", b)[2].json["h"] == hashlib.sha256(b).hexdigest()
    assert same(forms, "php", "/index.php?alih=1")[0].status == 302 and same(forms, "php", "/x?kode=404")[0].status == 404
    assert same(forms, "php", "/a.css")[0].body.startswith(b"a{}") and same(forms, "php", "/lain.php")[0].status == 404
    assert same(forms, "php", "/", "HEAD")[0].status == 200


def test_files_are_sent_the_same_in_every_mode(forms):
    forms.add_all("statis")
    forms.start(app=False)
    r = same(forms, "statis", "/")[0]
    assert r.status == 200 and b"depan" in r.body
    assert same(forms, "statis", "/", If_None_Match=r.get("ETag"))[0].status == 304
    r = same(forms, "statis", "/biner.dat", Range="bytes=100-199")[2]
    assert r.status == 206 and r.body == (bytes(range(256)) * 400)[100:200] and r.get("Content-Range") == "bytes 100-199/102400"
    assert same(forms, "statis", "/biner.dat", Range="bytes=999999-")[0].status == 416
    assert same(forms, "statis", "/tidak-ada")[0].status == 404 and same(forms, "statis", "/.env")[0].status == 404
    assert same(forms, "statis", "/", "POST", b"a=1")[0].status == 405


def test_what_is_refused_never_reaches_the_app(forms):
    forms.add_all("app")
    forms.start()
    r = forms.ask("app-block", "/simpan", "POST", b"isi=" + WORD, Accept="text/html")
    assert r.status == 403 and "Anda tidak bisa membuka halaman ini" in forms.ask("app-block", "/simpan", "POST", b"isi=" + WORD, Accept="text/html", Accept_Language="id").body.decode()
    waf_page = forms.ask("app-off", "/x?a=1", "POST", User_Agent="sqlmap", Accept="text/html")
    assert waf_page.status == 200, "the rules about addresses only note until the owner chooses"
    [n] = [x for x in forms.lines("app-block") if x["i"] in r.body.decode()]
    assert n["s"] == 403 and forms.inspector.of("app-block")[0].head["x-mp-id"].startswith(n["i"]), "one number: on the page, in the log, and in what was found"
    for m in ("off", "log"):
        assert forms.ask(f"app-{m}", "/simpan", "POST", b"isi=" + WORD).json["n"] == 4 + len(WORD)
    assert [(x.kind, x.n) for x in forms.inspector.of("app-log", n=1)] == [("log", 4 + len(WORD))] and not forms.inspector.of("app-off")


def test_the_page_is_the_one_of_the_waf(forms):
    forms.add("toko", mode="block")
    s = waf.load()
    s["sites"]["toko"] = {"mode": "block", "rate": 0, "login": False}
    assert waf.apply(s) == ""
    forms.start()
    a = forms.ask("toko", "/x", "POST", WORD, Accept="text/html").body.decode()
    b = forms.ask("toko", "/x", User_Agent="sqlmap", Accept="text/html").body.decode()
    [one], [two] = ([x["i"] for x in forms.lines("toko") if x["i"] in page] for page in (a, b))
    cut = lambda s, n: s.replace(n, "NOMOR")
    assert cut(a, one) == cut(b, two) and "NOMOR" in cut(a, one)


def test_the_copy_is_whole_and_only_of_what_is_small_enough(forms):
    forms.add("toko", mode="log")
    forms.start()
    for m in ("GET", "POST", "PUT", "PATCH", "DELETE"):
        b = None if m == "GET" else os.urandom(90_000)
        forms.inspector.saw.clear()
        assert forms.ask("toko", "/x%2Fy?b=1&c=%zz", m, b).status == 200
        [x] = forms.inspector.of(n=1)
        assert (x.kind, x.m, x.u, x.h, x.big) == ("log", m, "/x%2Fy?b=1&c=%zz", hashlib.sha256(b or b"").hexdigest(), False)
        assert x.head["x-mp-ip"] == IP and x.head["x-mp-site"] == "toko" and x.head["host"] == "toko.contoh.com"
    assert x.head["x-mp-id"][:8] in [n["i"] for n in forms.lines("toko")]


@pytest.mark.parametrize("mode", ["log", "block"])
def test_too_large_passes_and_is_noted(forms, mode):
    forms.add("toko", mode=mode)
    forms.start()
    for n in (LIMIT, LIMIT + 1):
        forms.inspector.saw.clear()
        assert forms.ask("toko", "/x", "POST", b"a" * n).json["n"] == n
        assert [(x.kind, x.n, x.big) for x in forms.inspector.of(n=1)] == ([("log" if mode == "log" else "ask", n, False)] if n == LIMIT else [("log", 0, True)])
    # Zeros in front do not make a small request look large.
    with socket.create_connection(("127.0.0.1", forms.ports["toko"]), 5) as c:
        c.sendall(b"POST /x HTTP/1.1\r\nHost: toko\r\nConnection: close\r\nContent-Length: 0000000009\r\n\r\n" + WORD)
        assert (b" 403 " if mode == "block" else b" 200 ") in c.recv(200)


def test_a_long_head_fits(forms):
    """Both ways: large cookies of the visitor, and an app that sends many. nginx.conf and the site have the same limits for all three."""
    forms.add_all("app", own="proxy_buffer_size 64k; proxy_buffers 4 64k;")
    forms.start()
    assert len(same(forms, "app", "/kue")[2].get("X-Panjang")) == 20000
    cookies = {f"X_K{i}": "k" * 7000 for i in range(4)}
    assert same(forms, "app", "/x", **cookies)[2].status == 200


def test_uploads(forms):
    """The limit of the site holds, not that of nginx, and an upload arrives whole."""
    forms.add_all("app", own="client_max_body_size 30m;")
    forms.start()
    b = os.urandom(20 << 20)
    want = hashlib.sha256(b).hexdigest()
    assert [r.json["h"] for r in same(forms, "app", "/unggah", "POST", b)] == [want] * 3
    parts = lambda: iter([b"satu", b"dua" * 9000, os.urandom(0) or b"x"])
    r = [forms.ask(f"app-{m}", "/x", "POST", parts(), chunked=True) for m in MODES]
    assert {x.json["h"] for x in r} == {hashlib.sha256(b"satu" + b"dua" * 9000 + b"x").hexdigest()}
    large = [forms.ask(f"app-{m}", "/x", "POST", iter([b"a" * 65536] * 40), chunked=True) for m in MODES]
    assert {x.json["n"] for x in large} == {65536 * 40}


def too_much(b, name, size):
    """The answer to a request that only says how much it would send."""
    with socket.create_connection(("127.0.0.1", b.ports[name]), 5) as c:
        c.sendall(f"POST /x HTTP/1.1\r\nHost: toko.contoh.com\r\nAccept: text/html\r\nCF-Connecting-IP: {IP}\r\nContent-Length: {size}\r\n\r\n".encode())
        c.settimeout(5)
        b.asked[name] += 1
        return c.recv(100).split(b"\r\n")[0]


def test_the_upload_limit_of_the_site_holds(forms):
    forms.add_all("app", own="client_max_body_size 2m;")
    forms.start()
    assert [too_much(forms, f"app-{m}", (2 << 20) + 1) for m in MODES] == [b"HTTP/1.1 413 Request Entity Too Large"] * 3
    assert {forms.ask(f"app-{m}", "/x", "POST", b"a" * (2 << 20)).json["n"] for m in MODES} == {2 << 20}
    assert {len(forms.lines(f"app-{m}")) for m in MODES} == {2}


def test_a_page_with_a_wider_limit_keeps_it(forms):
    serve = "    location /unggah { client_max_body_size 5m; proxy_pass http://127.0.0.1:%(app)d; }\n    location / { client_max_body_size 1m; proxy_pass http://127.0.0.1:%(app)d; }\n}\n"
    forms.add_all("app", serve=serve)
    forms.start()
    b = b"a" * (4 << 20)
    assert {forms.ask(f"app-{m}", "/unggah", "POST", b).json["n"] for m in MODES} == {4 << 20}
    assert [too_much(forms, f"app-{m}", 4 << 20) for m in MODES] == [b"HTTP/1.1 413 Request Entity Too Large"] * 3


def test_the_timeouts_of_the_site_hold(forms):
    """Not those for the question: a page that needs three seconds still comes, and a site that waits one second still gives up after one."""
    forms.add_all("app")
    forms.start()
    assert same(forms, "app", "/lambat")[2].body == b"akhirnya"
    serve = "    location / { proxy_read_timeout 1s; proxy_pass http://127.0.0.1:%(app)d; }\n}\n"
    for m in MODES:
        forms.add(f"app-{m}", mode=m, serve=serve)
    assert forms.reload() == ""
    for m in MODES:
        r = forms.ask(f"app-{m}", "/lambat", Accept="text/html", Accept_Language="id")
        assert r.status == 504 and r.ms < 2500 and forms.lines(f"app-{m}")[-1]["i"] in r.body.decode(), m


def test_the_number_on_an_error_page_is_the_one_in_the_log(forms):
    """Also when the page is made by the second block, because the app does not answer or the page does not exist."""
    forms.add_all("app")
    forms.add_all("statis")
    forms.start(app=False)
    for kind, status in (("app", 502), ("statis", 404)):
        for m in MODES:
            r = forms.ask(f"{kind}-{m}", "/tidak-ada", Accept="text/html", Accept_Language="id")
            [x] = forms.lines(f"{kind}-{m}")
            assert r.status == x["s"] == status and x["i"] in r.body.decode() and len(x["i"]) == 8
    forms.ask("app-off", "/", X_Mp_Id="0123456789abcdef" * 2, X_Mp_Key="x")
    assert forms.lines("app-off")[-1]["i"] != "01234567", "a visitor does not choose his number"


def test_the_log_has_every_request_once_and_the_same(forms):
    forms.add_all("app", own="access_log %(d)s/%(name)s.log;")
    forms.start()
    for m in MODES:
        for path in ("/a?token=abc", "/login"):
            forms.ask(f"app-{m}", path, "POST", b"a=1", Referer="https://lain.com/x", CF_IPCountry="ID")
        forms.ask(f"app-{m}", "/.env")
    rows = {m: forms.lines(f"app-{m}") for m in MODES}
    plain = lambda m: [{k: v for k, v in x.items() if k not in ("t", "d", "i", "h", "l", "b")} for x in sorted(rows[m], key=lambda x: x["u"])]
    assert plain("off") == plain("log") == plain("block")
    assert [(x["u"], x["s"], x["ip"]) for x in plain("block")] == [("/.env", 404, IP), ("/a?token=***", 200, IP), ("/login", 200, IP)]
    assert [x["h"] for x in rows["block"]] == ["app-block.public.invalid"] * 3
    assert {len((forms.dir / f"app-{m}.log").read_text().splitlines()) for m in MODES} == {3}, "the log of the site itself as well"
    forms.ask("app-block", "/", "POST", WORD)
    assert len(forms.lines("app-block")) == 4 and " 403 " in (forms.dir / "app-block.log").read_text().splitlines()[-1]


def test_a_visitor_is_slowed_down_at_the_same_point(forms):
    forms.add_all("app")
    s = waf.load()
    s["sites"] |= {f"app-{m}": {"mode": "log", "rate": 2, "login": False} for m in MODES}
    assert waf.apply(s) == ""
    forms.start()
    for m in MODES:
        t = time.perf_counter()
        got = [forms.ask(f"app-{m}", f"/{i}").status for i in range(14)]
        more = 2 * (time.perf_counter() - t)  # two a second are allowed: on a slow machine some more get through
        assert got[:9] == [200] * 9 and got.count(200) <= 10 + more and set(got[9:]) <= {200, 429}, (m, more, got)
    assert {len(forms.lines(f"app-{m}")) for m in MODES} == {14}


def test_a_password_is_asked_for_once_and_before_anything_else(forms):
    forms.add_all("app")
    public.AUTH_DIR.mkdir(parents=True)
    s = waf.load()
    for m in MODES:
        public.auth_file(f"app-{m}").write_text("tim:{PLAIN}sandi\n")
        s["public"][f"app-{m}"] = {"https": True, "auth": True}
    assert waf.apply(s) == "" and public.sync()
    forms.start()
    assert [r.status for r in same(forms, "app", "/x", "POST", b"a=1")] == [401] * 3
    time.sleep(0.1)
    assert not forms.inspector.of("app-block"), "a stranger does not get to the program either"
    assert same(forms, "app", "/x", Authorization="Basic dGltOnNhbGFo")[0].status == 401
    assert same(forms, "app", "/x", "POST", b"a=1", Authorization="Basic dGltOnNhbmRp")[2].status == 200
    r = forms.ask("app-block", "/x", "POST", b"a" * (LIMIT + 1), Accept="text/html", Accept_Language="id")
    assert r.status == 401 and "Situs ini dikunci" in r.body.decode() and r.get("WWW-Authenticate"), "a large upload does not get around it"
    assert public.asking() == {f"app-{m}" for m in MODES}
    assert forms.ask("app-block", "/", X_Forwarded_Proto="http", Authorization="Basic dGltOnNhbmRp").status == 307


def test_the_password_rules_of_the_site_itself_stay_as_they_are(forms):
    own = 'auth_basic "Tim"; auth_basic_user_file %(d)s/users;'
    (forms.dir / "users").write_text("tim:{PLAIN}sandi\n")
    forms.add_all("app", own=own)
    serve = "    location /umum { auth_basic off; proxy_pass http://127.0.0.1:%(app)d; }\n    location / { proxy_pass http://127.0.0.1:%(app)d; }\n}\n"
    for m in MODES:
        forms.add(f"buka-{m}", mode=m, own=own, serve=serve)
    forms.start()
    ok = {"Authorization": "Basic dGltOnNhbmRp"}
    for kind in ("app", "buka"):
        assert same(forms, kind, "/x")[0].get("WWW-Authenticate") == 'Basic realm="Tim"' and same(forms, kind, "/x", **ok)[0].status == 200
    assert same(forms, "buka", "/umum")[0].status == 200, "one page that is open to everybody stays open"
    text = public.conf_path("app-block").read_text()
    assert text.count("auth_basic_user_file") == 1, "checked once"


def test_websocket(forms):
    forms.add_all("app")
    forms.start()
    for m in MODES:
        with socket.create_connection(("127.0.0.1", forms.ports[f"app-{m}"]), 5) as c:
            c.sendall(b"GET /ws HTTP/1.1\r\nHost: toko\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nSec-WebSocket-Version: 13\r\n\r\n")
            a = c.recv(4000)
            c.sendall(b"halo")
            assert b"101 Switching" in a and b"s3pPLMBiTxaQ9kYGzzhZRbK+xOo=" in a and c.recv(100) == b"gema:halo", m


def test_events_arrive_one_by_one(forms):
    forms.add_all("app")
    forms.start()
    for m in MODES:
        with socket.create_connection(("127.0.0.1", forms.ports[f"app-{m}"]), 5) as c:
            c.sendall(b"GET /sse HTTP/1.1\r\nHost: toko\r\n\r\n")
            t0, at, buf = time.perf_counter(), [], b""
            while len(at) < 4 and (x := c.recv(4000)):
                buf += x
                while buf.count(b"data:") > len(at):
                    at.append(time.perf_counter() - t0)
        assert len(at) == 4 and at[3] - at[0] > 0.5, (m, at)


def test_a_site_stays_open_without_the_program(forms):
    """Dead with its sockets still there, gone, or hanging; and it guards again as soon as it is back."""
    forms.add_all("app", patient=False)
    forms.start()
    b = os.urandom(50_000)
    want = hashlib.sha256(b).hexdigest()
    forms.inspector.hangs = True
    for m in MODES:
        r = forms.ask(f"app-{m}", "/x", "POST", b)
        assert r.json["h"] == want and r.ms < (5000 if m == "block" else 1500), (m, r.ms)
    [x] = forms.lines("app-log")
    assert 0.15 < x["d"] < 3, "nginx gives the copy up after 200 ms, the program would take six seconds: the next request of this connection waits as long"
    forms.inspector.hangs = False
    forms.inspector.stop(keep=True)
    assert {r.json["h"] for r in same(forms, "app", "/x", "POST", b)} == {want}
    forms.inspector.start()
    assert forms.ask("app-block", "/x", "POST", WORD).status == 403
    forms.inspector.stop()
    got = same(forms, "app", "/x", "POST", b)
    assert {r.json["h"] for r in got} == {want} and got[2].ms < 1500
    assert {x["s"] for x in forms.lines("app-block")} == {200, 403} and len(forms.lines("app-block")) == 4
    forms.inspector.start()
    assert forms.ask("app-block", "/x", "POST", WORD).status == 403


def test_headers_of_nginx_itself(forms):
    """An app can send a file that only nginx may read, as before; it cannot reach the inside of the public address, and a visitor sees none of it."""
    own = "location /simpanan/ { internal; alias %(www)s/; }"
    forms.add_all("app", own=own)
    (forms.www / "rahasia.txt").write_text("isi berkas")
    forms.start()
    assert same(forms, "app", "/unduh")[2].body == b"isi berkas" and same(forms, "app", "/simpanan/rahasia.txt")[0].status == 404
    for m in MODES:
        r = forms.ask(f"app-{m}", "/nakal")
        assert r.get("X-Accel-Redirect") is None and b"dari aplikasi" not in r.body, m
        assert not [k for k, _ in forms.ask(f"app-{m}", "/x").head if k.startswith(("x-mp", "x-accel"))]
    assert forms.ask("app-log", formset.LOOK).status == forms.ask("app-block", formset.LOOK).status == 404, "the address of the copy is for nginx itself"


def test_the_second_block_answers_only_the_first(forms):
    """Its port is open to every program on this Mac, and has no password."""
    forms.add("toko", mode="block")
    forms.start()
    forms.ports["dalam"] = forms.ports["toko"] + public.INSIDE[0]
    assert forms.ask("dalam", "/x").status == 404 and forms.ask("dalam", "/x", X_Mp_Key="0" * 32).status == 404
    key = formset.KEY.search((waf.DIR / "logs.conf").read_text())[1]
    assert forms.ask("dalam", "/x", X_Mp_Key=key).status == 200 and (waf.DIR / "logs.conf").stat().st_mode & 0o777 == 0o600
    assert key not in public.conf_path("toko").read_text()


def test_maintenance_and_emergency_reach_every_mode(forms):
    forms.add_all("app")
    s = waf.load()
    s["pages"] = {f"app-{m}": {"maint": True, "note": "", "html": {}} for m in MODES}
    assert waf.apply(s) == ""
    forms.start()
    assert same(forms, "app", "/x", Accept="text/html")[2].status == 503
    s = waf.load()
    s["pages"], s["urgent"] = {}, {"level": "maint", "at": int(time.time())}
    assert waf.apply(s) == ""
    assert same(forms, "app", "/x", "POST", b"a=1")[2].status == 503 and not forms.inspector.saw


def test_the_links_of_an_isolated_site(forms):
    """nginxlinks.py puts one line in every block of such a site: nginx follows no link out of its folder, in no mode."""
    out = forms.tmp / "luar.txt"
    out.write_text("rahasia")
    (forms.www / "keluar.txt").symlink_to(out)
    links = forms.tmp / "links.conf"
    links.write_text(f"disable_symlinks on from={forms.www};\nlocation ^~ /penyimpanan/ {{ alias {forms.www}/sub/; }}\n")
    forms.add_all("statis", own=f"include {links};")
    forms.add("bebas", "statis", "off")
    forms.start(app=False)
    assert forms.ask("bebas", "/keluar.txt").body == b"rahasia"
    assert same(forms, "statis", "/keluar.txt")[0].status == 404 and same(forms, "statis", "/penyimpanan/index.html")[0].body == b"sub"
