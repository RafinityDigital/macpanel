"""macpanel waf test: harmless samples of an attack that nginx answers itself. None of them may ever reach the app, and nobody else can ask for them."""

import json
import re
import ssl
import time
from types import SimpleNamespace

import pytest
from guardbox import HIDDEN, PROXY, STATIC, box, real  # noqa: F401 - fixture
from labcli import pages, waf

RULES = [r[0] for r in waf.RULES]


def tried(capsys, name="toko"):
    """What `macpanel waf test <site> --json` says: (mode, {id: result}, all of it)."""
    capsys.readouterr()
    waf.waf_cmd(SimpleNamespace(act="test", name=name, json=True))
    d = json.loads(capsys.readouterr().out)
    assert [x["id"] for x in d["checks"]] == [*RULES, "env", "git"]
    return d["mode"], {x["id"]: x["result"] for x in d["checks"]}, d


def refusal(capsys, name="toko"):
    capsys.readouterr()
    with pytest.raises(SystemExit):
        waf.waf_cmd(SimpleNamespace(act="test", name=name, json=True))
    out = capsys.readouterr()
    assert out.out == ""
    return out.err


def mode(name, m):
    waf.set_site(SimpleNamespace(name=name, mode=m, rate=None, login=None))


@real
@pytest.mark.parametrize("m,result", [("log", "logged"), ("block", "stopped"), ("off", "off")])
def test_the_samples_never_reach_the_app_and_are_not_counted(box, capsys, m, result):  # noqa: F811
    box.add("toko")
    mode("toko", m)
    box.start()
    got = tried(capsys)
    assert got[0] == m and got[1] == {**dict.fromkeys(RULES, result), "env": "stopped", "git": "stopped"} and got[2]["ok"] and got[2]["auto"] is True
    assert box.seen == ([] if m == "block" else ["/.env", "/.git/HEAD"]), "only the two ordinary requests, in the modes that let them through"
    assert box.lines() == [], "neither in the statistics nor counted as signs"


@real
def test_a_rule_that_does_not_catch_its_sample_is_told_and_the_app_sees_nothing(box, capsys, monkeypatch):  # noqa: F811
    monkeypatch.setattr(waf, "RULES", [(r, v, "zzz-tidak-cocok" if r in ("sqli", "scanner") else rx) for r, v, rx in waf.RULES])
    box.add("toko")
    mode("toko", "block")
    box.start()
    _, got, _ = tried(capsys)
    assert {k for k, v in got.items() if v == "passed"} == {"sqli", "scanner"} and got["xss"] == "stopped" and box.seen == []


@real
def test_this_mac_can_be_allowed_and_the_test_still_shows_what_a_visitor_gets(box, capsys):  # noqa: F811
    waf_ip = lambda act, ip: waf.set_ip(SimpleNamespace(what=act, ip=ip, note="", site=None))
    box.add("toko")
    mode("toko", "block")
    waf_ip("allow", "127.0.0.1")
    waf.auto(SimpleNamespace(do="set", on=False, limit=None, home=None))
    box.start()
    _, got, d = tried(capsys)
    assert {got[r] for r in RULES} == {"stopped"} and d["auto"] is False


@real
def test_only_this_mac_can_ask_for_a_test(box):  # noqa: F811
    """Whoever could would see what the rules know, and would stay out of the log."""
    box.answers["*"] = (200, "text/html", b"APLIKASI")
    box.add("toko")
    box.start()
    mark = {waf.TEST: "1"}
    for ip in ("203.0.113.7", "100.64.0.9", ""):
        assert box.visit("/?id=1+union+select+1", ip=ip, **mark) == (200, "APLIKASI"), ip
    assert [(x["ip"], x["r"], x["v"]) for x in box.lines()] == [(x, "sqli", "log") for x in ("203.0.113.7", "100.64.0.9", "127.0.0.1")], "and all of it is in the log"
    for claimed in ("203.0.113.7", "100.64.0.9", "192.168.1.5"):  # Tailscale Funnel: from this Mac, with the visitor in this header
        waf.ask("toko.lab", "/?id=1+union+select+1", "Mozilla/5.0", **mark, **{"X-Forwarded-For": claimed})
        assert box.lines()[-1]["ip"] == claimed
    assert len(box.seen) == 6
    status, _, body = waf.ask("toko.lab", "/?id=1+union+select+1", "Mozilla/5.0", **mark)
    assert status == 200 and body.startswith(b"macpanel-test|") and len(box.seen) == 6
    waf.ask("toko.lab", "/", "Mozilla/5.0", **{waf.TEST: "2"})
    assert len(box.seen) == 7


@real
def test_a_password_or_maintenance_is_not_in_the_way(box, capsys):  # noqa: F811
    (box.tmp / "users").write_text("tim:{PLAIN}sandi\n")
    box.add("toko", own=f'auth_basic "Tim"; auth_basic_user_file {box.tmp}/users;')
    waf.change(lambda s: s["pages"].update(toko={"maint": True, "note": "", "html": {}}))
    box.start()
    assert tried(capsys)[1] == {**dict.fromkeys(RULES, "logged"), "env": "stopped", "git": "stopped"} and box.seen == []


@real
def test_nginx_that_still_runs_with_an_older_configuration_is_told(box, capsys):  # noqa: F811
    """The files are new, but nginx has not loaded them: what it does not know as a test would go to the app."""
    box.add("toko")
    waf.install()
    new = (box.dir / "guard/server.conf").read_text()
    (box.dir / "guard/server.conf").write_text("\n".join(x for x in new.splitlines() if "mp_test" not in x))
    box.start(install=False)
    (box.dir / "guard/server.conf").write_text(new)
    assert "nginx belum memakai penjagaan versi ini" in refusal(capsys) and box.seen == []


def test_a_site_that_cannot_be_tested_says_why(box, capsys, monkeypatch):  # noqa: F811
    asked = []
    monkeypatch.setattr(waf, "ask", lambda *a, **k: asked.append(a))
    box.add("toko")
    assert "belum dijaga WAF" in refusal(capsys), "nothing is installed yet"
    waf.install()
    (box.dir / "snippets/devices.conf").write_text("allow 127.0.0.1;\ndeny all;\n")
    box.add("khusus", guard="include %(d)s/snippets/devices.conf;")
    assert "belum dijaga WAF" in refusal(capsys, "khusus")
    server = box.dir / "guard/server.conf"
    text = server.read_text()
    server.write_text(text.replace("$mp_test", "$mp_lain"))
    assert "belum dijaga WAF" in refusal(capsys), "the files of an older version"
    server.write_text(text)
    (box.dir / "sites/toko.conf").rename(box.dir / "sites/toko.conf.disabled")
    assert "sedang dijeda" in refusal(capsys)
    assert "tidak ada" in refusal(capsys, "tiada")
    (box.dir / "sites/panel.conf").write_text("server {}")
    assert "panel tidak dijaga" in refusal(capsys, "panel") and asked == []


def test_an_nginx_that_is_off_or_does_not_know_the_site_is_told(box, capsys, monkeypatch):  # noqa: F811
    box.add("toko")
    waf.install()
    assert "nginx tidak menjawab" in refusal(capsys)

    def unknown(*a, **k):
        raise ssl.SSLError("tlsv1 unrecognized name")  # ssl_reject_handshake, for a site that is not loaded yet

    monkeypatch.setattr(waf, "ask", unknown)
    assert "muat ulang nginx" in refusal(capsys)


def test_looking_for_settings_in_an_answer_does_not_take_long():
    began = time.monotonic()
    assert not any(rx.search(b) for _, rx in waf.SECRETS.values() for b in (b"\n" * 65536, b" " * 65536, b"a" * 65536, b"a\n" * 32768, b"export " * 9000))
    assert time.monotonic() - began < 2


# ---------------------------------------------------------------- .env and .git


@real
def test_files_that_can_really_be_read_are_found(box, capsys):  # noqa: F811
    root = box.add("toko", serve=STATIC)
    aman = box.add("aman", serve=HIDDEN + STATIC)
    for r in (root, aman):
        (r / ".env").write_text("APP_KEY=rahasia-contoh\n")
        (r / ".git").mkdir()
        (r / ".git/HEAD").write_text("ref: refs/heads/main\n")
    box.start()
    _, got, d = tried(capsys)
    assert (got["env"], got["git"], d["ok"]) == ("passed", "passed", True) and "rahasia" not in json.dumps(d)
    assert [tried(capsys, "aman")[1][k] for k in ("env", "git")] == ["stopped", "stopped"]
    (root / ".env").write_text("")
    assert tried(capsys)[1]["env"] == "passed", "an empty one today is a full one tomorrow"
    mode("toko", "block")
    assert [tried(capsys)[1][k] for k in ("env", "git")] == ["stopped", "stopped"], "the WAF refuses both"


ENV = b"# contoh\nexport APP_KEY='abc'\n"
ANSWERS = [
    ("text/html", b"<!doctype html><script>\nx = 1;\n</script>", "stopped"),  # the front page of an app in the browser, for every address
    ("application/json", b'{"ok": true}', "stopped"),
    ("text/plain", b"halo", "stopped"),  # a small app that says the same everywhere
    ("text/html; charset=UTF-8", ENV, "passed"),  # PHP gives everything this type
    ("text/plain", ENV, "passed"),
]


@real
def test_an_app_that_answers_every_address_is_no_leak(box, capsys):  # noqa: F811
    box.add("toko")
    box.start()
    for kind, body, result in ANSWERS:
        box.answers["*"] = (200, kind, body)
        assert tried(capsys)[1]["env"] == result, (kind, body)
    box.answers = {"/.env": (200, "application/octet-stream", b""), "*": (200, "text/plain", b"halo")}
    assert tried(capsys)[1]["env"] == "passed", "something else than the app says everywhere"
    box.answers = {"*": (302, "text/html", b""), "/.git/HEAD": (200, "text/html", b"ab" * 20 + b"\n")}
    assert [tried(capsys)[1][k] for k in ("env", "git")] == ["stopped", "passed"]


@real
def test_an_app_that_is_down_is_not_called_safe(box, capsys):  # noqa: F811
    box.add("toko", serve=PROXY.replace("%(app)d", "1"))
    box.start()
    _, got, d = tried(capsys)
    assert (got["env"], got["git"], got["sqli"], d["ok"]) == ("error", "error", "logged", False)


@real
def test_what_people_read_in_a_terminal(box, capsys):  # noqa: F811
    box.add("toko")
    box.start()
    capsys.readouterr()
    waf.waf_cmd(SimpleNamespace(act="test", name="toko", json=False))
    out = capsys.readouterr().out
    assert "sqli       logged" in out and out.startswith("toko: log")


def test_the_samples_are_what_the_rules_look_for():
    """Without nginx, so that a changed rule or sample is seen on every machine."""
    for rid, var, rx in waf.RULES:
        path, agent = waf.sample(rid)
        assert re.search(rx, agent if var == "$http_user_agent" else path, re.I), rid
        assert path.startswith(pages.PEEK) and agent.endswith(waf.PROBE)
