"""macpanel waf auto: who may never be blocked, what nginx does with a blocked address, and that nobody can stay out of the log it counts from."""

import http.client
import http.server
import io
import json
import re
import socketserver
import threading
import time
from types import SimpleNamespace

import pytest
from labcli import cli, nginx, waf
from test_waf import ip, ng, real, rule, site, snapshot, web  # noqa: F401 - fixtures

VISITOR = "203.0.113.7"


def public(web, path="/", ip=VISITOR, method="GET", at="toko", **headers):  # noqa: F811
    """The status that a visitor gets at the public address of a site, the way Cloudflare passes one on. A redirect is not followed."""
    c = http.client.HTTPConnection("127.0.0.1", web.port, timeout=5)
    try:
        c.request(method, path, headers={"Host": f"{at}.public.invalid", "User-Agent": "Mozilla/5.0", "CF-Connecting-IP": ip, **{k.replace("_", "-"): v for k, v in headers.items()}})
        return c.getresponse().status
    finally:
        c.close()


def ban(monkeypatch, capsys, *rows, **more):
    """What the panel does: `macpanel waf auto ban` with a list on stdin. A row is an address, or a whole entry."""
    full = [{"minutes": 60, "again": False, "why": "secret", "sites": ["toko"], **more, **(x if isinstance(x, dict) else {"ip": x})} for x in rows]
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(full)))
    capsys.readouterr()
    waf.waf_cmd(SimpleNamespace(act="auto", do="ban"))
    return json.loads(capsys.readouterr().out)


@pytest.fixture
def block(ng, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setattr(waf, "here", lambda: [])
    return lambda *rows, **more: ban(monkeypatch, capsys, *rows, **more)


def auto(do, **more):
    waf.waf_cmd(SimpleNamespace(**{"act": "auto", "do": do, "on": None, "limit": None, "home": None, **more}))


def banned():
    return [x["ip"] for x in waf.load()["auto"]["bans"]]


def why(got):
    return {x["ip"]: x["why"] for x in got["skipped"]}


# ---------------------------------------------------------------- the settings


def test_it_is_on_from_the_start_with_twenty_signs(ng):  # noqa: F811
    fresh = {"on": True, "limit": 20, "bans": [], "home": waf.UNASKED}
    assert waf.load()["auto"] == fresh
    waf.DIR.mkdir()
    waf.STATE.write_text(json.dumps({"sites": {"toko": {"mode": "block"}}, "ips": [{"ip": VISITOR}]}))
    s, wrong = waf.read()
    assert s["auto"] == fresh and not wrong, "the file of an older version is not damaged"


def test_what_was_found_in_a_form_is_a_reason_too(block, capsys):
    [x] = block({"ip": VISITOR, "why": "form"})["added"]
    assert x["why"] == "form" and waf.load()["auto"]["bans"] == [x] and not waf.damaged()
    waf.status(False)
    assert re.search(rf"^auto   {re.escape(VISITOR)}  .* form  toko$", capsys.readouterr().out, re.M)


def test_a_block_says_until_when_and_why(ng, block):  # noqa: F811
    now = int(time.time())
    got = block({"ip": VISITOR, "sites": ["toko", "blog"]}, {"ip": "2001:DB8:1:2::/64", "minutes": 1440, "again": True, "why": "login"})
    one, two = waf.load()["auto"]["bans"]
    assert got == {"added": [one, two], "skipped": []}
    assert now <= one["at"] <= now + 5 and one == {"ip": VISITOR, "at": one["at"], "until": one["at"] + 3600, "again": False, "why": "secret", "sites": ["blog", "toko"]}
    assert two["ip"] == "2001:db8:1:2::/64" and two["until"] - two["at"] == 86400 and two["again"] and two["why"] == "login"
    assert ng.reloads == 1, "one reload for the whole list"


# ---------------------------------------------------------------- who is never blocked

NEVER = [
    "127.0.0.1", "127.8.9.1", "::1", "::ffff:127.0.0.1", "100.64.0.1", "100.127.255.254", "fd7a:115c:a1e0::1", "fd7a:115c:a1e0:ab12::/64", "10.0.0.5", "172.16.0.1", "172.31.255.1",
    "192.168.1.20", "169.254.3.4", "fe80::1", "fc00::5", "fd12:3456::/64", "0.0.0.0", "255.255.255.255", "::", "::/64", "224.0.0.1", "ff02::1",
]  # fmt: skip


def test_this_mac_the_tailnet_and_private_networks_are_never_blocked(ng, block):  # noqa: F811
    got = block(*NEVER, VISITOR, "100.63.255.255", "100.128.0.1", "172.32.0.1", "192.169.0.1")
    assert len(got["skipped"]) == len(NEVER) and {x["why"] for x in got["skipped"]} == {"own"}
    assert banned() == [VISITOR, "100.63.255.255", "100.128.0.1", "172.32.0.1", "192.169.0.1"], "their neighbours are ordinary visitors"


IFCONFIG = """lo0: flags=8049<UP,LOOPBACK,RUNNING,MULTICAST> mtu 16384
\tinet 127.0.0.1 netmask 0xff000000
\tinet6 ::1 prefixlen 128
\tinet6 fe80::1%lo0 prefixlen 64 scopeid 0x1
en0: flags=8863<UP,BROADCAST> mtu 1500
\tinet6 2001:db8:5:6:1c2d:3e4f:5a6b:7c8d prefixlen 64 autoconf secured
\tinet 198.51.100.40 netmask 0xffffff00 broadcast 198.51.100.255
"""


def test_the_network_that_this_mac_is_in_is_never_blocked(ng, monkeypatch, capsys):  # noqa: F811
    """A phone at home opens the public address with an IPv6 address from the same /64 as this Mac."""
    ran = []
    monkeypatch.setattr(waf, "sh", lambda cmd: ran.append(cmd) or SimpleNamespace(stdout=IFCONFIG))
    got = ban(monkeypatch, capsys, "2001:db8:5:6::/64", "2001:db8:5:6::99", "198.51.100.40", "198.51.100.41", "2001:db8:5:7::/64")
    assert why(got) == {"2001:db8:5:6::/64": "own", "2001:db8:5:6::99": "own", "198.51.100.40": "own"} and ran == [["/sbin/ifconfig"]]
    assert banned() == ["198.51.100.41", "2001:db8:5:7::/64"]

    def gone(_):
        raise FileNotFoundError("/sbin/ifconfig")

    monkeypatch.setattr(waf, "sh", gone)
    assert why(ban(monkeypatch, capsys, "127.0.0.1", "203.0.113.8")) == {"127.0.0.1": "own"}, "what is fixed still counts without it"


def test_an_address_that_the_owner_allows_is_never_blocked(ng, block):  # noqa: F811
    ip("allow", "198.51.100.0/24")
    ip("allow", "2001:db8:1:2::7")
    ip("allow", "203.0.113.9", at=["toko"])
    got = block("198.51.100.4", "2001:db8:1:2::/64", "203.0.113.9")
    assert why(got) == {"198.51.100.4": "allowed", "2001:db8:1:2::/64": "allowed"}, "also when only a part of the range is allowed"
    assert banned() == ["203.0.113.9"], "allowed on one site: nginx lets it in there, and only there"


def test_what_the_owner_blocked_himself_stays_his(ng, block):  # noqa: F811
    ip("block", "198.51.100.0/24")
    ip("block", "2001:db8:1:2::7")
    ip("block", "203.0.113.9", at=["toko"])
    assert why(block("198.51.100.4", "2001:db8:1:2::/64", "203.0.113.9")) == {"198.51.100.4": "listed"}
    assert banned() == ["2001:db8:1:2::/64", "203.0.113.9"], "more than what he blocked"


BAD = [
    "", "{", "5", "{}", '["203.0.113.7"]', '[{"ip": "203.0.113.7"}]', '[{"minutes": 60}]', "[" * 100_000,
    *(json.dumps([{"ip": "203.0.113.8", "minutes": 60}, {"ip": VISITOR, "minutes": 60, **x}]) for x in (
        {"ip": "203.0.113.0/24"}, {"ip": "2001:db8::/63"}, {"ip": "0.0.0.0/0"}, {"ip": "203.0.113.7; return 200"}, {"ip": 3405803783}, {"ip": None}, {"ip": ""}, {"minutes": 0}, {"minutes": -5},
        {"minutes": 1441}, {"minutes": "60"}, {"minutes": True}, {"minutes": 1.5}, {"again": 1}, {"why": "Secret"}, {"why": "a" * 17}, {"why": 5}, {"sites": "toko"}, {"sites": ["../x"]}, {"sites": [5]},
    )),
]  # fmt: skip


@pytest.mark.parametrize("text", BAD, ids=range(len(BAD)))
def test_a_wrong_list_changes_nothing(ng, monkeypatch, capsys, text):  # noqa: F811
    waf.install()
    old, n = snapshot(ng.dir), ng.reloads
    monkeypatch.setattr("sys.stdin", io.StringIO(text))
    with pytest.raises(SystemExit):
        auto("ban")
    out = capsys.readouterr()
    assert "tidak valid (butir" in out.err and out.out == "" and snapshot(ng.dir) == old and ng.reloads == n


# ---------------------------------------------------------------- how a block ends


def aged(*ips, by=3601):
    """These blocks were made `by` seconds earlier."""
    d = json.loads(waf.STATE.read_text())
    for b in d["auto"]["bans"]:
        if b["ip"] in ips:
            b["at"], b["until"] = b["at"] - by, b["until"] - by
    waf.STATE.write_text(json.dumps(d, indent=1))


def conf(ng):  # noqa: F811
    return (ng.guard / "http.conf").read_text()


def said(capsys, f):
    capsys.readouterr()
    f()
    return capsys.readouterr().out.strip()


def refusal(capsys, f):
    capsys.readouterr()
    with pytest.raises(SystemExit):
        f()
    return capsys.readouterr().err


def test_tidy_drops_what_has_run_out_and_does_nothing_otherwise(ng, block, capsys):  # noqa: F811
    block(VISITOR, "203.0.113.8")
    old, n = snapshot(ng.dir), ng.reloads
    (ng.guard / "server.conf").write_text("# of an older version")
    assert said(capsys, lambda: auto("tidy")) == "OK: tidak ada blokir otomatis yang lewat waktunya"
    assert ng.reloads == n and (ng.guard / "server.conf").read_text() == "# of an older version", "nothing at all: this runs every few seconds"
    aged(VISITOR)
    assert f"{VISITOR} 1;" in conf(ng), "until then nginx still refuses it"
    assert said(capsys, lambda: auto("tidy")) == "OK: 1 blokir otomatis yang sudah lewat waktunya dibuang"
    assert banned() == ["203.0.113.8"] and VISITOR not in conf(ng) and ng.reloads == n + 1
    assert set(old) == set(snapshot(ng.dir))


@pytest.mark.parametrize("by", ["upgrade", "another setting", "another block"])
def test_every_change_leaves_out_what_has_run_out(ng, block, by):  # noqa: F811
    block(VISITOR, "203.0.113.8")
    aged(VISITOR)
    {"upgrade": waf.install, "another setting": lambda: site("toko", mode="block"), "another block": lambda: block("203.0.113.9")}[by]()
    assert VISITOR not in banned() and "203.0.113.8" in banned() and VISITOR not in conf(ng)


def test_a_block_made_while_the_clock_was_wrong_does_not_stay_for_years(ng, block):  # noqa: F811
    block(VISITOR, "203.0.113.8")
    aged(VISITOR, by=-10 * 365 * 86400)
    waf.install()
    assert banned() == ["203.0.113.8"]


def test_a_second_block_never_shortens_the_first(ng, block):  # noqa: F811
    block(VISITOR, minutes=1440, again=True, why="login", sites=["blog"])
    aged(VISITOR, by=600)
    old = waf.load()["auto"]["bans"][0]
    [new] = block(VISITOR, minutes=60)["added"]
    assert (new["until"], new["again"], new["why"], new["sites"]) == (old["until"], True, "secret", ["blog", "toko"]) and new["at"] > old["at"] and banned() == [VISITOR]


def test_release_opens_an_address_and_the_range_that_holds_it(ng, block, capsys):  # noqa: F811
    block(VISITOR, "203.0.113.8", "2001:db8:1:2::/64")
    assert said(capsys, lambda: auto("release", ip=f" {VISITOR} ")) == f"OK: blokir otomatis {VISITOR} dibuka"
    assert banned() == ["203.0.113.8", "2001:db8:1:2::/64"] and VISITOR not in conf(ng)
    auto("release", ip="2001:DB8:1:2::9")
    assert banned() == ["203.0.113.8"]
    old = snapshot(ng.dir)
    assert f"{VISITOR} tidak sedang terblokir otomatis" in refusal(capsys, lambda: auto("release", ip=VISITOR))
    assert "alamat IP tidak valid" in refusal(capsys, lambda: auto("release", ip="toko"))
    assert snapshot(ng.dir) == old


def test_what_the_owner_decides_ends_the_automatic_block(ng, block):  # noqa: F811
    block(VISITOR, "203.0.113.8", "203.0.113.9", "2001:db8:1:2::/64")
    ip("allow", VISITOR, at=["toko"])
    ip("block", "203.0.113.8", at=["toko"])
    ip("block", "2001:db8:1:2::7")
    assert len(banned()) == 4, "for one site, or for a part of the range: the rest stays blocked"
    ip("allow", VISITOR)
    ip("block", "203.0.113.8")
    ip("allow", "2001:db8:1::/48")
    assert banned() == ["203.0.113.9"]
    assert "203.0.113.8 deny;" in conf(ng) and "203.0.113.8 1;" not in conf(ng), "moved to the list of the owner"


def test_switching_it_off_opens_everything(ng, block, capsys):  # noqa: F811
    block(VISITOR, "203.0.113.8")
    assert said(capsys, lambda: auto("set", on=False)) == "OK: blokir otomatis dimatikan, 2 alamat dibuka lagi"
    assert waf.load()["auto"] == {"on": False, "limit": 20, "bans": [], "home": waf.UNASKED} and VISITOR not in conf(ng)
    n = ng.reloads
    assert why(block(VISITOR, "127.0.0.1")) == {VISITOR: "off", "127.0.0.1": "own"} and banned() == [] and ng.reloads == n
    assert said(capsys, lambda: auto("set", on=True, limit=50)) == "OK: blokir otomatis dinyalakan\nOK: alamat diblokir otomatis sesudah 50 tanda serangan dalam 5 menit"
    assert waf.load()["auto"] == {"on": True, "limit": 50, "bans": [], "home": waf.UNASKED}
    block(VISITOR)
    auto("set", limit=10)
    assert waf.load()["auto"]["limit"] == 10 and banned() == [VISITOR], "another limit opens nobody"
    assert "sebutkan --on, --off, --limit, atau --home" in refusal(capsys, lambda: auto("set"))


@pytest.mark.parametrize("step", ["ban", "tidy", "release", "off"])
def test_when_nginx_refuses_nothing_has_changed(ng, block, capsys, step):  # noqa: F811
    block(VISITOR, "203.0.113.8")
    aged(VISITOR)
    old = snapshot(ng.dir)
    ng.bad = "[emerg] no"
    f = {"ban": lambda: block("203.0.113.9"), "tidy": lambda: auto("tidy"), "release": lambda: auto("release", ip="203.0.113.8"), "off": lambda: auto("set", on=False)}[step]
    capsys.readouterr()
    with pytest.raises(SystemExit):
        f()
    out = capsys.readouterr()
    assert out.out == "" and "pengaturan lama dikembalikan" in out.err and snapshot(ng.dir) == old


def test_it_waits_while_the_settings_are_damaged(ng, block, capsys):  # noqa: F811
    """The list of who is always allowed can be lost. nginx goes on with the old one, until the owner changes something himself."""
    ip("allow", VISITOR)
    block("203.0.113.8")
    aged("203.0.113.8")
    waf.STATE.write_text(waf.STATE.read_text()[:-3])
    old = snapshot(ng.dir)
    for f in (lambda: block(VISITOR), lambda: auto("tidy")):
        assert "pengaturan WAF rusak" in refusal(capsys, f) and snapshot(ng.dir) == old
    site("toko", mode="block")
    assert why(block("127.0.0.1", "203.0.113.9")) == {"127.0.0.1": "own"} and banned() == ["203.0.113.9"]


@pytest.mark.parametrize("addr", ["127.0.0.1", "100.64.0.9", "192.168.1.0", "203.0.113.0/24", "2001:db8::/32", "x", 5, None])
def test_a_file_that_was_edited_by_hand_blocks_nobody_who_may_not_be_blocked(ng, addr):  # noqa: F811
    waf.DIR.mkdir()
    now = int(time.time())
    row = {"ip": addr, "at": now, "until": now + 60, "again": False, "why": "secret", "sites": ["toko"]}
    waf.STATE.write_text(json.dumps({"auto": {"on": True, "limit": 20, "bans": [row, {**row, "ip": VISITOR}]}}))
    s, wrong = waf.read()
    assert [x["ip"] for x in s["auto"]["bans"]] == [VISITOR] and wrong


def test_status_has_all_of_it(ng, block, capsys):  # noqa: F811
    block(VISITOR)
    aged(VISITOR)
    d = json.loads(said(capsys, lambda: waf.status(True)))
    assert d["auto"] == waf.load()["auto"] and [x["ip"] for x in d["auto"]["bans"]] == [VISITOR], "nginx refuses it until `tidy`, so it is still told"
    assert d["urgent"] == {"level": "", "at": 0}
    assert VISITOR in said(capsys, lambda: waf.status(False))


def test_a_site_that_is_gone_is_no_longer_named(ng, block):  # noqa: F811
    block(VISITOR, sites=["toko", "blog"])
    block("203.0.113.8", sites=["toko"])
    waf.forget("toko")
    assert [(x["ip"], x["sites"]) for x in waf.load()["auto"]["bans"]] == [(VISITOR, ["blog"]), ("203.0.113.8", [])], "the visitor stays blocked everywhere"


# ---------------------------------------------------------------- in nginx


@real
def test_a_blocked_visitor_is_refused_on_every_site_whatever_its_mode(web, ng, block):  # noqa: F811
    (ng.dir / "sites/tunnel2.conf").write_text((ng.dir / "sites/tunnel.conf").read_text().replace("toko.public", "blog.public"))
    site("toko", mode="block")
    site("blog", mode="off")
    block(VISITOR, "2001:db8:1:2::/64", "2001:db8:1:2::9", "2001:db8:1:2:0:0:0:0/80")
    ip("block", "2001:db8:1::/48")
    web.start()
    assert [public(web, at=x) for x in ("toko", "blog")] == [403, 403]
    assert [(x["h"], x["ip"], x["v"], x["s"]) for x in web.lines()] == [("toko.public.invalid", VISITOR, "auto", 403), ("blog.public.invalid", VISITOR, "auto", 403)]
    assert web.get("sub.blog.test", X_Forwarded_For=VISITOR) == 403 and web.get("panel.lab", X_Forwarded_For=VISITOR) == 200
    assert [public(web, ip=x) for x in ("203.0.113.8", "2001:db8:2::1")] == [200, 200]
    assert "duplicate network" not in nginx.nginx_test().stderr and "conflicting" not in nginx.nginx_test().stderr


@real
def test_the_order_is_allowed_then_the_list_of_the_owner_then_automatic_then_the_rest(web, ng, block):  # noqa: F811
    site("toko", mode="block")
    block(VISITOR, "203.0.113.8", "203.0.113.9")
    ip("allow", VISITOR, at=["toko"])
    ip("block", "203.0.113.8", at=["toko"])
    rule("path", "/tutup")
    web.start()
    last = lambda: web.lines()[-1]["v"]
    assert public(web, "/index.html") == 200 and last() == "", "allowed on this site"
    assert web.get("blog.test", X_Forwarded_For=VISITOR) == 403 and last() == "auto", "and nowhere else"
    assert public(web, ip="203.0.113.8") == 403 and last() == "ip"
    for path in ("/tutup", "/?id=1+union+select+1"):
        assert public(web, path, ip="203.0.113.9") == 403 and last() == "auto", "not one more sign from somebody who is blocked already"
    assert public(web, "/login", ip="203.0.113.9", method="POST") == 403 and web.lines()[-1]["q"] == 0, "nor a failed login: the request never got that far"


NETS = ("203.0.113", "198.51.100", "192.0.2")


@real
def test_a_full_list_is_accepted(web, ng, block):  # noqa: F811
    s = waf.load()
    now = int(time.time())
    one = lambda x: {"ip": x, "at": now, "until": now + 3600, "again": False, "why": "missing", "sites": ["toko"]}
    s["auto"]["bans"] = [one(f"2001:db8:{i:x}:{i:x}::/64" if i % 2 else f"{NETS[i // 400]}.{i // 2 % 200 + 1}") for i in range(waf.MAX_BANS)]
    s["ips"] = [{"ip": f"203.0.{i // 250}.{i % 250}", "act": "deny", "note": "", "at": 0, "sites": []} for i in range(waf.MAX_IPS)]
    waf.DIR.mkdir(exist_ok=True)
    assert waf.apply(s) == "" and len(banned()) == 1000
    new = "203.0.113.250"
    assert why(block(new, VISITOR)) == {new: "full"}, "one that is on the list already can stay longer"
    web.start()
    assert [public(web, ip=x) for x in (VISITOR, "2001:db8:3:3::9", new)] == [403, 403, 200]


# ---------------------------------------------------------------- the log


@real
def test_nobody_but_this_mac_can_stay_out_of_the_log_by_a_browser_name(web, ng):  # noqa: F811
    """Any visitor who called himself panel-probe was missing in the log, and with that in the statistics and for the automatic block."""
    web.start()
    assert public(web, "/.env", User_Agent="panel-probe") == 404
    got = web.lines()
    assert [(x["h"], x["ip"], x["a"], x["r"]) for x in got] == [("toko.public.invalid", VISITOR, "panel-probe", "secret")]
    web.get("toko.lab", User_Agent="panel-probe", X_Forwarded_For=VISITOR)
    web.get("toko.lab", User_Agent="panel-probe", X_Forwarded_For="::ffff:127.0.0.1")
    web.get("toko.lab", User_Agent="x|panel-probe")
    assert len(web.lines()) == 4, "behind Tailscale Funnel, with an address that only looks like this Mac, and with a longer name"
    web.get("toko.lab", User_Agent="panel-probe")
    web.get("toko.lab", User_Agent="panel-probe", X_Forwarded_For="::1")
    assert len(web.lines()) == 4, "the panel itself, twice a minute for every site"


@pytest.fixture
def app(web, ng, tmp_path):  # noqa: F811
    """An app behind the public address of toko that answers a login the way the test asks for."""
    seen = []

    class App(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append(self.path)
            status, kind, to = int(self.headers["X-Want"]), self.headers.get("X-Kind"), self.headers.get("X-To")
            self.send_response(status)
            for k, v in (("Content-Type", kind), ("Location", to), ("Content-Length", "0")):
                if v:
                    self.send_header(k, v)
            self.end_headers()

        do_GET = do_POST

        def log_message(self, format, *args):
            pass

    s = socketserver.ThreadingTCPServer(("127.0.0.1", 0), App)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    f = ng.dir / "sites/tunnel.conf"
    f.write_text(f.read_text().replace(f"root {tmp_path}/www;", f"location / {{ proxy_pass http://127.0.0.1:{s.server_address[1]}; }}"))
    yield seen
    s.shutdown()
    s.server_close()


HTML, JSON = "text/html; charset=UTF-8", "application/json"
LOGINS = [
    # what is asked for, what the app answers, whether the login failed
    ("/login", 401, JSON, "", 1),
    ("/login", 403, HTML, "", 1),
    ("/login", 419, HTML, "", 1),
    ("/api/login", 422, JSON, "", 1),
    ("/login", 429, JSON, "", 1),
    ("/wp-login.php", 200, HTML, "", 1),
    ("/masuk/", 302, HTML, "/masuk", 1),
    ("/login", 302, HTML, "https://toko.contoh.com/login?gagal=1", 1),
    ("/admin/login", 303, "", "/admin/login#x", 1),
    ("/login", 301, HTML, "/Login/", 1),
    ("/admin/login", 302, HTML, "login?gagal=1", 1),
    ("/login", 200, JSON, "", 0),
    ("/login", 204, "", "", 0),
    ("/login", 302, HTML, "/dashboard", 0),
    ("/login", 302, HTML, "/dashboard?dari=/login", 0),
    ("/login", 302, HTML, "/login/kode", 0),
    ("/login", 302, HTML, "https://login.contoh.com/", 0),
    ("/login", 500, HTML, "", 0),
    ("/keranjang", 422, JSON, "", 0),
]


@real
def test_the_log_says_which_logins_failed(web, app):  # noqa: F811
    web.start()
    for path, status, kind, to, failed in LOGINS:
        assert public(web, path, method="POST", X_Want=str(status), X_Kind=kind, X_To=to) == status
        x = web.lines()[-1]
        assert (x["u"], x["s"], x["q"]) == (path, status, failed), (path, status, kind, to)
    public(web, "/login", X_Want="401")
    assert web.lines()[-1]["q"] == 0, "opening the page is no attempt"


# ---------------------------------------------------------------- the command


@pytest.mark.parametrize(
    "argv,want",
    [
        ("set --on", {"do": "set", "on": True, "limit": None}),
        ("set --off --limit 10", {"do": "set", "on": False, "limit": 10}),
        ("set --limit 50", {"do": "set", "on": None, "limit": 50}),
        ("ban", {"do": "ban"}),
        ("set --home off", {"do": "set", "on": None, "limit": None, "home": "off"}),
        ("look", {"do": "look"}),
        ("tidy", {"do": "tidy"}),
        ("release 203.0.113.7", {"do": "release", "ip": VISITOR}),
    ],
)
def test_the_command_line(argv, want):
    a = vars(cli.build_parser().parse_args(["waf", "auto", *argv.split()]))
    assert a["act"] == "auto" and {k: a[k] for k in want} == want


@pytest.mark.parametrize("argv", ["set --limit 0", "set --limit 30", "set --home", "set --home 203.0.113.7", "", "release"])
def test_what_the_command_line_refuses(argv, capsys):
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["waf", "auto", *argv.split()])
