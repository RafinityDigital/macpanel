"""`macpanel waf body`: what the owner chooses, what the panel reads, and where the choice goes when a site is copied, removed, paused or restored."""

import json
from types import SimpleNamespace

import pytest
from formkit import IP, forms, real, until, without_lsof  # noqa: F401
from labcli import cli, formbox, formset, nginx, public, waf, wafbody

APP = "server {\n    listen 443 ssl;\n    server_name %s.lab;\n    location / { proxy_pass http://127.0.0.1:3100; }\n}\n"


@pytest.fixture
def ng(tmp_path, monkeypatch):
    """Two sites and an nginx that agrees unless n.bad is set. n.sent: the settings that went to the program; n.why: what it says about them."""
    d = tmp_path / "nginx"
    for x in ("sites", "snippets", "public"):
        (d / x).mkdir(parents=True)
    for s in ("toko", "blog"):
        (d / f"sites/{s}.conf").write_text(APP % s)
    (d / "snippets/tailnet_only.conf").write_text("allow 127.0.0.1;\ndeny all;\n")
    (d / "nginx.conf").write_text(f"http {{\n    include {d}/sites/*.conf;\n    include {d}/public/*.conf;\n}}\n")
    n = SimpleNamespace(dir=d, bad="", why="", sent=[], state=d / "guard/guard.json", loads=0)
    test = lambda: SimpleNamespace(returncode=int(bool(n.bad)), stdout="", stderr=n.bad)

    def reload():
        n.loads += 1
        return n.bad

    for m, values in {
        waf: {"NG": d, "DIR": d / "guard", "STATE": n.state, "INCLUDE_HTTP": f"include {d}/guard/http[.]conf;", "INCLUDE_SERVER": f"include {d}/guard/server[.]conf;"},
        public: {"SITES": d / "sites", "SETTINGS": n.state, "CONF_DIR": d / "public", "PUBLIC_DIR": tmp_path / "state", "NGINX_CONF": d / "nginx.conf", "reload_nginx": reload},
        nginx: {"NGINX_CONF": d / "nginx.conf", "nginx_test": test, "reload_error": reload},
        formbox: {"supported": lambda: True, "follow": lambda sites, again=False, passes=None: n.sent.append(sites) or n.why},
    }.items():
        for k, v in values.items():
            monkeypatch.setattr(m, k, v)
    monkeypatch.setattr(public.siteroots, "conf_of", lambda name: d / f"sites/{name}.conf")
    without_lsof(monkeypatch)
    assert waf.install() == ""
    return n


def body(*argv):
    a = cli.build_parser().parse_args(["waf", "body", *argv])
    return wafbody.body_cmd(a)


def shown(capsys, *argv):
    capsys.readouterr()
    body(*argv, "--json")
    return json.loads(capsys.readouterr().out)


def opened(name, port=8450):
    public.conf_path(name).write_text(public.build_conf(name, port, (public.SITES / f"{name}.conf").read_text()))


def kept(n):
    return json.loads(n.state.read_text())["body"]["sites"]


# ---------------------------------------------------------------- choosing


def test_an_open_site_is_noted_until_the_owner_chooses(ng, capsys):
    opened("toko")
    assert public.form_now("toko") == "log" and kept(ng) == {}
    [blog, toko] = shown(capsys, "status")["sites"]
    assert toko == {"site": "toko", "mode": "log", "now": "log", "chosen": False, "public": True, "profile": "common", "allow": []} and not blog["public"]
    for mode in ("block", "off", "log"):
        body("set", "toko", mode)
        assert public.form_now("toko") == mode and kept(ng)["toko"] == {"mode": mode, "allow": []}
        assert set(ng.sent[-1]) == (set() if mode == "off" else {"toko"}), "the program gets only the sites that use it"
    assert shown(capsys, "status")["sites"][1]["chosen"]
    assert "macpanel waf body" not in public.conf_path("toko").read_text()


def test_the_choice_waits_for_a_site_that_is_not_open(ng, capsys):
    body("set", "blog", "block")
    out = capsys.readouterr().out
    assert "OK: isi formulir blog" in out and "begitu blog dibuka" in out and not public.conf_path("blog").exists()
    opened("blog")
    assert public.form_now("blog") == "block"


def test_a_refusal_of_nginx_changes_nothing(ng, capsys):
    opened("toko")
    body("set", "toko", "log")
    old, conf = ng.state.read_text(), public.conf_path("toko").read_text()
    ng.bad = "[emerg] no"
    with pytest.raises(SystemExit):
        body("set", "toko", "block")
    assert ng.state.read_text() == old and public.conf_path("toko").read_text() == conf and "pengaturan lama dikembalikan" in capsys.readouterr().err


def test_without_the_program_nothing_pretends_to_refuse(ng, monkeypatch, capsys):
    monkeypatch.setattr(formbox, "supported", lambda: False)
    opened("toko")
    assert public.form_now("toko") == "off" and "mirror" not in public.conf_path("toko").read_text()
    with pytest.raises(SystemExit):
        body("set", "toko", "block")
    assert "Perbarui MacPanel" in capsys.readouterr().err and kept(ng) == {}
    d = shown(capsys, "status")
    assert (d["running"], d["why"]) == (False, "missing")
    body("set", "toko", "off")
    assert kept(ng) == {"toko": {"mode": "off", "allow": []}}


def test_a_listener_from_a_moment_without_the_program_comes_back(ng, monkeypatch, capsys):
    """An update replaces the panel. `macpanel nginx reload` at that moment writes the listeners without it, and nobody would have noticed."""
    opened("toko")
    body("set", "toko", "block")
    with monkeypatch.context() as m:
        m.setattr(formbox, "supported", lambda: False)
        public.sync()
        assert public.form_now("toko") == "off"
        with pytest.raises(SystemExit):
            body("_heal")
    capsys.readouterr()
    monkeypatch.setattr(formbox, "look", lambda: (said(), ""))
    d = shown(capsys, "status")
    assert (d["why"], d["sites"][1]["mode"], d["sites"][1]["now"]) == ("stopped", "block", "off")
    body("_heal")
    assert public.form_now("toko") == "block" and shown(capsys, "status")["running"] and set(ng.sent[-1]) == {"toko"}


def test_a_program_that_is_away_is_told_and_the_choice_stays(ng, capsys):
    opened("toko")
    ng.why = formbox.WHY["stopped"]
    body("set", "toko", "block")
    assert "PERINGATAN: isi formulir di alamat publik belum diperiksa: programnya tidak berjalan" in capsys.readouterr().out and public.form_now("toko") == "block"
    with pytest.raises(SystemExit):
        body("_heal")


def test_both_ports_in_use(ng, monkeypatch, capsys):
    opened("toko")
    monkeypatch.setattr(public, "sh", lambda *a, **k: SimpleNamespace(stdout="nginx", stderr="", returncode=0))
    with pytest.raises(SystemExit):
        body("set", "toko", "block")
    assert "port 8500 dan 8550 dipakai program lain" in capsys.readouterr().err and public.form_now("toko") == "log" and "toko" not in kept(ng)
    monkeypatch.setattr(public, "sh", lambda a, **k: SimpleNamespace(stdout="x" if "-iTCP:8500" in a else "", stderr="", returncode=0))
    body("set", "toko", "block")
    assert "listen 127.0.0.1:8550;" in public.conf_path("toko").read_text()
    monkeypatch.setattr(public, "sh", lambda *a, **k: SimpleNamespace(stdout="nginx", stderr="", returncode=0))
    assert public.sync() == {}, "the port that nginx itself has in use for this stays"


# ---------------------------------------------------------------- what is allowed


def test_allow_and_revoke(ng, capsys):
    opened("toko")
    loads = ng.loads
    body("allow", "toko", "--page", "/tulisan/simpan", "--rule", "941100", "--field", "isi")
    body("allow", "toko", "--page", "/hook/*")
    body("allow", "toko", "--page", "/hook/*")
    rows = [{"rule": 941100, "page": "/tulisan/simpan", "field": "isi"}, {"rule": 0, "page": "/hook/*", "field": ""}]
    assert kept(ng)["toko"] == {"allow": rows} and ng.sent[-1]["toko"]["allow"] == rows and ng.loads == loads, "nginx has nothing to do with it"
    assert shown(capsys, "status")["sites"][1] == {"site": "toko", "mode": "log", "now": "log", "chosen": False, "public": True, "profile": "common", "allow": rows}, "still not chosen"
    with pytest.raises(SystemExit):
        body("revoke", "toko", "--page", "/lain")
    body("revoke", "toko", "--page", "/hook/*")
    body("revoke", "toko", "--page", "/tulisan/simpan", "--rule", "941100", "--field", "isi")
    assert kept(ng) == {} and ng.sent[-1]["toko"]["allow"] == []


@pytest.mark.parametrize(
    "argv",
    [
        ("--page", "tulisan"), ("--page", "/a?b=1"), ("--page", "/a*b"), ("--page", '/a" "x'), ("--page", "/a\nb"), ("--page", "/*"), ("--page", "/" + "a" * 201), ("--page", "/a", "--rule", "5"),
        ("--page", "/a", "--rule", "-941100"), ("--page", "/a", "--rule", "941100", "--field", "a b"), ("--page", "/a", "--rule", "941100", "--field", "a,ctl:x"), ("--page", "/a", "--field", "isi"),
    ],
)  # fmt: skip
def test_only_a_plain_page_rule_and_field_are_taken(ng, argv):
    with pytest.raises(SystemExit):
        body("allow", "toko", *argv)
    assert kept(ng) == {} and not ng.sent


def test_a_field_can_be_allowed_for_every_row(ng):
    for field in ("json.baris.*.catatan", "baris[*][isi]", "a.*.*.b", "*"):
        assert formset.allowed({"rule": 941100, "page": "/impor", "field": field})["field"] == field
    for field in ("is*", "*isi", "json.*x.a", "a.**.b", "a.*.b c"):
        with pytest.raises(ValueError, match="kolom"):
            formset.allowed({"rule": 941100, "page": "/impor", "field": field})


def test_a_page_with_a_key_in_it_is_allowed_for_every_key(ng):
    """The log says *** for the key, and the panel offers what the log says."""
    body("allow", "toko", "--page", "/reset/***/simpan")
    assert kept(ng)["toko"]["allow"] == [{"rule": 0, "page": "/reset/*", "field": ""}]


def test_settings_that_the_program_refuses_go_back(ng, capsys):
    body("allow", "toko", "--page", "/a")
    ng.why = formbox.WHY["config"]
    with pytest.raises(SystemExit):
        body("allow", "toko", "--page", "/b")
    assert [x["page"] for x in kept(ng)["toko"]["allow"]] == ["/a"] and "tidak diubah" in capsys.readouterr().err


def test_at_most_two_hundred(ng):
    s = waf.load()
    s["body"]["sites"]["toko"] = {"allow": [{"rule": 0, "page": f"/{i}", "field": ""} for i in range(formset.MAX_ALLOWED)]}
    waf.keep(s)
    with pytest.raises(SystemExit):
        body("allow", "toko", "--page", "/lagi")


# ---------------------------------------------------------------- damaged settings


def test_damage_never_stops_a_site_from_refusing(ng):
    opened("toko")
    body("set", "toko", "block")
    for text in ("{", "[]", '{"body": 5}', '{"body": {"sites": {"toko": {"mode": "apa"}}}}', '{"body": {"sites": {"toko": 5}}}'):
        ng.state.write_text(text)
        public.sync()
        assert public.form_now("toko") == "block", text
    ng.state.write_text("{")
    assert waf.apply(waf.load()) == "" and kept(ng) == {"toko": {"mode": "block", "allow": []}}


def test_a_wrong_exception_is_left_out_and_the_rest_stays(ng, capsys):
    good = {"rule": 941100, "page": "/a", "field": "isi"}
    bad = [{"rule": "941100", "page": "/a", "field": ""}, {"rule": 1, "page": "/a", "field": ""}, 5, {"page": "/a"}, {"rule": 0, "page": '/a" ctl:', "field": ""}]
    d = json.loads(ng.state.read_text())
    ng.state.write_text(json.dumps({**d, "body": {"sites": {"toko": {"mode": "log", "allow": [*bad, good, good]}}}}))
    opened("toko")
    assert public.form_sites()["toko"]["allow"] == [good]
    assert shown(capsys, "status")["sites"][1]["allow"] == [good]


# ---------------------------------------------------------------- what the panel reads


def said(**kw):
    return {"v": 1, "started": 1798700000, "config": "x", "error": "", "crs": "4.25.0", "checked": 7, "blocked": 1, "would": 2, "skipped": {"big": 3}, "dropped": 4, **kw}


def test_status(ng, monkeypatch, capsys):
    monkeypatch.setattr(formbox, "look", lambda: (said(), ""))
    d = shown(capsys, "status")
    assert (d["running"], d["why"], d["since"]) == (False, "unused", 0), "nobody is open, so nothing runs"
    opened("toko")
    d = shown(capsys, "status")
    assert (d["running"], d["why"], d["since"], d["limit"], d["rules"]) == (True, "", 1798700000, 131072, "4.25.0")
    assert d["counts"] == {"checked": 7, "blocked": 1, "would": 2, "skipped": {"big": 3, "fields": 0, "busy": 0, "encoded": 0}, "dropped": 4}
    for why in ("stopped", "stuck", "config"):
        monkeypatch.setattr(formbox, "look", lambda: ({}, why))
        d = shown(capsys, "status")
        assert (d["running"], d["why"], d["counts"]["checked"]) == (False, why, 0)
    monkeypatch.setattr(formbox, "look", lambda: (said(checked="x", skipped=5, started=-1, crs=None), ""))
    d = shown(capsys, "status")
    assert d["counts"]["checked"] == 0 and d["since"] == 0 and d["rules"] == ""
    body("status")
    assert "toko" in capsys.readouterr().out


def row(i, **kw):
    return {
        "t": 1798700000 + i,
        "h": "toko",
        "i": f"{i:08x}",
        "ip": IP,
        "m": "POST",
        "u": "/simpan",
        "v": "would",
        "n": 10,
        "why": "",
        "r": [{"id": 941100, "k": "xss", "f": ["isi"], "s": 5, "l": i % 2 == 0}],
        **kw,
    }


def test_found(ng, capsys):
    formbox.LOG.parent.mkdir(parents=True, exist_ok=True)
    assert shown(capsys, "found") == {"rows": [], "more": False}
    lines = [json.dumps(row(i, h="blog" if i % 3 == 0 else "toko")) for i in range(150)]
    lines[10:10] = [
        "",
        "{",
        "[]",
        "5",
        json.dumps(row(1, v="apa")),
        json.dumps(row(1, h="../x")),
        json.dumps(row(1, u=5)),
        json.dumps({"t": 1}),
        json.dumps(row(1, u="/a\nb")),
        json.dumps(row(True) | {"t": True}),
    ]
    formbox.LOG.write_text("\n".join(lines) + '\n{"t": 17987')
    d = shown(capsys, "found")
    assert len(d["rows"]) == 100 and d["more"] and [x["i"] for x in d["rows"][:2]] == ["00000095", "00000094"], "the newest first, and half a line at the end is no finding"
    d = shown(capsys, "found", "--limit", "500", "blog")
    assert len(d["rows"]) == 50 and not d["more"] and {x["h"] for x in d["rows"]} == {"blog"}
    assert shown(capsys, "found", "--limit", "1")["rows"] == [row(149)]
    body("found", "--limit", "2")
    assert "941100 xss isi" in capsys.readouterr().out
    for n in ("0", "20001"):
        with pytest.raises(SystemExit):
            body("found", "--limit", n)


def test_found_since(ng, capsys):
    """The panel asks for the last minutes only, and for all of them: an attack must not hide behind hundreds of requests that are the same."""
    formbox.LOG.parent.mkdir(parents=True, exist_ok=True)
    rows = [row(i) for i in range(1500)]
    rows[1490], rows[1495] = rows[1495], rows[1490]  # requests that were looked at side by side
    formbox.LOG.write_text("".join(json.dumps(x) + "\n" for x in rows))
    d = shown(capsys, "found", "--limit", "20000", "--since", str(rows[0]["t"] + 1492))
    assert sorted(x["t"] - rows[0]["t"] for x in d["rows"]) == [*range(1492, 1500)] and not d["more"]
    assert len(shown(capsys, "found", "--limit", "20000", "--since", str(rows[0]["t"]))["rows"]) == 1500


def test_found_shows_no_more_than_was_agreed(ng, capsys):
    """The program reads what strangers send. Something else in its log than a name of a field is not passed on."""
    formbox.LOG.parent.mkdir(parents=True, exist_ok=True)
    formbox.LOG.write_text(json.dumps(row(1, isi="NILAI", r=[{"id": 941100, "k": "baru", "f": ["isi", "NILAI KIRIMAN", "?", "a", "b", "c", "d"], "s": 5, "l": "NILAI", "v": "NILAI"}])) + "\n")
    [x] = shown(capsys, "found")["rows"]
    assert "NILAI" not in json.dumps(x) and x["r"] == [{"id": 941100, "k": "other", "f": ["isi", "?", "a", "b", "c"], "s": 5, "l": False}]


def test_a_large_log_is_read_from_the_end(ng, capsys, monkeypatch):
    formbox.LOG.parent.mkdir(parents=True, exist_ok=True)
    formbox.LOG.write_text("".join(json.dumps(row(i)) + "\n" for i in range(3000)))
    monkeypatch.setattr(wafbody, "READ", 20_000)
    d = shown(capsys, "found", "--limit", "500")
    assert 50 < len(d["rows"]) < 200 and d["rows"][0]["i"] == f"{2999:08x}"


# ---------------------------------------------------------------- copies, removal, backup


def test_a_copy_takes_the_exceptions_along_and_does_not_refuse(ng):
    body("allow", "toko", "--page", "/hook/*")
    body("set", "toko", "block")
    waf.follow_forms("toko", "blog")
    assert kept(ng)["blog"] == {"allow": [{"rule": 0, "page": "/hook/*", "field": ""}]}
    body("set", "toko", "off")
    waf.follow_forms("toko", "blog")
    assert kept(ng)["blog"]["mode"] == "off"
    waf.forget("blog")
    waf.follow_forms("blog", "toko")
    assert "blog" not in kept(ng) and kept(ng)["toko"]["mode"] == "off", "a site without settings changes nothing"


def test_a_removed_site_leaves_nothing(ng):
    body("set", "toko", "block")
    waf.forget("toko")
    assert kept(ng) == {}


def test_what_a_backup_says_about_a_site(ng):
    x = {"mode": "block", "allow": [{"rule": 0, "page": "/hook/*", "field": ""}]}
    old = json.dumps({"body": {"sites": {"toko": x, "blog": {"allow": []}}}})
    assert waf.forms_before(old, "toko") and kept(ng) == {"toko": x}
    assert not waf.forms_before(old, "blog") and not waf.forms_before(old, "lain")
    body("set", "toko", "log")
    assert not waf.forms_before(old, "toko") and kept(ng)["toko"]["mode"] == "log", "what was chosen since then wins"
    for text in (None, "", "{", "[]", '{"body": 5}', '{"body": {"sites": {"blog": 5}}}'):
        assert not waf.forms_before(text, "blog")


def test_the_rest_of_the_settings_stays_what_it_was(ng):
    body("set", "toko", "block")
    waf.set_site(SimpleNamespace(name="toko", mode="block", rate=5, login=None))
    assert kept(ng)["toko"]["mode"] == "block" and json.loads(ng.state.read_text())["sites"]["toko"]["rate"] == 5
    assert waf.load()["public"] == {}, "no choice about https or a password was made for him"


def test_how_a_paused_or_closed_site_leaves_the_program(ng, monkeypatch):
    opened("toko")
    opened("blog", 8451)
    monkeypatch.setattr(public, "fixed_state", lambda n: None)
    monkeypatch.setattr(public, "off_one", lambda n: public.conf_path(n).unlink())
    (public.SITES / "toko.conf").rename(public.SITES / "toko.conf.disabled")
    public.sync()
    assert set(ng.sent[-1]) == {"blog"}


def test_an_update_notes_what_was_open_already(ng):
    """`macpanel setup upgrade` and `macpanel nginx reload`. Nothing goes on to refuse, and what is off stays off."""
    body("set", "blog", "off")
    for name, port in (("toko", 8450), ("blog", 8451)):
        public.conf_path(name).write_text(public.build_conf(name, port, (public.SITES / f"{name}.conf").read_text(), body="off"))
    assert public.renew() == "" and (public.form_now("toko"), public.form_now("blog")) == ("log", "off")
    assert public.renew() == "" and set(ng.sent[-1]) == {"toko"} and kept(ng) == {"blog": {"mode": "off", "allow": []}}


def test_the_program_is_there_before_nginx_asks_and_leaves_after_it(ng, monkeypatch, capsys):
    """And a site is opened whatever the program does."""
    monkeypatch.undo()
    order = []
    monkeypatch.setattr(public, "CONF_DIR", ng.dir / "public")
    monkeypatch.setattr(public, "SETTINGS", ng.state)
    monkeypatch.setattr(public, "nginx_test", lambda: SimpleNamespace(returncode=0, stdout="", stderr=""))
    monkeypatch.setattr(public, "sh", lambda a, **k: order.append("nginx"))
    monkeypatch.setattr(formbox, "follow", lambda sites, again=False, passes=None: order.append(sorted(sites)) or "programnya tidak berjalan")
    f = public.conf_path("toko")
    f.write_text(f"proxy_pass http://unix:{formset.RUN}/log.sock;")
    assert public.reload_nginx() == "" and order == [["toko"], "nginx"] and "PERINGATAN" in capsys.readouterr().out
    f.unlink()
    order.clear()
    assert public.reload_nginx() == "" and order == ["nginx", []]


# ---------------------------------------------------------------- with a real nginx


@real
def test_changing_the_mode_of_an_open_site(forms):  # noqa: F811
    """nginx takes every change while the site is open."""
    forms.add("toko")
    forms.start()
    for mode in ("block", "log", "off", "block"):
        body("set", "toko", mode)
        assert public.form_now("toko") == mode
        want = 403 if mode == "block" else 200
        until(lambda want=want: forms.ask("toko", "/x", "POST", b"tolak-ini").status == want)
        assert forms.ask("toko", "/x", "POST", b"tolak-ini").status == want, mode
        assert forms.ask("toko", "/x", "POST", b"a=1").json["n"] == 3
