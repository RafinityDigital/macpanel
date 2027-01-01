# ruff: noqa: F811 - the fixture of test_wafbody.py
"""`macpanel public attack`: what the owner chooses, what the panel reads, what happens to a site that is copied, closed, removed or restored, and when the program that
signs the passes is away. What nginx makes of it is in test_attack_nginx.py."""

import json
import re
import stat
import time

import pytest
from labcli import attack, attackpage, attackset, cli, formbox, formset, public, restorerun, waf
from test_wafbody import APP, body, ng, opened, said  # noqa: F401


@pytest.fixture
def at(ng, monkeypatch):
    """The sites of test_wafbody.py, both open, and a program that signs for whoever it was told about, unless ng.silent is set."""
    ng.silent, ng.passes, ng.order = False, [], []
    follow, test = formbox.follow, public.nginx_test

    def told(sites, again=False, passes=None):
        ng.passes.append(passes or {})
        ng.order.append("program")
        return follow(sites, again, passes)

    monkeypatch.setattr(formbox, "follow", told)
    monkeypatch.setattr(formbox, "signs", lambda n: not ng.silent and n in ng.passes[-1])
    monkeypatch.setattr(formbox, "look", lambda: ({**said(), "pass": {n: {"asked": 12, "passed": 9} for n in ng.passes[-1]}} if ng.passes and not ng.why else {}, "stopped" if ng.why else ""))
    monkeypatch.setattr(attack, "ANSWER_S", 0.2)
    monkeypatch.setattr(public, "nginx_test", test)
    opened("toko", 8450)
    opened("blog", 8451)
    return ng


def go(*argv):
    return cli.HANDLERS["public"](cli.build_parser().parse_args(["public", "attack", *argv]))


def refused(capsys, *argv):
    capsys.readouterr()
    with pytest.raises(SystemExit) as e:
        go(*argv)
    assert e.value.code == 1
    return capsys.readouterr().err


def told(capsys, *argv):
    capsys.readouterr()
    go("status", *argv, "--json")
    return json.loads(capsys.readouterr().out)


def kept(n):
    return json.loads(n.state.read_text())["attack"]


def block(name):
    return public.conf_path(name).read_text()


# ---------------------------------------------------------------- on and off


@pytest.mark.parametrize(("argv", "secs"), [((), 3600), (("--for", "1h"), 3600), (("--for", "6h"), 21600), (("--for", "24h"), 86400), (("--for", "manual"), 0)])
def test_on_for_a_while(at, capsys, argv, secs):
    now = int(time.time())
    go("on", "toko", *argv)
    x = kept(at)["sites"]["toko"]
    assert kept(at)["down"] == 0 and now <= x["since"] <= now + 2 and (x["until"] - x["since"] == secs if secs else x["until"] == 0) and x["free"] == []
    assert ("sampai Anda matikan" in capsys.readouterr().out) == (not secs)
    assert at.passes[-1] == {"toko": {"key": attackset.key(public.door_key(), "toko", x["since"]), "since": x["since"]}}
    row = told(capsys, "toko")
    assert (row["down"], row["why"]) == (0, "") and row["sites"] == [
        {"site": "toko", "public": True, "on": True, "since": x["since"], "until": x["until"], "page": True, "free": [], "asked": 12, "passed": 9}
    ]
    assert attackset.mark_of(block("toko")) == {"since": x["since"], "until": x["until"], "page": True} and "mp_hold" not in block("blog")


def test_off_keeps_the_exclusions_and_gives_back_the_block(at, capsys):
    before = {n: block(n) for n in ("toko", "blog")}
    go("free", "toko", "--set", "/api")
    assert block("toko") == before["toko"] and at.loads == 1, "nginx has nothing to do with it yet"
    go("on", "toko")
    go("off", "toko")
    assert {n: block(n) for n in before} == before and at.passes[-1] == {} and kept(at) == {"down": 0, "sites": {"toko": {"since": 0, "until": 0, "free": ["/api"]}}}
    capsys.readouterr()
    go("off", "toko")
    assert "memang tidak menyala" in capsys.readouterr().out
    rows = told(capsys)["sites"]
    assert [(x["site"], x["on"], x["free"], x["asked"]) for x in rows] == [("blog", False, [], None), ("toko", False, ["/api"], None)]


def test_the_page_comes_after_the_program_answered(at, monkeypatch):
    """Otherwise everybody waits at a page that nobody can get past."""
    real = waf.apply
    monkeypatch.setattr(waf, "apply", lambda *a, **k: at.order.append("nginx") or real(*a, **k))
    at.order.clear()
    go("on", "toko")
    assert at.order[:2] == ["program", "nginx"]


@pytest.mark.parametrize("how", ["away", "silent"])
def test_without_the_program_it_is_on_with_the_limits_only(at, capsys, monkeypatch, how):
    at.why, at.silent = (formbox.WHY["stopped"], False) if how == "away" else ("", True)
    go("on", "toko")
    out = capsys.readouterr().out
    assert "OK: mode Sedang diserang menyala di toko" in out and "PERINGATAN: halaman pemeriksa belum bisa dipasang, jadi hanya pembatas laju yang bekerja: " in out
    since = kept(at)["down"]
    assert since > 0 and re.search(r'map "\$server_name\|\$msec" \$mp_attack \{.*?" down;', public.attack_file().read_text(), re.S)
    d = told(capsys)
    assert d["down"] == since and d["why"] == "stopped" and [x["page"] for x in d["sites"] if x["on"]] == [False]
    with pytest.raises(SystemExit):
        body("_heal")
    assert kept(at)["down"] == since, "since then, not since the last look"
    at.why, at.silent = "", False
    body("_heal")
    assert kept(at)["down"] == 0 and told(capsys)["sites"][1]["page"] and " on;" in public.attack_file().read_text()
    at.silent = True
    capsys.readouterr()
    with pytest.raises(SystemExit):
        body("_heal")
    assert kept(at)["down"] > 0 and "hanya pembatas laju yang bekerja" in capsys.readouterr().err


def test_a_program_of_an_older_version(at, capsys, monkeypatch):
    monkeypatch.setattr(formbox, "supported", lambda: False)
    at.why = formbox.WHY["missing"]
    go("on", "toko")
    d = told(capsys, "toko")
    assert d["down"] > 0 and d["why"] == "missing" and d["sites"][0]["on"]


def test_the_panel_knows_that_it_has_to_watch_the_program(at, capsys):
    for n in ("toko", "blog"):
        body("set", n, "off")
    shown = lambda: (capsys.readouterr(), body("status", "--json"), json.loads(capsys.readouterr().out))[2]
    assert (shown()["attack"], shown()["why"]) == (False, "unused")
    go("on", "toko")
    d = shown()
    assert d["attack"] and d["running"] and d["why"] == ""
    at.passes.append({})  # started anew with settings of before
    assert shown()["why"] == "stopped"
    body("_heal")
    assert at.passes[-1].keys() == {"toko"} and shown()["running"]


def test_a_refusal_of_nginx_changes_nothing(at, capsys):
    go("on", "toko")
    files = [at.state, public.conf_path("toko"), public.attack_file(), waf.DIR / "http.conf"]
    before, passes = [f.read_text() for f in files], at.passes[-1]
    at.bad = "[emerg] no"
    for argv in (("on", "toko", "--for", "24h"), ("off", "toko"), ("free", "toko", "--set", "/api")):
        assert "nginx menolak, pengaturan lama dikembalikan: [emerg] no" in refused(capsys, *argv)
        assert [f.read_text() for f in files] == before and at.passes[-1] == passes, argv


def test_a_site_that_is_not_open(at, capsys):
    public.conf_path("toko").unlink()
    assert "Buka dulu: macpanel public on toko" in refused(capsys, "on", "toko") and not public.attack_file().exists()
    assert "tidak" in refused(capsys, "on", "lain") and "tidak" in refused(capsys, "free", "lain", "--set", "/api")
    go("free", "toko", "--set", "/api")
    assert kept(at)["sites"]["toko"]["free"] == ["/api"], "it can be filled in before the site is open"


def test_closing_a_site_ends_it(at, capsys):
    go("free", "toko", "--set", "/api")
    go("on", "toko")
    go("on", "blog")
    public.conf_path("toko").unlink()  # what off_one() does
    public.look_at()
    assert at.passes[-1].keys() == {"blog"} and [x["on"] for x in told(capsys)["sites"]] == [True, False]
    opened("toko")
    assert public.attack_now("toko") is None, "it opens as an ordinary site"
    go("_tidy")
    assert kept(at)["sites"]["toko"] == {"since": 0, "until": 0, "free": ["/api"]}


def test_time_is_up(at, capsys, monkeypatch):
    go("_tidy")
    assert "tidak ada mode Sedang diserang yang lewat waktunya" in capsys.readouterr().out
    go("on", "toko")
    go("on", "blog", "--for", "manual")
    later = time.time() + 3601
    monkeypatch.setattr(time, "time", lambda: later)
    assert [x["on"] for x in told(capsys)["sites"]] == [True, False] and public.pass_sites().keys() == {"blog"}
    go("_tidy")
    assert "berakhir di toko" in capsys.readouterr().out and public.attacks().keys() == {"blog"} and at.passes[-1].keys() == {"blog"}
    monkeypatch.setattr(time, "time", lambda: later + 10**7)
    go("_tidy")
    assert public.attacks().keys() == {"blog"}, "manual stays"


def test_other_changes_leave_it_alone(at):
    go("on", "toko")
    before = attackset.mark_of(block("toko"))
    body("set", "toko", "block")
    assert attackset.mark_of(block("toko")) == before and public.form_now("toko") == "block"
    assert public.sync() == {} and waf.refresh() in ("", None) and attackset.mark_of(block("toko")) == before
    assert at.passes[-1].keys() == {"toko"}


# ---------------------------------------------------------------- what is excluded


def test_what_can_be_excluded(at, capsys):
    go("free", "toko", "--set", " /api/ ,/webhook,/api,//a//b/,/x(1)[2]")
    assert kept(at)["sites"]["toko"]["free"] == ["/api", "/webhook", "/a/b", "/x(1)[2]"]
    capsys.readouterr()
    go("free", "toko")
    assert capsys.readouterr().out.split() == ["/api", "/webhook", "/a/b", "/x(1)[2]"]
    go("free", "toko", "--set", ",".join(f"/{i}" for i in range(50)))
    for bad in ("/", "//", "/%2f", "api", "/a b", "/a?b", "/a#b", "/a*", '/a"b', "/a;b", "/a{b", "/a\\b", "/a\nb", "/a$b", "/a/../b", "/a/%2e%2e/b", "/./a", "/%ff", "/%00", "/%0a", "/" + "a" * 200):
        refused(capsys, "free", "toko", "--set", f"/ok,{bad}")
    assert "paling banyak 50" in refused(capsys, "free", "toko", "--set", ",".join(f"/{i}" for i in range(51)))
    assert len(kept(at)["sites"]["toko"]["free"]) == 50
    go("free", "toko", "--set", "/" + "a" * 199)
    go("free", "toko", "--set", "")
    assert kept(at)["sites"] == {} and "tidak ada alamat di toko" in capsys.readouterr().out


def test_a_settings_file_that_somebody_edited(at):
    d = json.loads(at.state.read_text())
    for v, sites, damaged in (
        ({"down": 0, "sites": {"toko": {"since": 5, "until": 0, "free": ["/api"]}}}, {"toko": {"since": 5, "until": 0, "free": ["/api"]}}, False),
        ({"sites": {"toko": {"free": ["/", "/api", 3]}}}, {"toko": {"since": 0, "until": 0, "free": ["/api"]}}, True),
        ({"sites": {"to ko": {}, "blog": []}}, {}, True),
        ({"down": "x", "sites": {"toko": {"since": -1, "until": True}}}, {"toko": {"since": 0, "until": 0, "free": []}}, True),
        ([], {}, True),
    ):
        at.state.write_text(json.dumps({**d, "attack": v}))
        s = waf.load()
        assert s["attack"]["sites"] == sites and bool(s["damaged"]) == damaged, v
    at.state.write_text(json.dumps({k: v for k, v in d.items() if k != "attack"}))
    assert waf.load()["attack"] == {"down": 0, "sites": {}} and not waf.load()["damaged"], "a file of 1.16"


# ---------------------------------------------------------------- where it goes


def test_a_copy_has_the_exclusions_and_is_not_under_attack(at):
    go("free", "toko", "--set", "/api")
    go("on", "toko")
    (public.SITES / "salinan.conf").write_text(APP % "salinan")
    waf.follow_forms("toko", "salinan")
    assert kept(at)["sites"]["salinan"] == {"since": 0, "until": 0, "free": ["/api"]} and kept(at)["sites"]["toko"]["since"]
    public.conf_path("toko").unlink()  # a site is closed before it is removed
    waf.forget("toko")
    assert kept(at)["sites"].keys() == {"salinan"}


def test_restore_brings_the_exclusions_back_and_not_the_mode(at):
    text = json.dumps({"attack": {"down": 5, "sites": {"toko": {"since": 5, "until": 0, "free": ["/api", "/"]}, "blog": {"since": 5, "until": 0, "free": []}}}})
    assert waf.free_before(text, "toko") and kept(at)["sites"] == {"toko": {"since": 0, "until": 0, "free": ["/api"]}}
    go("free", "toko", "--set", "/lain")
    assert not waf.free_before(text, "toko") and kept(at)["sites"]["toko"]["free"] == ["/lain"], "what is chosen now stays"
    assert not waf.free_before(text, "blog")
    for bad in ("", "{", "[]", "null", '{"attack": 3}', '{"attack": {"sites": []}}', "[" * 100_000, None):
        assert not waf.free_before(bad, "blog"), bad
    r = restorerun.Restore.__new__(restorerun.Restore)
    r.raw = {"guard": json.dumps({"attack": {"sites": {"blog": {"free": ["/api"]}}}})}
    assert r.forms({"name": "blog"}) == ["alamat yang dikecualikan dari pemeriksaan browser sama seperti di backup"] and kept(at)["sites"]["blog"]["free"] == ["/api"]


# ---------------------------------------------------------------- the keys and the page


def test_the_key_is_kept_from_others(at):
    go("on", "toko")
    key = at.passes[-1]["toko"]["key"]
    f = public.attack_file()
    assert key in f.read_text() and stat.S_IMODE(f.stat().st_mode) == 0o600
    for other in (at.state, public.conf_path("toko"), waf.DIR / "http.conf", waf.DIR / "server.conf"):
        assert key not in other.read_text() and public.door_key() not in other.read_text(), other
    assert len({attackset.key("k", s, t) for s in ("a", "b") for t in (1, 2)}) == 4


def test_settings_for_the_program(tmp_path, monkeypatch):
    """Without a site under attack the same bytes as in 1.16: an update must not start the program anew for everybody."""
    wrote, tries = [], []
    monkeypatch.setattr(formbox, "supported", lambda: True)
    monkeypatch.setattr(formbox, "stop", lambda: wrote.append(None))
    monkeypatch.setattr(formbox.hashlib, "sha256", lambda b: wrote.append(json.loads(b)) or (_ for _ in ()).throw(formbox.Unproven("cukup")))
    for sites, passes in (({}, {}), ({}, {"toko": {"key": "k", "since": 1}}), ({"toko": {}}, {}), ({"toko": {}}, None)):
        try:
            tries.append(formbox.follow(sites, False, passes))
        except formbox.Unproven:
            tries.append("x")
    assert wrote[0] is None and wrote[1] == {"v": 1, "limit": formset.LIMIT, "sites": {}, "pass": {"toko": {"key": "k", "since": 1}}}
    assert wrote[2] == wrote[3] == {"v": 1, "limit": formset.LIMIT, "sites": {"toko": {}}} and tries[1:] == ["x"] * 3


def test_the_page_can_go_through_nginx():
    assert "$" not in attackpage.SCRIPT and "//" not in attackpage.SCRIPT and "</script" not in attackpage.SCRIPT
    for lang in (0, 1):
        text = attackpage.body(lang)
        assert attackpage.SAY["h"][lang] in text and "<noscript>" in text and "$" not in text
        assert not re.search(r"challenge|proof of work|\bgate\b|siege", text, re.I)
    assert "unsafe" not in attackpage.POLICY and attackpage.digest(attackpage.SCRIPT) in attackpage.POLICY and "connect-src 'self';" in attackpage.POLICY
    assert "form-action" not in attackpage.POLICY, "a form that was sent when the pass had run out would never arrive"
