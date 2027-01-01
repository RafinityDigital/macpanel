"""macpanel waf: the settings, the generated nginx files, and what a real nginx makes of them (skipped where nginx is not installed)."""

import json
import os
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


def ip(act, addr, note="", at=None):
    waf.set_ip(SimpleNamespace(what=act, ip=addr, note=note, site=at))


def rule(kind, value, at=None, only=False, what="add"):
    waf.set_rule(SimpleNamespace(what=what, kind=kind, value=value, only=only, note="", site=at))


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
    for rel, notes in (("nginx.conf", (waf.NOTE_LOGS, waf.NOTE_HTTP)), ("nginx.conf", (waf.NOTE_LOGS,)), ("snippets/tailnet_only.conf", (waf.NOTE_SERVER,))):
        now = old = (repo / rel).read_text().replace("__ROOT__/server/nginx", str(ng.dir))
        for note in notes:
            assert note in old
            old = re.sub(rf"^ *{re.escape(note)}\n.*\n", "", old, flags=re.M)
        (ng.dir / rel).write_text(old)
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


@pytest.mark.parametrize("fails_at", range(1, 8))
def test_a_full_disk_leaves_everything_as_it_was(ng, monkeypatch, fails_at):
    """Going back wrote the old text again, for which a full disk has no room either: http.conf stayed new, next to an old server.conf."""
    (ng.dir / "snippets/devices.conf").write_text("allow 127.0.0.1;\ndeny all;\n")
    (ng.dir / "sites/khusus.conf").write_text(OWN_LIST % ng.dir)
    site("toko", mode="block")
    (ng.dir / "sites/khusus.conf").write_text(OWN_LIST % ng.dir)
    (ng.guard / "server.conf").write_text("# older\n")
    bak = lambda: {k: v for k, v in snapshot(ng.dir).items() if ".bak-" not in k}
    old, n, real_open = bak(), 0, Path.open

    def full(self, mode="r", *a, **k):
        nonlocal n
        if "w" in mode and self.name.endswith(".tmp"):
            n += 1
            if n >= fails_at:
                raise OSError(28, "No space left on device")
        return real_open(self, mode, *a, **k)

    with monkeypatch.context() as m:
        m.setattr(Path, "open", full)
        if fails_at < 7:  # six files are written
            with pytest.raises(SystemExit):
                ip("block", "203.0.113.7")
            assert bak() == old
            return
        ip("block", "203.0.113.7")
    assert not [f for f in ng.dir.rglob(".*") if f.name != ".lock"], "nothing is left behind"


def test_a_damaged_settings_file_is_kept(ng):
    """One wrong comma from an editor, and the next change wrote an empty list over all blocks."""
    ip("block", "203.0.113.7")
    broken = waf.STATE.read_text()[:-3]
    waf.STATE.write_text(broken)
    ip("block", "203.0.113.8")
    assert [f.read_text() for f in ng.guard.glob("guard.json.rusak-*")] == [broken]
    ip("block", "203.0.113.9")
    assert len(list(ng.guard.glob("guard.json.rusak-*"))) == 1


def told(capsys):
    capsys.readouterr()
    waf.status(True)
    return json.loads(capsys.readouterr().out)["damaged"]


def test_a_damaged_settings_file_is_reported_until_the_list_is_filled_again(ng, capsys):
    ip("block", "203.0.113.7")
    assert told(capsys) == ""
    http = (ng.guard / "http.conf").read_text()
    waf.STATE.write_text(broken := waf.STATE.read_text()[:-3])
    copy = told(capsys)
    assert Path(copy).read_text() == broken and Path(copy).parent == ng.guard and told(capsys) == copy
    assert waf.STATE.read_text() == broken and (ng.guard / "http.conf").read_text() == http, "looking changes nothing: nginx goes on with the old list"
    assert waf.install() == ""
    site("toko", mode="block")
    assert told(capsys) == copy, "an update or another setting is not the list"
    ip("block", "203.0.113.8")
    assert told(capsys) == "" and [x["ip"] for x in waf.load()["ips"]] == ["203.0.113.8"] and Path(copy).exists()
    waf.STATE.write_text("")
    os.utime(waf.STATE, (1798131600, 1798131600))
    rule("ua", "AhrefsBot")
    second = told(capsys)
    assert second and Path(second).read_text() == "", "found by the very change that starts the new list: nobody has seen it yet"
    rule("path", "/admin")
    assert told(capsys) == "" and len(waf.load()["blocks"]) == 2


WRONG = [None, True, 5, 1.5, float("inf"), "teks", "", ["toko"], [], [[]], {"a": 1}, {}, "\ud800", 10**30]


def settings():
    """Every part, with two entries where there can be more."""
    return {
        "sites": {"toko": {"mode": "block", "rate": 10, "login": True}, "blog": {"mode": "off", "rate": 0, "login": False}},
        "ips": [{"ip": "203.0.113.7", "act": "deny", "sites": ["toko"], "note": "pemindai", "at": 5}, {"ip": "198.51.100.0/24", "act": "allow", "sites": [], "note": "", "at": 6}],
        "blocks": [{**waf.block("country", "ID", True), "sites": ["toko"], "note": "a", "at": 7}, {**waf.block("ua", "AhrefsBot"), "sites": [], "note": "", "at": 8}],
        "pages": {"toko": {"maint": True, "note": "nanti", "html": {"404": "<p>x</p>", "503": "<p>y</p>"}}, "blog": {"maint": False, "note": "", "html": {}}},
        "auto": {
            "on": False,
            "limit": 50,
            "bans": [
                {"ip": "203.0.113.8", "at": 1798131600, "until": 1798135200, "again": True, "why": "login", "sites": ["toko"]},
                {"ip": "2001:db8:1:2::/64", "at": 1798131600, "until": 1798218000, "again": False, "why": "secret", "sites": ["blog"]},
            ],
        },
        "lists": {"on": True, "sources": ["spamhaus", "cins"], "home": ["203.0.113.9", "2001:db8:1:3::/64"]},
        "damaged": "",
    }


def places(v, path=()):
    """The path of every value in the settings, the whole file first."""
    yield path
    for k, x in v.items() if isinstance(v, dict) else enumerate(v) if isinstance(v, list) else ():
        yield from places(x, (*path, k))


def without_place(v, path):
    """What else has to survive when the value at this path is wrong: everything next to it."""
    return {p: x for p, x in leaves(v).items() if p[: len(path)] != path}


def leaves(v, path=()):
    if isinstance(v, (dict, list)):
        return {p: x for k, y in (v.items() if isinstance(v, dict) else enumerate(v)) for p, x in leaves(y, (*path, k)).items()}
    return {path: v}


def named(s):
    """Lists by their own name, so that an entry that is gone does not move the others."""
    lists = {**s["lists"], **{k: dict.fromkeys(s["lists"][k], True) for k in ("sources", "home")}}
    bans = {**s["auto"], "bans": {x["ip"]: x for x in s["auto"]["bans"]}}
    return {**s, "ips": {x["ip"]: x for x in s["ips"]}, "blocks": {x["value"]: x for x in s["blocks"]}, "auto": bans, "lists": lists}


NAMES = {"ips": ["203.0.113.7", "198.51.100.0/24"], "blocks": ["ID", "AhrefsBot"]}
BANS = ["203.0.113.8", "2001:db8:1:2::/64"]
WHOLE = ("ip", "act", "sites", "kind", "value")  # without one of these an entry says nothing that can be used
SPOTS = list(places(settings()))


@pytest.mark.parametrize("path", SPOTS, ids=lambda p: ".".join(map(str, p)) or "the file")
def test_a_value_of_the_wrong_kind_costs_only_itself(ng, capsys, path):
    """`"ips": 5` stopped `macpanel waf status` with a TypeError, and with that the whole page."""
    waf.DIR.mkdir()
    good = settings()
    old = good
    for k in path:
        old = old[k]
    for n, bad in enumerate(WRONG):
        if type(bad) is type(old) and not (isinstance(bad, str) and bad == "\ud800"):
            continue
        d = settings()
        if path:
            at = d
            for k in path[:-1]:
                at = at[k]
            at[path[-1]] = bad
        else:
            d = bad
        text = json.dumps(d)
        waf.STATE.write_text(text)
        os.utime(waf.STATE, (1798131600 + n, 1798131600 + n))
        s, copy = waf.load(), told(capsys)
        assert copy or path[-1:] == ("id",), f"{path} = {bad!r} is not reported"  # the id is worked out again
        if copy:
            assert Path(copy).read_text() == text and waf.STATE.read_text() == text
        spot = path
        if path and path[0] in NAMES and len(path) > 1:
            spot = (path[0], NAMES[path[0]][path[1]], *path[2:])
            spot = spot[:2] if len(path) > 2 and path[2] in WHOLE else spot
        if path[:2] == ("auto", "bans") and len(path) > 2:
            spot = ("auto", "bans", BANS[path[2]], *path[3:])
            spot = spot[:3] if path[3:4] in (("ip",), ("at",), ("until",)) else spot  # where and why is only for people to read
        if path[:1] == ("lists",) and len(path) > 2:
            spot = (*path[:2], good["lists"][path[1]][path[2]])
        elif path == ("lists", "sources"):
            spot = ("lists",)  # without a source there is nothing to use, and another one is not chosen for the owner
        have = leaves(named(s))
        for p, x in without_place(named(good), spot).items():
            assert p == ("damaged",) or have.get(p) == x, f"{path} = {bad!r}: {p} was lost"
        conf = waf.http_conf(s)
        assert "teks" not in conf and "None" not in conf and "{'" not in conf and "['" not in conf
        conf.encode()
        waf.install()
        assert waf.read()[1] is False, "the file is whole again after the next change"
        for f in ng.guard.glob("guard.json*"):
            f.unlink()


@pytest.mark.parametrize(
    "bad", [{"sites": ["toko", 7]}, {"sites": "toko"}, {"sites": {"toko": 1}}, {"sites": None}, {"act": "lain"}, {"ip": "203.0.113.7;"}, {"ip": 3405803783}, {"note": ["a"]}, {"at": -1}, {"at": 1e999}]
)
def test_an_entry_with_a_wrong_part_never_blocks_more(ng, bad):
    waf.DIR.mkdir()
    waf.STATE.write_text(json.dumps({"ips": [{"ip": "203.0.113.7", "act": "allow", "sites": ["toko"], "note": "a", "at": 5} | bad]}))
    got = waf.load()["ips"]
    assert got in ([], [{"ip": "203.0.113.7", "act": "allow", "sites": ["toko"], "note": "" if "note" in bad else "a", "at": 0 if "at" in bad else 5}])
    assert bool(got) == (bad == {"sites": ["toko", 7]} or "note" in bad or "at" in bad)


@pytest.mark.parametrize("bad", [{"value": 12345}, {"value": True}, {"value": ["AhrefsBot"]}, {"kind": ["ua"]}, {"kind": "lain"}, {"act": 1}, {"value": "a\nb"}])
def test_a_block_with_a_wrong_part_is_no_block(ng, capsys, bad):
    waf.DIR.mkdir()
    waf.STATE.write_text(json.dumps({"blocks": [{"kind": "ua", "value": "AhrefsBot", "act": "deny"} | bad, {"kind": "path", "value": "/admin"}]}))
    assert [x["value"] for x in waf.load()["blocks"]] == ["/admin"] and told(capsys)


@pytest.mark.parametrize("home", ["0.0.0.0/0", "203.0.113.0/24", "2001:db8::/48", "127.0.0.1", "203.0.113.7; }", "203.0.113.07"])
def test_a_home_that_cannot_be_one_opens_nothing(ng, capsys, home):
    """An address here is let in past every list of known bad addresses."""
    waf.DIR.mkdir()
    waf.STATE.write_text(json.dumps({"lists": {"on": True, "sources": ["cins"], "home": [home, "203.0.113.9"]}}))
    assert waf.load()["lists"] == {"on": True, "sources": ["cins"], "home": ["203.0.113.9"]} and told(capsys)


@pytest.mark.parametrize("sources", [[], ["lain"], "spamhaus", None, [["spamhaus"]]])
def test_without_a_usable_source_the_lists_are_off(ng, sources):
    waf.DIR.mkdir()
    waf.STATE.write_text(json.dumps({"lists": {"on": True, "sources": sources}}))
    assert waf.load()["lists"] == {"on": False, "sources": ["spamhaus"], "home": []}


def test_a_file_that_is_nested_too_deep_is_damaged_too(ng, capsys):
    waf.DIR.mkdir()
    waf.STATE.write_text("[" * 200_000)
    assert waf.load()["ips"] == [] and told(capsys)


def test_what_was_still_good_is_kept_by_the_next_change(ng, capsys):
    ip("block", "203.0.113.7")
    rule("ua", "AhrefsBot")
    d = json.loads(waf.STATE.read_text())
    waf.STATE.write_text(broken := json.dumps(d | {"blocks": 5}))
    site("toko", mode="block")
    assert [x["ip"] for x in waf.load()["ips"]] == ["203.0.113.7"] and "203.0.113.7 deny;" in (ng.guard / "http.conf").read_text()
    assert Path(told(capsys)).read_text() == broken
    rule("ua", "AhrefsBot")
    assert told(capsys) == ""


def test_half_a_copy_never_passes_for_the_copy(ng, monkeypatch, capsys):
    ip("block", "203.0.113.7")
    waf.STATE.write_text(broken := waf.STATE.read_text()[:-3])

    def full(a, b, **_):
        Path(b).write_text("{")
        raise OSError(28, "No space left on device")

    with monkeypatch.context() as m:
        m.setattr(shutil, "copy2", full)
        assert told(capsys), "the page still opens and says so"
        with pytest.raises(OSError):
            ip("block", "203.0.113.8")
    assert waf.STATE.read_text() == broken and [f.name for f in ng.guard.glob("*rusak*")] == []
    ip("block", "203.0.113.8")
    assert [f.read_text() for f in ng.guard.glob("guard.json.rusak-*")] == [broken]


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


def test_an_entry_can_be_taken_away_for_one_site(ng):
    """`remove --site toko` opened every other site of the entry as well."""
    ip("block", "203.0.113.7", "scan", at=["toko", "blog"])
    rule("path", "/admin", at=["toko", "blog"])
    ip("remove", "203.0.113.7", at=["toko"])
    rule("path", "/admin", at=["toko"], what="remove")
    s = waf.load()
    assert [(x["sites"], x["note"]) for x in s["ips"]] == [(["blog"], "scan")] and [x["sites"] for x in s["blocks"]] == [["blog"]]
    ip("block", "198.51.100.4")
    for f in (lambda: ip("remove", "203.0.113.7", at=["toko"]), lambda: ip("remove", "198.51.100.4", at=["toko"]), lambda: rule("path", "/admin", at=["toko"], what="remove")):
        with pytest.raises(SystemExit):
            f()
    ip("remove", "203.0.113.7", at=["blog"])
    rule("path", "/admin", at=["blog"], what="remove")
    s = waf.load()
    assert [x["ip"] for x in s["ips"]] == ["198.51.100.4"] and s["blocks"] == []


def test_one_address_has_a_decision_for_all_sites_and_another_one_for_a_site(ng, capsys):
    """Allowing a blocked address on one site took the block away from all the others."""
    now = lambda: sorted((x["act"], x["sites"], x["note"]) for x in waf.load()["ips"])
    ip("block", "203.0.113.7", "pemindai")
    ip("allow", "203.0.113.7", "kantor", at=["toko"])
    assert now() == [("allow", ["toko"], "kantor"), ("deny", [], "pemindai")]
    ip("allow", "203.0.113.7", at=["blog"])
    ip("block", "203.0.113.7", "uji", at=["toko"])
    assert now() == [("allow", ["blog"], "kantor"), ("deny", [], "pemindai"), ("deny", ["toko"], "uji")], "toko has left the older entry, blog has not"
    ip("remove", "203.0.113.7")
    assert now() == [("allow", ["blog"], "kantor"), ("deny", ["toko"], "uji")], "the other entries stay as they are"
    old = waf.STATE.read_text()
    capsys.readouterr()
    with pytest.raises(SystemExit):
        ip("remove", "203.0.113.7")
    assert "sebutkan situsnya: blog, toko" in capsys.readouterr().err and waf.STATE.read_text() == old, "no other entry goes in place of the one that is not there"
    ip("remove", "203.0.113.7", at=["toko"])
    assert now() == [("allow", ["blog"], "kantor")]
    ip("allow", "203.0.113.7")
    ip("block", "203.0.113.7", "lagi")
    assert now() == [("allow", ["blog"], "kantor"), ("deny", [], "lagi")], "for all sites there is one decision as well: the last"


def test_an_entry_for_a_site_that_is_gone_can_be_removed(ng):
    """The button in the panel names the sites of its row; "situs 'toko' tidak ada" would leave the row there for good."""
    ip("block", "203.0.113.7", at=["toko"])
    rule("path", "/admin", at=["toko", "blog"])
    (ng.dir / "sites/toko.conf").unlink()
    ip("remove", "203.0.113.7", at=["toko"])
    rule("path", "/admin", at=["blog", "toko"], what="remove")
    assert waf.load()["ips"] == waf.load()["blocks"] == []


def test_the_lists_stay_within_their_size(ng, capsys):
    ip("block", "203.0.113.7")
    s = waf.load()
    s["ips"] += [{"ip": f"198.51.{i // 250}.{i % 250}", "act": "deny", "note": "", "at": 0, "sites": []} for i in range(waf.MAX_IPS - 1)]
    s["blocks"] = [waf.block("path", f"/x{i}") | {"sites": [], "note": "", "at": 0} for i in range(waf.MAX_BLOCKS)]
    assert waf.apply(s) == ""
    ip("allow", "203.0.113.7")
    for f in (lambda: ip("block", "203.0.113.7", at=["toko"]), lambda: ip("block", "203.0.113.8"), lambda: rule("path", "/x1", at=["toko"]), lambda: rule("path", "/baru")):
        with pytest.raises(SystemExit):
            f()
    assert (len(waf.load()["ips"]), len(waf.load()["blocks"])) == (1000, 200)


def by_an_older_version(pages):
    """Word for word what `macpanel waf` of 1.5.0 and 1.6.0 wrote for the same commands."""
    at = {"note": "", "at": 1798131600}
    d = {
        "sites": {"toko": {"mode": "block", "rate": 5, "login": True}, "blog": {"mode": "off", "rate": 0, "login": False}},
        "ips": [
            {"ip": "203.0.113.7", "act": "deny", "sites": [], "note": "pemindai", "at": 1798131600},
            {"ip": "198.51.100.0/24", "act": "deny", "sites": ["blog", "toko"], **at},
            {"ip": "198.51.100.4", "act": "allow", "sites": ["toko"], **at},
            {"ip": "2001:db8:1:2::/64", "act": "deny", "sites": [], **at},
        ],
        "blocks": [
            {"id": "19a17abac5c3", "kind": "ua", "act": "deny", "value": "AhrefsBot", "sites": [], **at},
            {"id": "89fe08bf4b69", "kind": "path", "act": "deny", "value": "/admin", "sites": ["toko"], **at},
            {"id": "c95d5bbc7c76", "kind": "country", "act": "deny", "value": "RU", "sites": [], **at},
            {"id": "5fcae9df43d3", "kind": "country", "act": "only", "value": "ID", "sites": ["blog"], **at},
            {"id": "d43af3b725a9", "kind": "country", "act": "only", "value": "SG", "sites": [], **at},
        ],
    }
    return d | ({"pages": {"toko": {"maint": True, "note": "nanti", "html": {"404": "<p>x</p>"}}}} if pages else {})


@pytest.mark.parametrize("pages", [False, True], ids=["1.5", "1.6"])
def test_the_settings_of_an_older_version_lose_nothing(ng, pages):
    old = by_an_older_version(pages)
    waf.DIR.mkdir()
    waf.STATE.write_text(json.dumps(old, indent=1))
    assert waf.install() == ""
    new = json.loads(waf.STATE.read_text())
    assert {k: new[k] for k in old} == old and new["damaged"] == "", "the update itself changes no entry"
    ip("allow", "203.0.113.7", at=["toko"])
    assert waf.load()["ips"][:3] == [x for x in old["ips"] if x["ip"] != "203.0.113.7"] and len(waf.load()["ips"]) == 5
    assert waf.load()["blocks"] == old["blocks"]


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

    yield SimpleNamespace(start=start, get=get, lines=lines, port=port)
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
    s["ips"] = [{"ip": f"203.0.{i // 250}.{i % 250}", "act": "deny", "note": "", "at": 0, "sites": [f"situs-dengan-nama-panjang-{i % 60}"] if i % 2 else []} for i in range(waf.MAX_IPS)]
    all_of = [f"situs-dengan-nama-panjang-{i}" for i in range(60)]
    s["blocks"] = [waf.block(k, v) | {"sites": all_of if i % 2 else [], "note": "", "at": 0} for i in range(waf.MAX_BLOCKS // 2) for k, v in (("path", f"/{'x' * 180}{i}"), ("ua", f'"\\{{$x}};{i}'))]
    waf.DIR.mkdir(exist_ok=True)
    assert waf.apply(s) == ""


@real
def test_two_hundred_sites_with_long_names(web, ng):
    """nginx reads at most 4096 bytes as one parameter; above some hundred names it refused every change ("too long parameter")."""
    every = [f"situs-dengan-nama-panjang-sekali-{i:03}" for i in range(200)]
    for n in every:
        (ng.dir / f"sites/{n}.conf").write_text("")
    s = waf.load()
    s["sites"] = {n: {"mode": "block", "rate": 5, "login": True} for n in [*every, "toko"]}
    s["pages"] = {n: {"maint": True, "note": "", "html": {}} for n in every}
    s["blocks"] = [
        waf.block(k, v, o) | {"sites": w, "note": "", "at": 0}
        for k, v, o, w in (("path", "/tutup", False, [*every, "toko"]), ("ua", "buruk", False, [*every, "toko"]), ("country", "ID", True, [*every, "toko"]), ("country", "SG", True, []))
    ]
    waf.DIR.mkdir(exist_ok=True)
    assert waf.apply(s) == ""
    web.start()
    assert [web.get("toko.lab", "/tutup"), web.get("toko.lab", "/.env"), web.get("toko.lab", User_Agent="Buruk/1"), web.get("toko.lab")] == [403, 403, 403, 200]
    assert [web.get("blog.test", "/tutup"), web.get("blog.test", User_Agent="Buruk/1")] == [200, 200]
    from_ = lambda c: web.get("toko.public.invalid", CF_Connecting_IP="198.51.100.2", CF_IPCountry=c)
    assert [from_("ID"), from_("SG"), from_("")] == [200, 403, 200], "a site with a list of its own does not go by the one for all sites"


@real
def test_an_address_is_blocked_on_the_chosen_sites_only(web, ng):
    ip("block", "203.0.113.0/24", at=["toko"])
    ip("block", "198.51.100.0/24")
    ip("allow", "198.51.100.7", at=["blog"])
    web.start()
    got = {(h, x): web.get(h, X_Forwarded_For=x) for h in ("toko.lab", "blog.test", "sub.blog.test") for x in ("203.0.113.5", "198.51.100.5", "198.51.100.7")}
    assert got == {
        ("toko.lab", "203.0.113.5"): 403, ("blog.test", "203.0.113.5"): 200, ("sub.blog.test", "203.0.113.5"): 200,
        ("toko.lab", "198.51.100.5"): 403, ("blog.test", "198.51.100.5"): 403, ("sub.blog.test", "198.51.100.5"): 403,
        ("toko.lab", "198.51.100.7"): 403, ("blog.test", "198.51.100.7"): 200, ("sub.blog.test", "198.51.100.7"): 200,
    }  # fmt: skip
    assert web.get("toko.public.invalid", CF_Connecting_IP="203.0.113.5") == 403, "the public address of the site is the same site"


@real
def test_browsers_and_pages_are_blocked_also_when_written_another_way(web, ng, tmp_path):
    rule("ua", "AhrefsBot")
    rule("ua", "a.b(c)", at=["toko"])
    rule("path", "/admin/", at=["toko"])
    rule("path", "/*.sql")
    rule("path", "/data%20lama/%C3%A9")  # as a browser copies it from its address bar
    rule("path", "/buruk%0a%")
    web.start()
    assert [web.get("blog.test", p) for p in ("/data%20lama/%C3%A9", "/data%20lama/%c3%a9/x", "/data%2520lama/%C3%A9")] == [403, 403, 200]
    ua = lambda x, h="toko.lab": web.get(h, User_Agent=x)
    assert [ua("Mozilla/5.0 (compatible; ahrefsbot/7.0)"), ua("x AhrefsBot", "blog.test"), ua("Mozilla/5.0")] == [403, 403, 200]
    assert [ua("z a.b(c) z"), ua("z aXb(c) z"), ua("z a.b(c) z", "blog.test")] == [403, 200, 200], "the text is taken as it is, not as a pattern"
    for p in ("/admin", "/admin/", "/admin/users?x=1", "/ADMIN", "//admin", "/x/../admin", "/%61dmin", "/./admin", "/index.php/admin/x"):
        assert web.get("toko.lab", p) == 403, p
        assert web.lines()[-1]["v"] == "path"
        assert web.get("blog.test", p) == 200, p
    for p in ("/administrator", "/x/admin", "/adminer", "/?u=/admin", "/sql", "/a.sqlx"):
        assert web.get("toko.lab", p) == 200, p
    assert [web.get("blog.test", p) for p in ("/dump.sql", "/a/b/DUMP.SQL?x", "/dump.sql/x", "/a%0ab.sql")] == [403] * 4
    ip("allow", "203.0.113.9")
    assert "path" in (ng.guard / "http.conf").read_text()


@real
def test_a_blocked_page_stays_open_for_an_allowed_address(web, ng):
    rule("path", "/admin")
    ip("allow", "203.0.113.9")
    site("blog", mode="off")
    web.start()
    assert [web.get("toko.lab", "/admin", X_Forwarded_For=x) for x in ("203.0.113.9", "203.0.113.8")] == [200, 403]
    assert web.get("blog.test", "/admin") == 403, "the mode is about the rules, not about the list"
    assert web.get("panel.lab", "/admin") == 200


@real
def test_a_site_with_its_rules_off_keeps_the_block_list_and_the_log(web, ng):
    """Off took everything away: a blocked address could open the site, and its visits were missing in the statistics."""
    (ng.dir / "sites/tunnel2.conf").write_text((ng.dir / "sites/tunnel.conf").read_text().replace("toko.public", "blog.public"))
    site("blog", mode="block", rate=2, login="on")
    site("blog", mode="off")
    ip("block", "203.0.113.7")
    ip("block", "203.0.113.8", at=["blog"])
    ip("allow", "203.0.113.9")
    rule("ua", "AhrefsBot")
    rule("path", "/admin")
    rule("country", "ID", only=True)
    web.start()
    get = lambda path="/", x="198.51.100.1", **k: web.get("blog.test", path, X_Forwarded_For=x, **k)
    last = lambda: [web.lines()[-1][k] for k in ("h", "ip", "s", "v")]
    for want, path, x, k in (("ip", "/", "203.0.113.7", {}), ("ip", "/", "203.0.113.8", {}), ("ua", "/", "198.51.100.1", {"User_Agent": "AhrefsBot/7"}), ("path", "/admin/x", "198.51.100.1", {})):
        assert get(path, x, **k) == 403 and last() == ["blog.test", x, 403, want]
    cc = lambda c: web.get("blog.public.invalid", CF_Connecting_IP="198.51.100.2", CF_IPCountry=c)
    assert [cc("ID"), cc("RU")] == [200, 403] and last() == ["blog.public.invalid", "198.51.100.2", 403, "country"]
    for p in ("/?id=1+UNION+SELECT+1", "/?q=%3Cscript%3Ealert(1)", "/?f=../../etc/passwd", "/?c=;wget+http://x"):
        assert get(p) == 200 and last() == ["blog.test", "198.51.100.1", 200, ""], "the rules are off, and it is a visit like any other"
    assert get(User_Agent="sqlmap/1.7") == 200
    assert [get() for _ in range(20)] == [200] * 20 and [get("/login", method="POST") for _ in range(12)] == [200] * 12, "no limits either"
    n = len(web.lines())
    assert [web.get("panel.lab", p, X_Forwarded_For="203.0.113.7", User_Agent="AhrefsBot") for p in ("/", "/admin", "/.env")] == [200] * 3
    assert len(web.lines()) == n, "the panel is neither blocked nor logged"


@real
def test_the_decision_for_a_site_wins_there(web, ng):
    """The same table is in internal/traffic/visitors_test.go and in Waf.test.tsx."""
    ip("block", "203.0.113.7")
    ip("allow", "203.0.113.7", at=["toko"])
    ip("allow", "198.51.100.7")
    ip("block", "198.51.100.0/24", at=["toko"])
    site("toko", mode="block")
    web.start()
    get = lambda h, x, path="/": web.get(h, path, X_Forwarded_For=x)
    got = [get(h, x) for x in ("203.0.113.7", "198.51.100.7", "198.51.100.8") for h in ("toko.lab", "blog.test")]
    assert got == [200, 403, 403, 200, 403, 200], "also where the one for all sites names the address more closely"
    assert get("toko.lab", "203.0.113.7", "/?id=1+UNION+SELECT+1") == 200, "allowed: not looked at"
    assert "duplicate network" not in nginx.nginx_test().stderr


@real
def test_the_country_of_a_site_goes_before_the_one_for_all_sites(web, ng):
    (ng.dir / "sites/tunnel2.conf").write_text((ng.dir / "sites/tunnel.conf").read_text().replace("toko.public", "blog.public"))
    rule("country", "RU")
    rule("country", "CN")
    rule("country", "RU", at=["toko"], only=True)
    rule("country", "ID", at=["toko"], only=True)
    rule("country", "SG", at=["blog"])
    web.start()
    cc = lambda h: [web.get(f"{h}.public.invalid", CF_Connecting_IP="198.51.100.2", CF_IPCountry=c) for c in ("RU", "ID", "CN", "SG", "US", "")]
    assert cc("toko") == [200, 200, 403, 403, 403, 200] and cc("blog") == [403, 200, 403, 403, 200, 200]
    assert sorted((x["value"], x["act"], x["sites"]) for x in waf.load()["blocks"]) == [
        ("CN", "deny", []), ("ID", "only", ["toko"]), ("RU", "deny", []), ("RU", "only", ["toko"]), ("SG", "deny", ["blog"]),
    ]  # fmt: skip


@real
@pytest.mark.parametrize("pages", [False, True], ids=["1.5", "1.6"])
def test_nginx_does_the_same_with_the_settings_of_an_older_version(web, ng, pages):
    waf.DIR.mkdir(exist_ok=True)
    waf.STATE.write_text(json.dumps(by_an_older_version(pages)))
    web.start()
    get = lambda h, x, path="/", **k: web.get(h, path, X_Forwarded_For=x, **k)
    got = [get(h, x) for h in ("toko.lab", "blog.test") for x in ("203.0.113.7", "198.51.100.9", "198.51.100.4", "2001:db8:1:2::5")]
    assert got == [403, 403, 503 if pages else 200, 403, 403, 403, 403, 403], "toko lets one of them in, to its maintenance page"
    assert get("blog.test", "192.0.2.1", User_Agent="AhrefsBot") == 403 and get("blog.test", "192.0.2.1", "/admin") == 200


@real
def test_countries_count_only_where_cloudflare_names_them(web, ng):
    (ng.dir / "sites/tunnel2.conf").write_text((ng.dir / "sites/tunnel.conf").read_text().replace("toko.public", "blog.public"))
    rule("country", "ru")
    rule("country", "ID", only=True)
    rule("country", "SG", only=True)
    rule("country", "us", at=["blog"], only=True)
    web.start()
    cc = lambda c, h="toko.public.invalid": web.get(h, CF_Connecting_IP="198.51.100.2", CF_IPCountry=c)
    assert [cc(x) for x in ("ID", "SG", "US", "RU", "T1", "XX")] == [200, 200, 403, 403, 403, 403]
    assert web.lines()[0]["c"] == "ID" and web.lines()[2]["v"] == "country"
    assert [cc(x, "blog.public.invalid") for x in ("US", "ID", "RU")] == [200, 403, 403], "a site with a list of its own goes by that one"
    assert web.get("toko.lab", CF_IPCountry="RU") == 200 and web.lines()[-1]["c"] == "", "elsewhere anyone can claim a country"
    assert web.get("toko.public.invalid", CF_Connecting_IP="198.51.100.2") == 200, "unknown: not refused"


@real
def test_the_log_has_what_the_statistics_need_and_no_page_of_another_site(web, ng, tmp_path):
    (tmp_path / "www/a.png").write_text("")
    main = ng.dir / "nginx.conf"
    main.write_text(main.read_text().replace("access_log off;", "access_log off; types { text/html html; image/png png; }"))
    web.start()
    for r in ("https://www.google.com/search?q=rahasia", "http://Teman.example:8080", "javascript:1", 'https://a.example"x/', "http://TOKO.lab/lain"):
        web.get("toko.lab", "/index.html", Referer=r)
    web.get("toko.lab", "/a.png")
    got = web.lines()
    assert [x["f"] for x in got] == ["www.google.com", "Teman.example", "", "", "", ""] and "rahasia" not in json.dumps(got)
    assert [x["p"] for x in got] == [1, 1, 1, 1, 1, 0], "a page, not a picture"


def test_entries_for_a_site_go_with_the_site(ng, capsys):
    ip("block", "203.0.113.7", at=["toko"])
    ip("block", "203.0.113.8", at=["toko", "blog"])
    rule("path", "/admin", at=["toko"])
    rule("ua", "AhrefsBot")
    waf.forget("toko")
    s = waf.load()
    assert [(x["ip"], x["sites"]) for x in s["ips"]] == [("203.0.113.8", ["blog"])] and [x["value"] for x in s["blocks"]] == ["AhrefsBot"], "never turned into one for all sites"
    d = json.loads(waf.STATE.read_text())
    d["ips"] = [{"ip": "203.0.113.9", "act": "deny", "sites": ["../x"]}, {"ip": "203.0.113.10", "act": "deny"}]
    d["blocks"] = [{"kind": "ua", "value": "a\nb"}, {"kind": "x", "value": "y"}, {"kind": "path", "value": "/"}, {"kind": "country", "value": "id", "sites": [7]}, "?"]
    waf.STATE.write_text(json.dumps(d))
    s = waf.load()
    assert [x["ip"] for x in s["ips"]] == ["203.0.113.10"] and s["blocks"] == [], "a damaged file blocks less, not more"


@pytest.mark.parametrize("kind,value", [("ua", "ab"), ("ua", "x\ny z"), ("ua", "é" * 5), ("path", "admin"), ("path", "/"), ("path", "//"), ("path", "/*"), ("path", "/*/*"), ("path", "/a?b=1"), ("path", "/a\tb"), ("country", "IDN"), ("country", "1D"), ("country", "")])  # fmt: skip
def test_what_cannot_be_blocked(ng, kind, value):
    with pytest.raises(SystemExit):
        rule(kind, value)
    assert not (ng.guard / "guard.json").exists()


def test_the_block_list_has_every_value_once_for_all_sites_and_once_for_chosen_ones(ng, capsys):
    rule("country", "ID")
    rule("country", "id", only=True)
    rule("ua", "AhrefsBot", at=["toko"])
    rule("ua", "ahrefsbot")
    rule("ua", "AHREFSBOT")
    assert [(x["value"], x["act"], x["sites"]) for x in waf.load()["blocks"]] == [("ID", "only", []), ("AhrefsBot", "deny", ["toko"]), ("AHREFSBOT", "deny", [])]
    for bad in (["tidak-ada"], ["panel"], ["../x"]):
        with pytest.raises(SystemExit):
            rule("ua", "xyz", at=bad)
        with pytest.raises(SystemExit):
            ip("block", "203.0.113.7", at=bad)
    rule("ua", "AHREFSBOT", what="remove")
    with pytest.raises(SystemExit):
        rule("ua", "AHREFSBOT", what="remove")
    assert [(x["value"], x["sites"]) for x in waf.load()["blocks"]] == [("ID", []), ("AhrefsBot", ["toko"])]


def test_blocking_the_same_for_another_site_keeps_the_first_one(ng, capsys):
    ip("block", "203.0.113.7", note="pemindai", at=["toko"])
    ip("block", "203.0.113.7", at=["blog"])
    rule("path", "/admin", at=["toko"])
    rule("path", "/Admin", at=["blog"])
    s = waf.load()
    assert [(x["sites"], x["note"]) for x in s["ips"]] == [(["blog", "toko"], "pemindai")] and [x["sites"] for x in s["blocks"]] == [["blog", "toko"]]
    ip("block", "203.0.113.7")
    assert [x["sites"] for x in waf.load()["ips"]] == [["blog", "toko"], []], "for all sites, next to the ones that were chosen"
    ip("allow", "203.0.113.7", at=["toko"])
    assert [(x["act"], x["sites"]) for x in waf.load()["ips"]] == [("deny", ["blog"]), ("deny", []), ("allow", ["toko"])], "for toko it takes the place of the old one, and only there"
