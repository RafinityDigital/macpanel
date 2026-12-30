"""The address of the home: how it is asked for (from a stand-in for Cloudflare on loopback), when an answer counts, and that nobody at home is blocked with it."""

import fcntl
import http.server
import json
import re
import shutil
import socket
import ssl
import subprocess
import threading
import time
from types import SimpleNamespace

import pytest
from guardbox import Server, box, free  # noqa: F401 - fixture
from guardbox import real as with_nginx
from labcli import homeip, tun, waf, warp
from test_waf import ip, ng, snapshot  # noqa: F401 - fixture
from test_waf_auto import auto, ban, banned, conf, refusal, said, why

HOME, OTHER, STRANGER = "203.0.113.7", "203.0.113.99", "198.51.100.4"
AROUND = homeip.around  # conftest.py puts another one in its place
tls = pytest.mark.skipif(not shutil.which("openssl"), reason="needs openssl")


# ---------------------------------------------------------------- the question


@pytest.fixture
def cloud(tmp_path, monkeypatch):
    """Two servers with a certificate that is trusted here. c.says: what each of them answers; c.link: the interface that leads to them."""
    pem, key = tmp_path / "x.pem", tmp_path / "x-key.pem"
    names = ["-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1"]
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-keyout", str(key), "-out", str(pem), *names], check=True, capture_output=True)
    monkeypatch.setenv("SSL_CERT_FILE", str(pem))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(pem, key)
    c = SimpleNamespace(says=[f"h=1.1.1.1\nip={HOME}\nwarp=off\n"] * 2, status=200, link="en0", links={}, seen=[], ran=[], slow=0.0)

    def serve(i):
        class App(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                c.seen.append((i, self.path, dict(self.headers)))
                body = c.says[i].encode()
                self.send_response(c.status)
                self.end_headers()
                for part in [body[n : n + 1] for n in range(len(body))] if c.slow else [body]:
                    time.sleep(c.slow)
                    self.wfile.write(part)

            def log_message(self, format, *args):
                pass

        class Quiet(Server):
            def handle_error(self, request, client_address):
                pass  # somebody who does not trust the certificate, or does not wait

        s = Quiet(("127.0.0.1", 0), App)
        s.socket = context.wrap_socket(s.socket, server_side=True)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        return s

    def route(cmd, **kw):
        c.ran.append(cmd)
        link = c.links.get(cmd[-1], c.link)
        return SimpleNamespace(stdout=f"   route to: {cmd[-1]}\n  interface: {link}\n      flags: <UP>\n" if link else "")

    servers = [serve(0), serve(1)]
    monkeypatch.setattr(homeip, "SERVERS", (("127.0.0.1", servers[0].server_address[1]), ("localhost", servers[1].server_address[1])))
    monkeypatch.setattr(homeip, "around", AROUND)
    monkeypatch.setattr(homeip, "sh", route)
    yield c
    for s in servers:
        s.shutdown()
        s.server_close()


@tls
def test_the_question_holds_nothing_but_the_question(cloud):
    assert homeip.look() == (HOME, "")
    [(i, path, headers)] = cloud.seen
    assert (i, path) == (0, "/cdn-cgi/trace") and headers == {"Host": "127.0.0.1", "Accept-Encoding": "identity", "User-Agent": "macpanel", "Connection": "close"}
    assert cloud.ran == [["/sbin/route", "-n", "get", "127.0.0.1"]] * 2


# ---------------------------------------------------------------- around the proxy of the panel


@pytest.fixture
def proxied(cloud, monkeypatch):
    """The panel sends all apps through a proxy. The connection of the home is loopback here, because the stand-in for Cloudflare listens there."""
    cloud.link, cloud.links = tun.LINK, {"default": "lo0"}
    cloud.tun, cloud.chosen = {"state": "on", "strict": False, "beat": time.time()}, False
    monkeypatch.setattr(tun, "raw_status", lambda: cloud.tun)
    monkeypatch.setattr(warp, "is_strict", lambda: cloud.chosen)
    monkeypatch.setattr(homeip, "DIRECT", re.compile(r"en\d+|lo0"))
    return cloud


def test_the_interface_of_the_proxy_has_the_name_that_tun_sh_gives_it():
    assert f"\nIF={tun.LINK}\n" in (tun.SRC / "tun.sh").read_text()


@tls
@pytest.mark.macos
@pytest.mark.parametrize("state", ["on", "trial"])
def test_the_question_goes_around_the_proxy_of_the_panel(proxied, state):
    proxied.tun["state"] = state
    assert homeip.look() == (HOME, "") and [x[0] for x in proxied.seen] == [0]


@tls
@pytest.mark.macos
def test_the_socket_really_uses_the_interface_of_the_home(proxied):
    """Nothing on loopback can be reached through a network card, although the routes say otherwise."""
    proxied.links["default"] = "en0"
    assert homeip.look() == ("", "offline") and proxied.seen == []


@tls
@pytest.mark.macos
def test_around_the_proxy_only_the_address_without_dns_is_asked(proxied, monkeypatch):
    names, real = [], socket.getaddrinfo
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, *a, **k: names.append(host) or real(host, *a, **k))
    proxied.says[0] = "<html>no</html>"
    assert homeip.look() == ("", "offline")
    assert [x[0] for x in proxied.seen] == [0] and names == ["127.0.0.1"]


@tls
@pytest.mark.parametrize("state", [{"strict": True}, {"state": "held"}, {"state": "starting"}, {"state": "waiting"}, {"state": "failed"}, {"state": "off"}, {"beat": 5}, None])
def test_strict_mode_and_a_proxy_that_does_not_work_let_nothing_around_them(proxied, state):
    proxied.tun = state and proxied.tun | state
    assert homeip.look() == ("", "vpn") and proxied.seen == []


@tls
def test_strict_mode_counts_from_the_moment_it_is_chosen(proxied):
    proxied.chosen = True
    assert homeip.look() == ("", "vpn") and proxied.seen == []


@tls
@pytest.mark.parametrize("links", [{"127.0.0.1": "utun4"}, {"default": "utun4"}, {"default": ""}], ids=["another VPN over it", "an exit node under it", "no network"])
def test_nothing_goes_around_somebody_elses_vpn(proxied, links):
    proxied.links |= links
    assert homeip.look() == ("", "vpn") and proxied.seen == []


@tls
def test_a_route_that_does_not_answer_is_no_way_out(cloud, monkeypatch):
    def hangs(cmd, timeout):
        raise subprocess.TimeoutExpired(cmd, timeout)

    monkeypatch.setattr(homeip, "sh", hangs)
    assert homeip.ask() == ("", "offline") and cloud.seen == []  # not look(), which gives the same when the question ends with an error


# ---------------------------------------------------------------- who answers


@tls
@pytest.mark.parametrize("text", ["ip=203.0.113.8\nwarp=on", "ip=203.0.113.8\nwarp=plus"])
def test_an_answer_that_came_through_warp_is_somebody_elses_address(cloud, text):
    cloud.says[0] = text
    assert homeip.look() == ("", "vpn") and len(cloud.seen) == 1


@tls
@pytest.mark.parametrize("link", ["utun4", "utun0", "ipsec0", "ppp0", "feth1", "lo0"])
def test_nobody_is_asked_through_a_vpn(cloud, link):
    """The default route of a VPN or of an exit node of Tailscale."""
    cloud.link = link
    assert homeip.look() == ("", "vpn") and cloud.seen == []


@tls
@pytest.mark.parametrize("link", ["en0", "en12", "bridge0", "vlan0", "bond0"])
def test_a_cable_and_wifi_are_the_connection_of_the_home(cloud, link):
    cloud.link = link
    assert homeip.look() == (HOME, "")


@tls
def test_without_a_way_to_the_internet_nothing_is_known(cloud):
    cloud.link = ""
    assert homeip.look() == ("", "offline") and cloud.seen == []


UNUSABLE = [
    "", "<html>no</html>", "warp=off", f"ip={HOME}", f"ip={HOME}\nwarp=maybe", "ip=\nwarp=off", "ip=2001:db8::7\nwarp=off", "ip=::ffff:203.0.113.7\nwarp=off", "ip=203.0.113.0/24\nwarp=off",
    "ip=0.0.0.0/0\nwarp=off", "ip=10.0.0.7\nwarp=off", "ip=192.168.1.7\nwarp=off", "ip=172.16.0.7\nwarp=off", "ip=100.64.0.7\nwarp=off", "ip=127.0.0.1\nwarp=off", "ip=198.18.0.7\nwarp=off",
    "ip=0.0.0.0\nwarp=off", "ip=224.0.0.1\nwarp=off", "ip=255.255.255.255\nwarp=off", "ip=203.0.113.7;\nwarp=off", "ip=toko.contoh.com\nwarp=off", "x" * 9000 + f"\nip={HOME}\nwarp=off",
]  # fmt: skip


@tls
@pytest.mark.parametrize("text", UNUSABLE, ids=range(len(UNUSABLE)))
def test_only_one_address_of_ipv4_on_the_internet_is_an_answer(cloud, text):
    cloud.says = [text, text]
    assert homeip.look() == ("", "offline")
    assert [x[0] for x in cloud.seen] == [0, 1], "the second one is asked as well"
    cloud.says[1] = f"ip={OTHER}\nwarp=off"
    assert homeip.look() == (OTHER, "")


@tls
def test_a_refusal_is_no_answer(cloud):
    cloud.status = 403
    assert homeip.look() == ("", "offline")


@tls
def test_a_server_that_cannot_prove_who_it_is_gets_no_question(cloud, monkeypatch):
    monkeypatch.setenv("SSL_CERT_FILE", "/dev/null")
    monkeypatch.setenv("SSL_CERT_DIR", "/dev/null")
    assert homeip.look() == ("", "offline") and cloud.seen == []


@tls
def test_no_proxy_answers_in_the_place_of_the_home(cloud, monkeypatch):
    """The panel can be started with one in its environment, and then the address would be the one of the proxy."""
    met = []
    with socket.create_server(("127.0.0.1", 0)) as s:
        s.settimeout(0.3)
        for k in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
            monkeypatch.setenv(k, f"http://127.0.0.1:{s.getsockname()[1]}")
        for k in ("no_proxy", "NO_PROXY"):
            monkeypatch.delenv(k, raising=False)
        t = threading.Thread(target=lambda: met.append(s.accept()), daemon=True)
        monkeypatch.setattr(threading, "excepthook", lambda _: None)  # nobody came
        t.start()
        assert homeip.look() == (HOME, "")
        t.join()
    assert met == []


@tls
def test_the_whole_question_has_an_end(cloud, monkeypatch):
    """Every byte comes in time and the answer never ends; or the DNS hangs, which no timeout of a socket covers."""
    monkeypatch.setattr(homeip, "TOTAL_S", 0.5)
    cloud.slow = 0.1
    began = time.monotonic()
    assert homeip.look() == ("", "offline")

    def hangs(*a, **k):
        time.sleep(3)
        raise socket.gaierror

    monkeypatch.setattr(socket, "getaddrinfo", hangs)
    assert homeip.look() == ("", "offline") and time.monotonic() - began < 2


def test_the_limit_leaves_room_for_the_second_server():
    assert homeip.TOTAL_S == 5 and 2 * homeip.EACH_S < homeip.TOTAL_S


@pytest.mark.macos
def test_the_route_is_read_from_macos_itself():
    assert homeip.way("127.0.0.1") == "lo0"


# ---------------------------------------------------------------- when an answer counts


@pytest.fixture
def house(ng, monkeypatch, capsys):  # noqa: F811
    """The settings as `setup` leaves them. h.says: what Cloudflare answers; h.asked: how often; h.known(): the state that nginx and the panel go by."""
    waf.install()
    h = SimpleNamespace(says=(HOME, ""), asked=0, ng=ng)

    def look():
        h.asked += 1
        with (waf.DIR / ".lock").open("w") as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)  # raises when the owner would have to wait for the answer
        return h.says

    def record(ago, **more):
        """What was found out earlier."""
        d = json.loads(waf.STATE.read_text())
        d["auto"]["home"] = {"on": True, "ip": HOME, "at": int(time.time()) - ago, "why": "", **more}
        waf.STATE.write_text(json.dumps(d, indent=1))

    monkeypatch.setattr(homeip, "look", look)
    monkeypatch.setattr(waf, "here", lambda: [])
    h.record, h.ban = record, lambda *rows: why(ban(monkeypatch, capsys, *rows))
    h.known = lambda: json.loads(said(capsys, lambda: waf.status(True)))["auto"]["home"]
    return h


def test_it_is_on_from_the_start_and_nobody_was_asked(house):
    d = json.loads(waf.STATE.read_text())
    del d["auto"]["home"]
    waf.STATE.write_text(json.dumps(d))
    s, wrong = waf.read()
    assert s["auto"]["home"] == house.known() == {"on": True, "ip": "", "at": 0, "why": "never"} and not wrong and house.asked == 0


def test_the_home_is_not_blocked_and_the_attacker_next_to_it_is(house):
    n = house.ng.reloads
    assert house.ban(HOME) == {HOME: "home"} and house.asked == 1
    assert house.ng.reloads == n, "nginx has nothing new to load"
    assert house.ban(HOME, STRANGER, OTHER) == {HOME: "home"} and banned() == [STRANGER, OTHER] and house.ng.reloads == n + 1
    assert house.asked == 1, "the answer is still fresh"
    k = house.known()
    assert (k["on"], k["ip"], k["why"]) == (True, HOME, "") and 0 <= time.time() - k["at"] < 5
    assert json.loads(waf.STATE.read_text())["auto"]["home"] == k


@pytest.mark.parametrize("ago,asked", [(590, 0), (610, 1), (-30, 1)])
def test_an_answer_older_than_ten_minutes_is_asked_for_again(house, ago, asked):
    house.record(ago)
    house.says = (OTHER, "")
    assert house.ban(OTHER, HOME) == ({OTHER: "home"} if asked else {HOME: "home"}) and house.asked == asked


def test_nobody_is_asked_without_a_reason(house):
    house.ban("2001:db8:1:2::/64", "192.168.1.5", "127.0.0.1")
    assert house.asked == 0, "this Mac knows its IPv6 network by itself"
    auto("set", home="off")
    house.ban(STRANGER)
    auto("set", home="on")
    auto("set", on=False)
    house.ban(STRANGER)
    auto("look")
    assert house.asked == 0


@pytest.mark.parametrize("ago,still", [(3500, True), (3700, False), (86400, False)])
def test_a_network_that_fails_for_a_moment_keeps_the_answer_for_an_hour(house, ago, still):
    house.record(ago)
    house.says = ("", "offline")
    assert house.ban(HOME, STRANGER) == ({HOME: "home"} if still else {}), "blocking goes on without an answer"
    assert house.asked == 1 and STRANGER in banned() and (HOME in banned()) != still
    k = house.known()
    assert (k["ip"], k["why"]) == ((HOME, "") if still else ("", "offline"))


def test_an_old_answer_is_nobodys_address(house):
    """No site was open for some time, so nobody was asked. That is no failure."""
    house.record(3700)
    assert house.known() == waf.UNASKED
    house.record(3500)
    assert house.known()["ip"] == HOME
    house.record(3700, ip="", why="vpn")
    assert house.known() == waf.UNASKED


def test_behind_a_vpn_the_address_is_forgotten_at_once(house):
    house.record(700)
    house.says = ("", "vpn")
    assert house.ban(HOME) == {} and banned() == [HOME]
    k = house.known()
    assert (k["ip"], k["why"]) == ("", "vpn") and HOME not in json.dumps(json.loads(waf.STATE.read_text())["auto"]["home"])
    house.ban(STRANGER)
    assert house.asked == 1, "the next attacker does not wait for the same answer"


# ---------------------------------------------------------------- the look of the panel


def test_a_look_writes_down_the_address_and_leaves_nginx_alone(house, capsys):
    house.ban(STRANGER)
    (house.ng.guard / "server.conf").write_text("# of an older version")
    house.record(0, ip="", why="vpn")
    old, n = snapshot(house.ng.dir), house.ng.reloads
    house.ng.bad = "[emerg] no"
    assert said(capsys, lambda: auto("look")) == f"OK: alamat internet rumah {HOME}"
    now = snapshot(house.ng.dir)
    assert {k for k in now if now[k] != old.get(k)} == {"guard/guard.json"} and set(now) == set(old), "one part of one file, although other files are old and nginx would refuse"
    assert house.ng.reloads == n and house.known()["ip"] == HOME and banned() == [STRANGER]


@pytest.mark.parametrize("by", ["look", "ban"])
def test_a_home_that_was_blocked_before_it_was_known_is_let_in(house, capsys, by):
    house.says = ("", "offline")
    assert house.ban(HOME, STRANGER) == {} and f"{HOME} 1;" in conf(house.ng)
    house.says = (HOME, "")
    n = house.ng.reloads
    if by == "look":
        assert said(capsys, lambda: auto("look")).splitlines() == [f"OK: alamat internet rumah {HOME}", f"OK: blokir otomatis {HOME} dibuka"]
    else:
        house.record(3700)
        house.ban("192.0.2.5", "192.168.1.5")
    assert HOME not in banned() and STRANGER in banned() and f"{HOME} 1;" not in conf(house.ng) and house.ng.reloads == n + 1


def test_what_the_owner_blocked_himself_stays_blocked(house):
    ip("block", HOME)
    ip("block", "203.0.113.0/24", at=["toko"])
    old = waf.load()["ips"]
    auto("look")
    assert waf.load()["ips"] == old and f"{HOME} deny;" in conf(house.ng) and house.known()["ip"] == HOME
    assert HOME in house.ban(HOME), "and it is not blocked a second time"
    assert waf.load()["ips"] == old


@pytest.mark.parametrize(
    "says,text", [(("", "vpn"), "PERINGATAN: alamat internet rumah tidak bisa diperiksa selama VPN lain"), (("", "offline"), "PERINGATAN: alamat internet rumah tidak diketahui, karena Cloudflare")]
)
def test_a_look_says_why_it_does_not_know(house, capsys, says, text):
    house.says = says
    assert said(capsys, lambda: auto("look")).startswith(text) and house.known()["why"] == says[1]


def test_when_nginx_refuses_to_let_the_home_in_nothing_has_changed(house, capsys):
    house.says = ("", "offline")
    house.ban(HOME)
    house.says = (HOME, "")
    old = snapshot(house.ng.dir)
    house.ng.bad = "[emerg] no"
    assert "pengaturan lama dikembalikan" in refusal(capsys, lambda: auto("look")) and snapshot(house.ng.dir) == old


def test_nobody_is_asked_and_nothing_is_written_while_the_settings_are_damaged(house, capsys, monkeypatch):
    waf.STATE.write_text(waf.STATE.read_text()[:-3])
    old = snapshot(house.ng.dir)
    for f in (lambda: auto("look"), lambda: house.ban(STRANGER)):
        assert "pengaturan WAF rusak" in refusal(capsys, f)
    assert house.asked == 0 and snapshot(house.ng.dir) == old


def test_before_the_guard_is_set_up_there_is_nothing_to_look_for(ng, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setattr(homeip, "look", lambda: pytest.fail("nobody may be asked"))
    assert said(capsys, lambda: auto("look")).startswith("OK: tidak diperiksa") and not waf.STATE.exists()


# ---------------------------------------------------------------- the switch


def test_turning_it_off_deletes_the_address(house, capsys):
    auto("look")
    assert HOME in waf.STATE.read_text()
    assert said(capsys, lambda: auto("set", home="off")) == "OK: internet rumah ini tidak dikecualikan lagi, dan alamatnya dihapus"
    assert not any(HOME in x for x in snapshot(house.ng.dir).values()) and house.known() == {"on": False, "ip": "", "at": 0, "why": ""}
    assert house.ban(HOME) == {} and banned() == [HOME] and house.asked == 1
    assert said(capsys, lambda: auto("set", home="on")) == "OK: internet rumah ini tidak ikut diblokir otomatis selama alamatnya diketahui"
    assert house.known() == waf.UNASKED and waf.load()["auto"]["on"] is True
    auto("look")
    assert banned() == []
    auto("set", home="on")
    assert house.known()["ip"] == HOME, "it was on already"


def test_the_switch_does_not_come_back_by_an_answer_that_was_on_its_way(house, monkeypatch):
    def late():
        auto("set", home="off")
        return HOME, ""

    monkeypatch.setattr(homeip, "look", late)
    auto("look")
    assert house.known() == {"on": False, "ip": "", "at": 0, "why": ""} and HOME not in waf.STATE.read_text()


@pytest.mark.parametrize(
    "home",
    [
        5, [], {"on": 1}, {"on": "off"}, {"ip": 5}, {"ip": "0.0.0.0/0"}, {"ip": "203.0.113.0/24"}, {"ip": "10.0.0.1"}, {"ip": "2001:db8::1"}, {"ip": f"{HOME}\n"}, {"ip": HOME, "at": "1"},
        {"ip": HOME, "at": -5}, {"ip": HOME, "at": 10**12}, {"ip": HOME, "at": True}, {"ip": HOME, "why": "x"}, {"why": 5},
    ],
)  # fmt: skip
def test_a_file_that_was_edited_by_hand_exempts_nobody(house, home):
    d = json.loads(waf.STATE.read_text())
    d["auto"]["home"] = {"at": int(time.time()), **home} if isinstance(home, dict) else home
    waf.STATE.write_text(json.dumps(d))
    s, wrong = waf.read()
    assert waf.home_now(s, time.time())["ip"] == "" and wrong and s["auto"]["on"] and s["auto"]["limit"] == 20


def test_the_list_for_the_terminal_has_a_line_about_it(house, capsys):
    assert "home   on never" in said(capsys, lambda: waf.status(False))
    auto("look")
    assert f"home   on {HOME}" in said(capsys, lambda: waf.status(False))
    auto("set", home="off")
    assert "home   off\n" in said(capsys, lambda: waf.status(False)) + "\n"


# ---------------------------------------------------------------- in nginx


@with_nginx
def test_a_visitor_from_home_keeps_getting_in(box, monkeypatch, capsys):  # noqa: F811
    box.add("toko")
    box.answers["*"] = (200, "text/html", b"toko")
    box.start()
    says = [("", "offline")]
    monkeypatch.setattr(homeip, "look", lambda: says[0])
    ban(monkeypatch, capsys, HOME, STRANGER)
    assert [box.visit(ip=x)[0] for x in (HOME, STRANGER, OTHER)] == [403, 403, 200], "not known yet"
    says[0] = (HOME, "")
    auto("look")
    assert [box.visit(ip=x)[0] for x in (HOME, STRANGER)] == [200, 403]
    assert why(ban(monkeypatch, capsys, HOME, OTHER)) == {HOME: "home"}
    assert [box.visit(ip=x)[0] for x in (HOME, OTHER)] == [200, 403]
    waf.set_site(SimpleNamespace(name="toko", mode="block", rate=None, login=None))
    assert box.visit("/.env", ip=HOME)[0] == 403, "the rules of the WAF still hold for the home"
