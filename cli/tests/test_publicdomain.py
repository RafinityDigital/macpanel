"""`macpanel public domain|fixed|hook` against a Cloudflare on loopback (pubbox.py). The commands, the login job, and the tunnel job are the real ones."""

import fcntl
import json
import os
import re
import stat
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from pubbox import OTHER_ZONE, SECRET, TOKEN, ZONE, Box, cert

LINK = "https://dash.cloudflare.com/argotunnel?"
HERE = Path(__file__).parent
# `macpanel public ...` in a process of its own, with the folders of the box in its first argument
COMMAND = f"""
import sys
sys.path[:0] = {[str(HERE), str(HERE.parent)]!r}
import pubbox
pubbox.wire(sys.argv[1])
from labcli import cli, public
public.public(cli.build_parser().parse_args(["public", *sys.argv[2:]]))
"""


@pytest.fixture
def box(tmp_path, monkeypatch):
    b = Box(tmp_path, monkeypatch.setattr)
    yield b
    b.close()


@pytest.fixture
def ready(box, capsys):
    box.connect(capsys)
    return box


def mine(box):
    return f"{box.D.load()['tunnel']}.cfargotunnel.com"


# ---------------------------------------------------------------- domain set


@pytest.mark.parametrize(
    "state, ns, word",
    [
        ("unregistered", [], "belum terdaftar"),
        ("other", ["ns1.lain.example"], "Nameserver sekarang: ns1.lain.example"),
        ("inside", [], "bukan domain utama"),
        ("silent", [], "tidak menjawab"),
        ("offline", [], "Periksa internet Mac ini"),
    ],
)
def test_a_domain_that_is_not_at_cloudflare_is_not_stored(box, capsys, state, ns, word):
    box.ns(state, *ns)
    rc, out = box.lab(capsys, "domain", "set", "contoh.com")
    assert rc == 1 and word in out and box.info()["state"] == "none" and not (box.D.DIR / "domain.json").exists()


@pytest.mark.parametrize(
    "name", ["toko.lab", "lab", "contoh", "203.0.113.7", "", "-a.com", "a_b.com", "contoh.com/x", "https://contoh.com", "*.contoh.com", "contoh.com\nx.com", "a." * 95 + "com", "2001:db8::1"]
)
def test_names_that_can_never_work_are_refused_without_asking_the_dns(box, capsys, monkeypatch, name):
    monkeypatch.setattr(box.D.nameservers, "look_up", lambda d: pytest.fail("asked"))
    assert box.lab(capsys, "domain", "set", name)[0] != 0
    assert box.info()["domain"] == ""


@pytest.mark.parametrize("name, stored", [("contoh.co.id", "contoh.co.id"), ("contoh.biz.id", "contoh.biz.id"), (" Contoh.COM. ", "contoh.com")])
def test_a_domain_is_stored_in_one_form(box, capsys, name, stored):
    rc, out = box.lab(capsys, "domain", "set", name)
    d = box.info()
    assert rc == 0 and d["domain"] == stored and d["state"] == "login" and d["login"] == {"url": "", "expires": 0}
    assert d["nameservers"] == ["ada.ns.cloudflare.com", "bob.ns.cloudflare.com"] and d["hook"]["url"] == f"https://hook.{stored}/hook/"


def test_a_typing_error_can_be_corrected_but_a_domain_in_use_cannot_be_replaced(box, capsys):
    box.lab(capsys, "domain", "set", "contoh.co")
    box.connect(capsys)
    rc, out = box.lab(capsys, "domain", "set", "example.com")
    assert rc == 1 and "contoh.com masih dipakai" in out and box.info()["domain"] == "contoh.com"
    assert box.lab(capsys, "domain", "set", "contoh.com")[0] == 0 and box.info()["state"] == "ready", "the same domain again is only a check"


# ---------------------------------------------------------------- login


def test_login_gives_a_link_and_the_approval_brings_a_running_tunnel(box, capsys):
    box.lab(capsys, "domain", "set", "contoh.com")
    rc, out = box.lab(capsys, "domain", "login")
    link = next(ln for ln in out.splitlines() if ln.startswith(LINK))
    d = box.info()
    assert rc == 0 and d["state"] == "login" and d["login"]["url"] == link and 0 < d["login"]["expires"] - time.time() <= 900
    again = box.lab(capsys, "domain", "login")[1]
    assert link in again and sum("login" in c for c in box.calls()) == 1, "the login that waits already is given back"
    box.approve()
    assert box.until(lambda: box.info()["state"] == "ready" and box.info()["tunnel"] == {"running": True, "connected": True}), box.logs()
    assert box.until(lambda: not (box.D.DIR / "login.json").exists()) and box.info()["login"] == {"url": "", "expires": 0}
    assert re.fullmatch(r"macpanel-[0-9a-f]{6}", next(iter(box.api.tunnels.values()))) and box.ingress() == [(None, None, "http_status:404")]
    assert "sudah terhubung" in box.lab(capsys, "domain", "login")[1]


def test_cloudflared_gets_a_home_of_its_own_and_cannot_open_a_browser(ready):
    f = ready.root / "calls.jsonl"
    rows = [json.loads(ln) for ln in f.read_text().splitlines()]
    login = next(r for r in rows if "login" in r.get("argv", []))
    assert login["path"] == "/var/empty" and all(r["home"] == str(ready.D.DIR) for r in rows if "home" in r)
    assert ready.until(lambda: not (ready.D.DIR / ".cloudflared").exists())


def test_only_the_owner_can_read_the_files(ready, capsys):
    ready.lab(capsys, "fixed", "toko", "--host", "toko")
    mode = lambda p: stat.S_IMODE(p.stat().st_mode)
    assert mode(ready.D.DIR) == 0o700 and mode(ready.D.DIR.parent) == 0o700
    files = {p.name: mode(p) for p in ready.D.DIR.iterdir()}
    assert {"cert.pem", "tunnel.json", "domain.json", "config.yml", "run.json", "login.log", "tunnel.log"} <= set(files) and set(files.values()) == {0o600}, files


def test_a_login_that_nobody_approves_ends_and_can_start_again(box, capsys, monkeypatch):
    monkeypatch.setattr(box.D, "LOGIN_S", 2)
    box.lab(capsys, "domain", "set", "contoh.com")
    box.lab(capsys, "domain", "login")
    assert box.until(lambda: "15 menit" in box.info()["message"])
    assert box.info()["login"]["url"] == "" and box.info()["state"] == "login" and box.until(lambda: not box.D.running(box.D.LOGIN_LABEL))
    monkeypatch.setattr(box.D, "LOGIN_S", 900)
    assert LINK in box.lab(capsys, "domain", "login")[1] and box.info()["message"] == ""


def test_a_login_that_cloudflared_gives_up_says_so(box, capsys):
    box.lab(capsys, "domain", "set", "contoh.com")
    box.lab(capsys, "domain", "login")
    box.ctl(login="giveup")
    assert box.until(lambda: box.info()["message"] == "login tidak selesai. Mulai lagi") and box.info()["login"]["url"] == ""


@pytest.mark.parametrize(("secs", "note"), [(900, "login tidak selesai"), (-1, "15 menit")])
def test_a_link_that_no_longer_works_is_gone_before_the_reason_is_told(box, monkeypatch, secs, note):
    monkeypatch.setattr(box.D.signal, "signal", lambda *a: None)
    box.ctl(login="giveup")
    box.D.DIR.mkdir(parents=True, exist_ok=True)
    box.D.put("login.json", json.dumps({"url": LINK, "expires": int(time.time()) + secs}))
    with pytest.raises(box.D.Problem, match=note):
        box.D.approve()
    assert box.D.get("login.json")["url"] == ""


def test_removing_the_domain_cancels_the_login(box, capsys):
    box.lab(capsys, "domain", "set", "contoh.com")
    box.lab(capsys, "domain", "login")
    assert box.lab(capsys, "domain", "remove", "--yes")[0] == 0
    assert box.info()["state"] == "none" and not box.D.running(box.D.LOGIN_LABEL) and not box.D.DIR.exists() and box.api.tunnels == {}


def test_two_logins_at_the_same_time_give_the_same_link(box, capsys):
    box.lab(capsys, "domain", "set", "contoh.com")
    ps = [subprocess.Popen([sys.executable, "-c", COMMAND, str(box.root), "domain", "login"], stdout=subprocess.PIPE, text=True) for _ in range(2)]
    links = [next(ln for ln in p.communicate(timeout=30)[0].splitlines() if ln.startswith(LINK)) for p in ps]
    assert links[0] == links[1] and sum("login" in c for c in box.calls()) == 1


def login_with(box, capsys, **kw):
    box.lab(capsys, "domain", "set", "contoh.com")
    box.lab(capsys, "domain", "login")
    box.approve(**kw)
    box.until(lambda: not box.D.running(box.D.LOGIN_LABEL))
    return box.info()


@pytest.mark.parametrize("deny, word", [(set(), "(lain.com)"), ({"zone"}, "untuk domain lain.")])
def test_a_certificate_for_another_domain_is_thrown_away(box, capsys, deny, word):
    box.api.deny, _ = deny, box.api.add("www.lain.com", zone=OTHER_ZONE)
    d = login_with(box, capsys, zone=OTHER_ZONE)
    assert d["state"] == "login" and word in d["message"] and "pilih contoh.com" in d["message"]
    assert not (box.D.DIR / "cert.pem").exists() and box.api.tunnels == {}
    box.lab(capsys, "domain", "login")
    box.approve()
    assert box.until(lambda: box.info()["state"] == "ready")


def test_a_token_that_may_not_name_its_zone_is_checked_with_the_first_record(box, capsys):
    """Nothing can be proven at login then. The first name shows it: Cloudflare puts the other zone behind it. That record is deleted again."""
    box.api.deny = {"zone", "read"}
    assert login_with(box, capsys, zone=OTHER_ZONE)["state"] == "ready"
    box.api.deny = {"zone"}
    rc, out = box.lab(capsys, "fixed", "toko", "--host", "toko")
    assert rc == 1 and "toko.contoh.com.lain.com" in out and box.api.names() == []
    d = box.info()
    assert d["state"] == "broken" and d["hosts"] == [] and not box.P.conf_path("toko").exists() and box.P.read_state("toko") is None


def test_a_tunnel_that_could_not_be_made_does_not_need_another_approval(box, capsys):
    box.api.deny = {"broken"}
    d = login_with(box, capsys)
    assert d["state"] == "login" and "tunnel gagal dibuat" in d["message"] and TOKEN not in d["message"]
    box.api.deny = set()
    assert "sudah terhubung" in box.lab(capsys, "domain", "login")[1] and box.info()["state"] == "ready"
    assert sum("login" in c for c in box.calls()) == 1


def test_a_token_that_is_refused_needs_a_new_login(box, capsys):
    box.api.deny = {"create"}
    d = login_with(box, capsys)
    assert d["state"] == "login" and "menolak login" in d["message"] and not (box.D.DIR / "cert.pem").exists()


def test_launchd_that_needs_a_moment_is_not_a_login_that_has_ended(box, capsys):
    box.lab(capsys, "domain", "set", "contoh.com")
    (box.root / "launchd" / f"slow-{box.D.LOGIN_LABEL}").write_text("1.5")
    rc, out = box.lab(capsys, "domain", "login")
    assert rc == 0 and LINK in out, out


def test_a_login_that_never_starts_does_not_wait_forever(box, capsys, monkeypatch):
    monkeypatch.setattr(box.D, "START_S", 1)
    monkeypatch.setattr(box.D, "LINK_S", 60)
    box.lab(capsys, "domain", "set", "contoh.com")
    (box.root / "launchd" / f"slow-{box.D.LOGIN_LABEL}").write_text("99")
    begin = time.time()
    rc, out = box.lab(capsys, "domain", "login")
    assert rc == 1 and "Coba lagi" in out and time.time() - begin < 20


def test_launchd_that_refuses_the_login_leaves_nothing_behind(box, capsys):
    box.lab(capsys, "domain", "set", "contoh.com")
    (box.root / f"launchd/refuse-{box.D.LOGIN_LABEL}").touch()
    rc, out = box.lab(capsys, "domain", "login")
    assert rc == 1 and "Input/output error" in out and not (box.D.DIR / "login.json").exists() and not (box.D.DIR / "login.plist").exists()


# ---------------------------------------------------------------- fixed addresses


def test_a_site_opens_at_its_own_name_and_closes_again(ready, capsys):
    rc, out = ready.lab(capsys, "fixed", "toko", "--host", "Toko")
    assert rc == 0 and "https://toko.contoh.com" in out, out
    port = ready.P.read_state("toko")["port"]
    assert ready.ingress() == [("toko.contoh.com", None, f"http://127.0.0.1:{port}"), (None, None, "http_status:404")]
    assert [(r["name"], r["type"], r["content"]) for r in ready.api.records] == [("toko.contoh.com", "CNAME", mine(ready))]
    listener = ready.P.conf_path("toko").read_text()
    assert f"listen 127.0.0.1:{port};" in listener and "tailnet_only" not in listener and ready.P.GUARD_SERVER in listener
    d = json.loads(ready.lab(capsys, "domain", "status", "--json")[1])
    since = d["hosts"][0].pop("since")
    assert abs(since - time.time()) < 60
    assert d == {
        "installed": True,
        "domain": "contoh.com",
        "state": "ready",
        "message": "",
        "nameservers": ["ada.ns.cloudflare.com", "bob.ns.cloudflare.com"],
        "login": {"url": "", "expires": 0},
        "tunnel": {"running": True, "connected": True},
        "hook": {"on": False, "host": "hook", "url": "https://hook.contoh.com/hook/"},
        "hosts": [{"site": "toko", "host": "toko", "url": "https://toko.contoh.com", "ready": True}],
        "leftover": [],
    }
    s = json.loads(ready.lab(capsys, "status", "--json")[1])
    assert s["domain"]["hosts"][0]["ready"] and s["tunnels"] == [
        {
            "site": "toko",
            "active": True,
            "url": "https://toko.contoh.com",
            "port": port,
            "started": since,
            "expires": 0,
            "seconds_left": 0,
            "forever": True,
            "adjustable": False,
            "reach": True,
            "wait_since": 0,
            "kind": "fixed",
            "https": True,
            "auth": False,
            "host": "toko",
        }
    ]
    assert ready.lab(capsys, "off", "toko")[0] == 0
    assert ready.api.records == [] and ready.ingress() == [(None, None, "http_status:404")] and ready.P.names_active() == [] and not ready.P.conf_path("toko").exists()
    assert ready.info()["tunnel"]["running"]


def test_the_other_sites_stay_reachable_while_one_is_added(ready, capsys):
    """The new cloudflared is there before the old one is told to stop."""
    ready.lab(capsys, "fixed", "toko", "--host", "toko")
    ready.lab(capsys, "fixed", "blog", "--host", "catatan")
    both = ["catatan.contoh.com", "toko.contoh.com", None]
    assert ready.until(lambda: ("stop", ["toko.contoh.com", None]) in ready.events())
    ev = ready.events()
    assert ev.index(("run", both)) < ev.index(("stop", ["toko.contoh.com", None]))
    assert len({s["port"] for s in ready.P.fixed_sites().values()}) == 2 and [h["ready"] for h in ready.info()["hosts"]] == [True, True]


@pytest.mark.parametrize("host", ["", "a.b", "-a", "a-", "a_b", "a" * 64, "a b", "*", "toko\n", "hook", "tokó"])
def test_names_that_are_not_one_level_are_refused(ready, capsys, host):
    n = len(ready.api.calls)
    rc, _ = ready.lab(capsys, "fixed", "toko", f"--host={host}")
    assert (rc, len(ready.api.calls)) == ((1, n) if host != "toko\n" else (0, len(ready.api.calls)))


@pytest.mark.parametrize("site", ["panel", "db", "tidak-ada", "../x"])
def test_system_sites_and_unknown_sites_are_refused(ready, capsys, site):
    assert ready.lab(capsys, "fixed", site, "--host", "toko")[0] == 1 and ready.api.records == []


def test_a_proxy_to_an_internal_service_is_refused_before_anything_changes(ready, capsys):
    ready.site("toko", 9100)
    rc, out = ready.lab(capsys, "fixed", "toko", "--host", "toko")
    assert rc == 1 and "9100" in out and ready.api.records == [] and ready.D.load()["names"] == []


def test_a_name_belongs_to_one_site(ready, capsys):
    ready.lab(capsys, "fixed", "toko", "--host", "satu")
    rc, out = ready.lab(capsys, "fixed", "blog", "--host", "satu")
    assert rc == 1 and "sudah dipakai situs toko" in out and ready.P.read_state("blog") is None


def test_another_name_replaces_the_first(ready, capsys):
    ready.lab(capsys, "fixed", "toko", "--host", "satu")
    port = ready.P.read_state("toko")["port"]
    assert ready.lab(capsys, "fixed", "toko", "--host", "dua")[0] == 0
    assert ready.api.names() == ["dua.contoh.com"] and ready.ingress()[0] == ("dua.contoh.com", None, f"http://127.0.0.1:{port}") and ready.info()["leftover"] == []


@pytest.mark.parametrize("deny", [set(), {"read", "delete"}])
@pytest.mark.parametrize("type, content", [("A", "203.0.113.7"), ("CNAME", "lain.example"), ("CNAME", "00000009-0000-4000-8000-000000000000.cfargotunnel.com"), ("TXT", "x")])
def test_a_record_that_is_there_already_is_never_changed(ready, capsys, deny, type, content):
    before = dict(ready.api.add("toko.contoh.com", type, content))
    ready.api.deny = deny
    rc, out = ready.lab(capsys, "fixed", "toko", "--host", "toko")
    assert rc == 1 and "sudah dipakai catatan DNS lain" in out and ready.api.records == [before]
    assert ready.info()["leftover"] == [] and ready.P.read_state("toko") is None and ready.ingress() == [(None, None, "http_status:404")]
    assert any("route" in c for c in ready.calls()) is bool(deny), "when the record can be seen, Cloudflare is not even asked for another one"


def test_a_wildcard_to_another_server_is_no_obstacle_and_stays(ready, capsys):
    wild = dict(ready.api.add("*.contoh.com"))
    assert ready.lab(capsys, "fixed", "toko", "--host", "toko")[0] == 0
    assert ready.lab(capsys, "off", "toko")[0] == 0 and ready.lab(capsys, "domain", "remove", "--yes")[0] == 0
    assert ready.api.records == [wild]


def test_a_record_that_was_taken_over_by_someone_else_is_not_deleted(ready, capsys):
    ready.lab(capsys, "fixed", "toko", "--host", "toko")
    ready.api.records[0]["content"] = "lain.example"
    assert ready.lab(capsys, "off", "toko")[0] == 0
    assert ready.api.names() == ["toko.contoh.com"] and ready.info()["leftover"] == []


def test_a_record_that_cannot_be_deleted_is_reported_and_used_again(ready, capsys):
    ready.lab(capsys, "fixed", "toko", "--host", "toko")
    ready.api.deny = {"read", "delete"}
    rc, out = ready.lab(capsys, "off", "toko")
    assert rc == 0 and "toko.contoh.com belum terhapus" in out and ready.info()["leftover"] == ["toko.contoh.com"] and ready.ingress() == [(None, None, "http_status:404")]
    assert ready.lab(capsys, "fixed", "blog", "--host", "toko")[0] == 0 and ready.info()["leftover"] == []
    ready.lab(capsys, "off", "blog")
    ready.api.deny = set()
    ready.lab(capsys, "fixed", "toko", "--host", "lain")
    assert ready.api.names() == ["lain.contoh.com"] and ready.info()["leftover"] == [], "tried again with the next command"


def test_a_result_that_cannot_be_understood_is_checked(ready, capsys):
    ready.ctl(route="silent")
    assert ready.lab(capsys, "fixed", "toko", "--host", "toko")[0] == 0
    ready.api.deny = {"read"}
    rc, out = ready.lab(capsys, "fixed", "blog", "--host", "blog")
    assert rc == 1 and "tidak bisa dipastikan" in out and ready.info()["leftover"] == ["blog.contoh.com"]


def test_a_token_that_was_revoked_makes_the_login_broken_but_closes_nothing(ready, capsys):
    ready.lab(capsys, "fixed", "toko", "--host", "toko")
    ready.api.deny = {"all"}
    rc, out = ready.lab(capsys, "fixed", "blog", "--host", "blog")
    d = ready.info()
    assert rc == 1 and "Login lagi" in out and d["state"] == "broken" and d["message"] and d["hosts"][0]["ready"] and d["leftover"] == []
    ready.api.deny = set()
    tid = ready.D.load()["tunnel"]
    assert LINK in ready.lab(capsys, "domain", "login")[1]
    ready.approve()
    assert ready.until(lambda: ready.info()["state"] == "ready") and ready.D.load()["tunnel"] == tid and len(ready.api.tunnels) == 1


def test_a_tunnel_that_cloudflare_refuses_is_replaced_together_with_its_records(ready, capsys):
    ready.lab(capsys, "fixed", "toko", "--host", "toko")
    ready.lab(capsys, "hook", "on")
    ready.D.update(trouble="tunnel")
    first = mine(ready)
    assert "sudah terhubung" in ready.lab(capsys, "domain", "login")[1], "the certificate is still good"
    assert mine(ready) != first and {r["content"] for r in ready.api.records} == {mine(ready)} and ready.api.names() == ["hook.contoh.com", "toko.contoh.com"]
    assert ready.until(lambda: ready.info()["hosts"][0]["ready"]) and ready.info()["hook"]["on"]


def test_an_address_that_cannot_move_to_the_new_tunnel_is_closed(ready, capsys):
    ready.lab(capsys, "fixed", "toko", "--host", "toko")
    ready.D.update(trouble="tunnel")
    ready.api.deny = {"read", "delete"}
    ready.lab(capsys, "domain", "login")
    assert ready.until(lambda: ready.info()["state"] == "ready") and ready.info()["hosts"] == [] and ready.info()["leftover"] == ["toko.contoh.com"]
    assert not ready.P.conf_path("toko").exists()


# ---------------------------------------------------------------- one step fails


def nothing_changed(box, before):
    now = (box.api.names(), box.ingress(), sorted(box.P.fixed_sites()), sorted(p.name for p in box.P.CONF_DIR.iterdir()), box.info()["hook"]["on"], box.info()["leftover"])
    assert now == before


@pytest.fixture
def one(ready, capsys):
    """toko is open; `before` is how everything has to look after a command that failed."""
    ready.lab(capsys, "fixed", "toko", "--host", "toko")
    ready.before = (["toko.contoh.com"], ready.ingress(), ["toko"], ["public-toko.conf"], False, [])
    ready.until(lambda: ("stop", [None]) in ready.events())
    return ready


COMMANDS = [("fixed", "blog", "--host", "blog"), ("hook", "on")]


@pytest.mark.parametrize("cmd", COMMANDS, ids=["fixed", "hook"])
@pytest.mark.parametrize("how", ["invalid", "dies"])
def test_a_list_that_cloudflared_refuses_does_not_touch_the_open_site(one, capsys, cmd, how):
    pid = lambda: one.D.lc("print", f"x/{one.T.LABEL}").stdout
    before = pid()
    one.ctl(**{how: "blog.contoh.com" if cmd[0] == "fixed" else "hook.contoh.com"})
    rc, out = one.lab(capsys, *cmd)
    assert rc == 1 and "alamat ini gagal dibuka" in out, out
    nothing_changed(one, one.before)
    assert pid() == before and one.info()["hosts"][0]["ready"] and ("stop", ["toko.contoh.com", None]) not in one.events(), "the cloudflared of the open site never stopped"


def test_the_same_address_can_be_tried_again_at_once(one, capsys):
    one.ctl(dies="blog.contoh.com")
    assert one.lab(capsys, "fixed", "blog", "--host", "blog")[0] == 1
    one.ctl(dies="")
    assert one.lab(capsys, "fixed", "blog", "--host", "blog")[0] == 0 and all(h["ready"] for h in one.info()["hosts"])


def test_nginx_that_refuses_the_listener_leaves_no_record(one, capsys):
    (one.root / "nginx.err").write_text("nginx: [emerg] boom")
    rc, out = one.lab(capsys, "fixed", "blog", "--host", "blog")
    assert rc == 1 and "boom" in out
    nothing_changed(one, one.before)
    assert one.lab(capsys, "fixed", "toko", "--host", "lain")[0] == 1, "a change of name that fails keeps the first name"
    nothing_changed(one, one.before)
    assert one.info()["hosts"][0]["ready"]


def test_launchd_that_refuses_the_tunnel_leaves_no_open_site(ready, capsys):
    ready.T.stop()
    (ready.root / f"launchd/refuse-{ready.T.LABEL}").touch()
    rc, out = ready.lab(capsys, "fixed", "toko", "--host", "toko")
    assert rc == 1 and "Input/output error" in out
    assert ready.api.records == [] and ready.P.names_active() == [] and list(ready.P.CONF_DIR.iterdir()) == [] and ready.info()["leftover"] == []
    (ready.root / f"launchd/refuse-{ready.T.LABEL}").unlink()
    assert ready.lab(capsys, "fixed", "toko", "--host", "toko")[0] == 0 and ready.info()["hosts"][0]["ready"]


def test_a_command_that_is_stopped_halfway_is_undone(one, capsys, monkeypatch):
    real, seen = one.T.settle, []

    def stop(sha):
        if seen:
            return real(sha)
        seen.append(sha)
        raise KeyboardInterrupt

    monkeypatch.setattr(one.T, "settle", stop)
    with pytest.raises(KeyboardInterrupt):
        one.P.fixed(SimpleNamespace(name="blog", host="blog"))
    nothing_changed(one, one.before)


def test_the_panel_that_stops_waiting_leaves_nothing_half_open(one):
    """The panel sends SIGTERM when its time limit is over."""
    one.ctl(offline=True)  # so the command waits for the new cloudflared
    p = subprocess.Popen([sys.executable, "-c", COMMAND, str(one.root), "fixed", "blog", "--host", "blog"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    assert one.until(lambda: "blog.contoh.com" in one.T.text())
    p.terminate()
    assert p.wait(timeout=30) == 143
    one.ctl(offline=False)
    nothing_changed(one, one.before)
    assert one.until(lambda: one.info()["hosts"][0]["ready"])


def test_a_command_that_was_killed_leaves_a_name_that_is_cleaned_up_later(one, capsys):
    one.D.route("blog.contoh.com")  # killed right after this
    assert one.info()["leftover"] == ["blog.contoh.com"]
    one.lab(capsys, "hook", "off")
    assert one.info()["leftover"] == [] and one.api.names() == ["toko.contoh.com"]


def test_without_internet_the_address_is_kept_and_the_user_is_told(ready, capsys):
    ready.ctl(offline=True)
    rc, out = ready.lab(capsys, "fixed", "toko", "--host", "toko")
    assert rc == 0 and "belum terhubung" in out
    d = ready.info()
    assert d["tunnel"] == {"running": True, "connected": False} and d["hosts"][0]["ready"] is False
    ready.ctl(offline=False)
    assert ready.info()["hosts"][0]["ready"]


def test_two_sites_at_the_same_time(ready):
    ps = [subprocess.Popen([sys.executable, "-c", COMMAND, str(ready.root), "fixed", n, "--host", n]) for n in ("toko", "blog", "api")]
    assert [p.wait(timeout=60) for p in ps] == [0, 0, 0]
    assert len({s["port"] for s in ready.P.fixed_sites().values()}) == 3 and len(ready.ingress()) == 4 and all(h["ready"] for h in ready.info()["hosts"])


# ---------------------------------------------------------------- webhook


def test_the_webhook_address_forwards_one_path_only(ready, capsys):
    rc, out = ready.lab(capsys, "hook", "on")
    assert rc == 0 and "https://hook.contoh.com/hook/" in out and ready.info()["hook"]["on"]
    assert ready.ingress() == [("hook.contoh.com", "^/hook/[a-z0-9-]+$", "http://127.0.0.1:9101"), (None, None, "http_status:404")]
    assert ready.lab(capsys, "hook", "on")[0] == 0
    assert ready.lab(capsys, "hook", "off")[0] == 0 and ready.api.records == [] and ready.ingress() == [(None, None, "http_status:404")] and not ready.info()["hook"]["on"]


# ---------------------------------------------------------------- life of a site


def test_the_temporary_address_gives_way_but_not_the_other_way_around(ready, capsys):
    ready.P.write_state("toko", {"port": 8450, "started": int(time.time()), "expires": int(time.time()) + 600, "url": "https://a-b.trycloudflare.com", "live": True})
    (ready.root / "temp-toko").touch()
    row = ready.P.status_rows()[0]
    assert row["kind"] == "temp" and row["host"] == "" and row["url"] == "https://a-b.trycloudflare.com" and row["adjustable"], "a state without `kind` is a temporary address"
    assert ready.lab(capsys, "fixed", "toko", "--host", "toko")[0] == 0 and not (ready.root / "temp-toko").exists()
    rc, out = ready.lab(capsys, "on", "toko")
    assert rc == 1 and "https://toko.contoh.com" in out and ready.info()["hosts"][0]["ready"]
    assert ready.lab(capsys, "ttl", "toko", "60")[0] == 1


def test_a_temporary_address_that_is_still_starting_does_not_undo_the_fixed_one(ready, capsys, monkeypatch):
    """`on` waits for its address while `fixed` closes it. It then cleaned up what `fixed` had just made."""
    ok = subprocess.CompletedProcess((), 0, "", "")

    def start(name, port):
        (ready.root / f"temp-{name}").touch()
        return ok

    monkeypatch.setattr(ready.P, "start_job", start)
    real, went = ready.P.time.sleep, []

    def sleep(s):
        if s == 0.5 and not went:
            went.append(1)
            ready.P.fixed(SimpleNamespace(name="toko", host="toko"))
        else:
            real(min(s, 0.1))

    monkeypatch.setattr(ready.P.time, "sleep", sleep)
    rc, out = ready.lab(capsys, "on", "toko")
    assert rc == 1 and "alamat tetap https://toko.contoh.com" in out and ready.info()["hosts"][0]["ready"] and ready.P.conf_path("toko").exists()


def test_two_sites_that_are_opened_at_once_get_their_own_port(ready):
    """The listener is written before the state. Another command that looked in between chose the same port, and one site appeared at the address of the other."""
    assert ready.P.listen("toko") != ready.P.listen("blog")


def pause(box, name="toko"):
    (box.root / f"sites/{name}.conf").rename(box.root / f"sites/{name}.conf.disabled")


def test_a_paused_site_shows_nothing_and_comes_back_with_its_name(one, capsys):
    port = one.P.read_state("toko")["port"]
    assert one.lab(capsys, "off", "toko", "--pause")[0] == 0
    pause(one)
    assert one.ingress() == [(None, None, "http_status:404")] and not one.P.conf_path("toko").exists() and one.api.names() == ["toko.contoh.com"]
    d = one.info()
    assert d["hosts"][0]["ready"] is False and d["leftover"] == [] and one.P.waiting("toko") and one.P.status_rows()[0]["active"] is False
    one.lab(capsys, "resume")
    assert one.P.waiting("toko"), "it is still paused"
    one.lab(capsys, "fixed", "blog", "--host", "blog")
    assert one.P.read_state("blog")["port"] != port
    (one.root / "sites/toko.conf.disabled").rename(one.root / "sites/toko.conf")
    assert "dinyalakan lagi" in one.lab(capsys, "resume")[1] and one.P.read_state("toko")["port"] == port and all(h["ready"] for h in one.info()["hosts"])


def test_the_https_switch_stays_as_it_was_through_every_way_of_opening(one, capsys, monkeypatch):
    """The listener is written anew each time; the tunnel is left alone while only the switch or the version of MacPanel changes."""
    from labcli import nginx

    (one.root / "nginx.conf").write_text(f"http {{\n    include {one.root}/nginx/sites/*.conf;\n}}\n")
    monkeypatch.setattr(nginx, "nginx_test", lambda: SimpleNamespace(returncode=0, stdout="", stderr=""))
    monkeypatch.setattr(nginx, "reload_error", lambda: "")
    f = one.P.conf_path("toko")
    forced = lambda: "return 307 https://" in f.read_text()
    assert forced()
    ran = one.events()
    f.write_text(one.P.build_conf("toko", one.P.listens_on("toko"), (one.P.SITES / "toko.conf").read_text(), False))  # as 1.9.0 left it
    assert one.P.renew() == "" and forced()
    assert one.lab(capsys, "https", "toko", "off")[0] == 0 and not forced()
    assert one.events() == ran, "no new cloudflared"
    assert one.lab(capsys, "off", "toko", "--pause")[0] == 0 and not f.exists()
    assert one.lab(capsys, "resume")[0] == 0 and not forced()
    assert one.lab(capsys, "off", "toko")[0] == 0 and one.P.plain_sites() == {"toko"}
    assert one.lab(capsys, "fixed", "toko", "--host", "belanja")[0] == 0 and not forced()
    assert one.lab(capsys, "https", "toko", "on")[0] == 0 and forced()
    monkeypatch.setattr(one.D, "WAIT_S", 0.2)
    with (one.D.DIR.parent / "domain.lock").open("w") as f2:  # another `macpanel public` is at work
        fcntl.flock(f2, fcntl.LOCK_EX)
        rc, out = one.lab(capsys, "https", "toko", "off")
    assert rc == 1 and "perintah lain sedang mengubah alamat tetap" in out and forced() and one.P.plain_sites() == set()


def test_pausing_a_site_in_the_panel_pauses_its_address_too(one, capsys, monkeypatch):
    """`macpanel site disable` and `enable`; `remove` closes for good."""
    from labcli import site

    ok = lambda: subprocess.CompletedProcess((), 0, "", "")
    said = []

    def sh(cmd):
        said.append(cmd[1:])
        return subprocess.CompletedProcess(cmd, *one.lab(capsys, *cmd[2:]), "")

    for k, v in {"SITES_DIR": one.root / "sites", "nginx_test": ok, "reload_error": lambda: "", "sh": sh, "stream": lambda cmd: 0}.items():
        monkeypatch.setattr(site, k, v)
    monkeypatch.setattr(site.waf, "refresh", lambda: None)
    site.site_toggle("toko", False)
    assert said == [["public", "off", "toko", "--pause"]] and one.P.waiting("toko") and one.ingress() == [(None, None, "http_status:404")]
    site.site_toggle("toko", True)
    assert said[1:] == [["public", "resume"]] and one.info()["hosts"][0]["ready"] and "PERINGATAN" not in capsys.readouterr().err
    site.site_toggle("blog", False)
    site.site_toggle("blog", True)
    assert said[2:] == [["public", "off", "blog"]], "a site without a fixed address: as before"
    monkeypatch.setattr(site.waf, "forget", lambda n: None)
    monkeypatch.setattr(site.deployhist, "forget", lambda n: None)
    site.site_remove("toko")
    assert one.api.records == [] and one.info()["hosts"] == []


def test_a_reload_of_nginx_follows_the_site(one, capsys):
    """`macpanel nginx reload` calls sync(): new protection applies, a paused site waits, a site that may not be public or is gone is closed with its record."""
    f = one.root / "sites/toko.conf"
    f.write_text(f.read_text().replace("location / {", 'auth_basic "x"; location / {'))
    one.P.sync()
    assert 'auth_basic "x"' in one.P.conf_path("toko").read_text() and one.info()["hosts"][0]["ready"]
    pause(one)
    one.P.sync()
    assert one.P.waiting("toko") and "dijeda" in capsys.readouterr().out
    (one.root / "sites/toko.conf.disabled").rename(f)
    one.lab(capsys, "resume")
    assert one.info()["hosts"][0]["ready"]
    f.unlink()
    one.P.sync()
    assert one.info()["hosts"] == [] and one.api.records == [] and one.P.names_active() == []


def test_a_paused_site_that_may_not_be_public_anymore_does_not_come_back(one, capsys):
    one.lab(capsys, "off", "toko", "--pause")
    one.site("toko", 9100)
    one.lab(capsys, "resume")
    assert one.info()["hosts"] == [] and one.api.records == []


def test_resume_leaves_a_tunnel_that_runs_alone(one, capsys):
    ev, calls = one.events(), len(one.api.calls)
    assert one.lab(capsys, "resume") == (0, "") and one.events() == ev and len(one.api.calls) == calls


def test_resume_starts_the_tunnel_when_its_job_is_gone(one, capsys):
    one.D.lc("bootout", f"gui/0/{one.T.LABEL}")
    assert one.info()["tunnel"] == {"running": False, "connected": False} and one.info()["hosts"][0]["ready"] is False
    one.lab(capsys, "resume")
    assert one.until(lambda: one.info()["hosts"][0]["ready"])


def test_after_a_restart_of_the_mac_launchd_starts_the_tunnel_itself(one):
    import plistlib

    d = plistlib.loads(one.T.plist().read_bytes())
    assert one.T.plist().parent == one.T.AGENTS and d["KeepAlive"] is True and d["RunAtLoad"] is True and d["ProgramArguments"][1:] == ["public", "_tunnel"] and "ProcessType" not in d


def test_off_all_closes_both_kinds_and_stops_the_tunnel(one, capsys):
    one.lab(capsys, "hook", "on")
    one.P.write_state("blog", {"port": 8470, "started": int(time.time()), "expires": 0, "url": "https://a-b.trycloudflare.com", "live": True})
    (one.root / "temp-blog").touch()
    rc, out = one.lab(capsys, "off", "--all")
    d = one.info()
    assert rc == 0 and "2 tunnel" in out and one.P.names_active() == [] and not (one.root / "temp-blog").exists() and one.api.records == []
    assert d["state"] == "ready" and d["tunnel"]["running"] is False and d["hook"]["on"] is False and not one.T.plist().exists()
    one.lab(capsys, "resume")
    assert not one.T.plist().exists(), "nothing is open, so nothing starts"
    assert one.lab(capsys, "fixed", "toko", "--host", "toko")[0] == 0 and one.info()["hosts"][0]["ready"]


def test_closing_works_after_the_app_was_removed(one, capsys):
    (one.root / "cloudflared").unlink()
    assert one.info()["installed"] is False
    assert one.lab(capsys, "off", "toko")[0] == 0 and one.api.records == [] and not one.D.running(one.T.LABEL)
    assert one.lab(capsys, "fixed", "toko", "--host", "toko")[0] == 1
    assert one.lab(capsys, "domain", "remove", "--yes")[0] == 0 and one.api.tunnels == {}


def test_a_list_that_cannot_be_applied_never_keeps_a_closed_site_open(one, capsys):
    """Closing is a promise: when cloudflared refuses the shorter list, the old one may not go on."""
    one.lab(capsys, "fixed", "blog", "--host", "blog")
    one.ctl(invalid="http_status")
    assert one.lab(capsys, "off", "toko")[0] == 0
    assert "toko.contoh.com" not in one.T.text() and one.until(lambda: one.events()[-1] == ("run", ["blog.contoh.com", None])), one.events()


# ---------------------------------------------------------------- the end of a domain


def test_removing_the_domain_takes_everything_of_ours(one, capsys):
    one.lab(capsys, "hook", "on")
    foreign = dict(one.api.add("www.contoh.com"))
    assert one.lab(capsys, "domain", "remove")[0] == 1 and one.info()["state"] == "ready"
    rc, out = one.lab(capsys, "domain", "remove", "--yes")
    assert rc == 0 and "masih ada" not in out and one.api.records == [foreign] and one.api.tunnels == {}
    assert not one.D.DIR.exists() and not one.T.plist().exists() and one.info()["state"] == "none" and one.P.names_active() == [] and not one.D.running(one.T.LABEL)
    assert "tidak ada domain" in one.lab(capsys, "domain", "remove", "--yes")[1]


def test_what_may_not_be_deleted_is_reported(one, capsys):
    one.api.deny = {"delete"}
    name = next(iter(one.api.tunnels.values()))
    rc, out = one.lab(capsys, "domain", "remove", "--yes")
    assert rc == 0 and "PERINGATAN: toko.contoh.com masih ada" in out and f"tunnel {name} masih ada" in out and one.info()["state"] == "none"


def test_without_internet_the_sites_close_and_the_credentials_stay_for_another_try(one, capsys):
    one.api.down = True
    rc, out = one.lab(capsys, "domain", "remove", "--yes")
    assert rc == 1 and "sudah ditutup" in out and one.info()["hosts"] == [] and one.info()["leftover"] == ["toko.contoh.com"] and not one.D.running(one.T.LABEL)
    one.api.down = False
    assert one.lab(capsys, "domain", "remove", "--yes")[0] == 0 and one.api.records == [] and one.api.tunnels == {}


# ---------------------------------------------------------------- damaged and edited files


@pytest.mark.parametrize(
    "text", ["", "{", "[]", "null", '{"domain": 5}', '{"domain": "toko.lab/x"}', '{"domain": "contoh.com", "tunnel": ["x"], "names": "x", "hook": "on", "old": 5, "trouble": 1, "nameservers": {}}']
)
def test_damaged_settings_never_break_the_status_and_can_be_removed(one, capsys, text):
    (one.D.DIR / "domain.json").write_text(text)
    s = json.loads(one.lab(capsys, "status", "--json")[1])
    assert s["domain"]["state"] in ("broken", "login") and (s["domain"]["message"] or s["domain"]["state"] == "login")
    assert one.lab(capsys, "fixed", "blog", "--host", "blog")[0] == 1
    assert one.lab(capsys, "domain", "remove", "--yes")[0] == 0, one.out[-500:]
    assert one.api.records == [] and one.api.tunnels == {} and one.info()["state"] == "none" and not one.D.running(one.T.LABEL)


@pytest.mark.parametrize("change", [{"host": "a.b"}, {"host": 5}, {"port": 9100}, {"port": "8450"}, {"port": 443}, {"host": "hook"}, {"kind": "x"}])
def test_an_edited_site_state_never_reaches_the_tunnel(one, capsys, change):
    one.P.write_state("toko", {**one.P.read_state("toko"), **change})
    one.P.status_rows()
    one.lab(capsys, "resume")
    assert not any("9100" in s or "443" in s for _, _, s in one.ingress()) and all(h in (None, "toko.contoh.com") for h, _, _ in one.ingress())
    assert one.lab(capsys, "off", "toko")[0] == 0 and one.ingress() == [(None, None, "http_status:404")] and one.api.names() == [], one.out


def test_a_damaged_site_state_is_closed_and_its_port_is_not_given_to_another(one, capsys):
    port = one.P.read_state("toko")["port"]
    one.P.state_path("toko").write_text("{")
    listener = one.P.conf_path("toko").read_text()
    one.P.conf_path("toko").unlink()
    assert one.P.pick_port() != port, "toko.contoh.com still leads to that port"
    one.P.conf_path("toko").write_text(listener)
    one.P.status_rows()
    assert one.ingress() == [(None, None, "http_status:404")] and not one.P.conf_path("toko").exists()


@pytest.mark.parametrize("name", ["cert.pem", "tunnel.json"])
def test_lost_credentials_are_reported_as_broken(one, capsys, name):
    (one.D.DIR / name).unlink()
    d = one.info()
    assert d["state"] == "broken" and "Login lagi" in d["message"]
    assert one.lab(capsys, "fixed", "blog", "--host", "blog")[0] == 1


@pytest.mark.parametrize("text", ["", "x", cert().replace("ARGO", "ERGO"), cert() + cert(), cert(zone="../../x"), cert(token="a b" * 9), cert(token="a\r\nX-Evil: 1" * 3)])
def test_only_a_proper_certificate_is_used(box, text):
    box.D.put("cert.pem", text)
    assert box.D.read_cert() is None


# ---------------------------------------------------------------- secrets


def test_the_token_and_the_secret_appear_nowhere(ready, capsys):
    b = ready
    b.lab(capsys, "fixed", "toko", "--host", "toko")
    b.api.deny = {"broken", "delete"}
    b.lab(capsys, "hook", "on")
    b.lab(capsys, "off", "toko")
    b.D.update(trouble="tunnel")
    b.lab(capsys, "domain", "login")
    b.lab(capsys, "domain", "status")
    b.lab(capsys, "status", "--json")
    kept = {p.name: p.read_text(errors="replace") for p in [*b.D.DIR.iterdir(), *b.D.DIR.parent.glob("*"), *b.T.AGENTS.iterdir()] if p.is_file() and p.name not in ("cert.pem", "tunnel.json")}
    assert {"domain.json", "config.yml", "login.log"} <= set(kept) and "internal error …" in b.out + kept["login.log"], "the server did send the token back in an error"
    calls = (b.root / "calls.jsonl").read_text()
    for s in (TOKEN, SECRET):
        assert s not in b.out and s not in calls and not [n for n, t in kept.items() if s in t]
    b.lab(capsys, "domain", "remove", "--yes")
    assert TOKEN not in b.out and SECRET not in b.out


def test_the_token_does_not_follow_a_redirect(box):
    import http.server
    import socketserver
    import threading

    seen = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append((self.path, self.headers.get("Authorization")))
            self.send_response(302)
            self.send_header("Location", "/lain")
            self.end_headers()

        def log_message(self, *a):
            pass

    with socketserver.TCPServer(("127.0.0.1", 0), H) as s:
        threading.Thread(target=s.serve_forever, daemon=True).start()
        box.D.API = f"http://127.0.0.1:{s.server_address[1]}"
        with pytest.raises(box.D.ApiError) as e:
            box.D.api("GET", "zones/x", {"token": TOKEN})
        s.shutdown()
    assert [p for p, _ in seen] == ["/zones/x"] and TOKEN not in repr(e.value) and e.value.__cause__ is None


def test_credentials_are_in_no_backup_list(tmp_path, monkeypatch):
    """The plain archive is not encrypted. The credentials are in neither list: after a restore one login is enough."""
    from labcli import restore

    monkeypatch.setattr(restore, "CRED", tmp_path)
    monkeypatch.setattr(restore, "LAUNCH", tmp_path / "agents")
    monkeypatch.setattr(restore, "ETC", tmp_path / "etc")
    d = tmp_path / "public/domain"
    d.mkdir(parents=True)
    for n in ("cert.pem", "tunnel.json", "domain.json"):
        (d / n).write_text("x")
    assert not [p for p in [*restore.plain_files()[0], *restore.plain_files()[1], *restore.secret_files()] if "public" in str(p)]
    assert "macminiops/public" not in (Path(restore.__file__).parents[1] / "backup.sh").read_text()


def test_the_link_survives_the_secret_filter_of_the_panel(box, capsys):
    box.lab(capsys, "domain", "set", "contoh.com")
    box.lab(capsys, "domain", "login")
    text = box.lab(capsys, "domain", "status", "--json")[1]
    assert re.sub(r"[A-Za-z0-9_\-]{40,}", "[disamarkan]", text) == text and json.loads(text)["login"]["url"].startswith(LINK) and ZONE not in text


# ---------------------------------------------------------------- the process of the tunnel


def test_a_cloudflared_that_ends_is_started_again(one):
    last = lambda: [d["pid"] for d in map(json.loads, (one.root / "calls.jsonl").read_text().splitlines()) if "run" in d][-1]
    pid = last()
    os.kill(pid, 9)
    assert one.until(lambda: last() != pid and one.info()["hosts"][0]["ready"])


def test_a_refused_tunnel_is_reported_after_a_while(one, monkeypatch):
    one.ctl(offline=True, denied=True)
    one.D.lc("bootout", f"gui/0/{one.T.LABEL}")
    one.T.start()
    assert one.until(lambda: one.info()["state"] == "broken", 20) and "menolak kredensial tunnel" in one.info()["message"]


def test_a_job_without_settings_removes_itself(one):
    one.D.lc("bootout", f"gui/0/{one.T.LABEL}")
    (one.D.DIR / "config.yml").unlink()
    one.D.lc("bootstrap", "gui/0", str(one.T.plist()))
    assert one.until(lambda: not one.T.plist().exists() and one.D.lc("print", f"gui/0/{one.T.LABEL}").returncode)


def test_the_job_ends_with_its_cloudflared(one):
    one.T.stop()
    assert one.events()[-1][0] == "stop"


# ---------------------------------------------------------------- the real cloudflared

REAL = Path(os.environ.get("MACPANEL_BREW_PREFIX", "/opt/homebrew")) / "bin/cloudflared"


@pytest.mark.skipif(not REAL.exists(), reason="cloudflared is not installed")
def test_the_real_cloudflared_accepts_the_list_and_chooses_the_right_service(box, monkeypatch):
    """No account and no network: `ingress validate` and `ingress rule` only read the file."""
    monkeypatch.setattr(box.D, "CLOUDFLARED", str(REAL))
    routes = [("toko.contoh.com", 8450, None), ("blog.contoh.com", 8451, None), ("hook.contoh.com", 9101, box.T.HOOK_PATH)]
    box.D.put("config.yml", box.T.render("00000001-0000-4000-8000-000000000000", routes))
    f = box.D.DIR / "config.yml"
    assert box.T.validate(f) == ""

    def goes(url):
        r = subprocess.run([str(REAL), "tunnel", "--config", str(f), "ingress", "rule", url], env=box.D.child_env(), capture_output=True, text=True, timeout=30)
        return re.search(r"service: (\S+)", r.stdout)[1]

    want = {
        "https://toko.contoh.com/": "http://127.0.0.1:8450",
        "https://toko.contoh.com/hook/x": "http://127.0.0.1:8450",
        "https://blog.contoh.com/a/b?c=d": "http://127.0.0.1:8451",
        "https://hook.contoh.com/hook/x": "http://127.0.0.1:9101",
        "https://hook.contoh.com/hook/toko-2": "http://127.0.0.1:9101",
    }
    want |= {f"https://hook.contoh.com{p}": "http_status:404" for p in ("/", "/hook/", "/hook/x/y", "/hook/x/", "/api/sites", "/hook/X", "/x/hook/a", "/hook/x%0a", "/hook/x/../../api", "/hook/..")}
    want |= {u: "http_status:404" for u in ("https://lain.contoh.com/", "https://contoh.com/", "https://x.toko.contoh.com/", "https://toko.contoh.com.lain.com/", "https://asing.example/hook/x")}
    assert {u: goes(u) for u in want} == want
    box.D.put("config.yml", json.dumps({"ingress": [{"hostname": "a.contoh.com", "service": "http://127.0.0.1:1"}]}))
    assert box.T.validate(f) != ""
