"""`macpanel public auth`: the password that only the public address asks for. What a visitor gets is asked of a real nginx (skipped where nginx is not installed)."""

import json
from types import SimpleNamespace

import pytest
from labcli import public, waf
from test_public_https import HTTP, HTTPS, lab, older, real
from test_public_https import box as web  # noqa: F401 - fixture

GOOD, WRONG = {"Authorization": "Basic dGltOnNhbmRp"}, {"Authorization": "Basic dGltOnNhbGFo"}  # tim:sandi, tim:salah
USERS = "tim:{PLAIN}sandi\n"
OWN = 'auth_basic "Tim"; auth_basic_user_file %s/users;'


@pytest.fixture
def box(web, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(public, "AUTH_DIR", tmp_path / "auth")
    web.users = tmp_path / "auth/toko.htpasswd"
    web.users.parent.mkdir()
    web.users.write_text(USERS)
    return web


def refused(capsys, *argv):
    capsys.readouterr()
    with pytest.raises(SystemExit):
        lab(*argv)
    return capsys.readouterr().err


def answers(box):
    """The status codes: without a password, with a wrong one, with the right one."""
    return [box.ask("/", headers=HTTPS | h)[0] for h in ({}, WRONG, GOOD)]


# ---------------------------------------------------------------- a real nginx


@real
def test_the_public_address_asks_and_the_site_itself_does_not_change(box, capsys):
    box.opened()
    site, state = (box.sites / "toko.conf").read_text(), public.state_path("toko").read_text()
    box.start()
    assert answers(box) == [200, 200, 200]
    lab("auth", "toko", "on")
    assert answers(box) == [401, 401, 200]
    assert box.ask("/app", headers=HTTPS)[0] == 401 and box.seen == [], "the app is not reached without it"
    lab("auth", "toko", "off")
    assert answers(box) == [200, 200, 200]
    assert (box.sites / "toko.conf").read_text() == site and public.state_path("toko").read_text() == state and box.jobs == [], "the .lab side, the address and the tunnel stay"
    assert capsys.readouterr().out.splitlines() == ["OK: alamat publik toko meminta kata sandi", "OK: alamat publik toko tidak lagi meminta kata sandi tambahan"]


@real
@pytest.mark.parametrize("text", [None, "", "\n\n", "rusak\n"], ids=["gone", "empty", "blank", "damaged"])
def test_without_users_nobody_gets_in(box, text):
    lab("auth", "toko", "on")
    box.opened()
    box.users.unlink() if text is None else box.users.write_text(text)
    box.start()
    assert all(code in (401, 403) for code in answers(box))
    assert box.ask("/app", headers=HTTPS | GOOD)[0] in (401, 403) and box.seen == []


@real
@pytest.mark.parametrize(
    "own, want",
    [
        (OWN, [401, 401, 200]),
        ('auth_basic "Tim";', [401, 401, 200]),  # without a file nginx lets everybody in
        ("auth_basic off;", [401, 401, 200]),
        ("auth_basic off; auth_basic_user_file %s/users;", [401, 401, 200]),
        ("auth_basic_user_file %s/users;", [401, 401, 200]),
        ('set $minta "off"; auth_basic $minta; auth_basic_user_file %s/users;', [401, 401, 200]),
        ("include %s/snippets/tim.conf;", [401, 401, 200]),
        ('# auth_basic "Tim";', [401, 401, 200]),
    ],
)
def test_a_site_with_a_password_of_its_own_asks_once(box, own, want):
    """nginx refuses either directive twice, and a site can carry only half of them."""
    (box.dir / "snippets/tim.conf").write_text(OWN % box.dir)
    box.site(own % box.dir if "%s" in own else own)
    lab("auth", "toko", "on")
    c = box.opened().read_text()
    assert c.count("auth_basic_user_file ") + ("snippets/tim.conf" in c) == 1
    box.start()
    assert answers(box) == want


@real
def test_a_place_that_the_site_leaves_open_stays_open(box):
    box.site("location /webhook { auth_basic off; return 204; }")
    lab("auth", "toko", "on")
    box.opened()
    box.start()
    assert box.ask("/webhook", headers=HTTPS)[0] == 204 and answers(box) == [401, 401, 200]


@real
def test_the_password_is_never_asked_for_over_http(box, capsys):
    """Also when the owner had turned https off before: that choice comes back when the password goes."""
    box.opened()
    lab("https", "toko", "off")
    box.start()
    assert box.ask("/", headers=HTTP)[0] == 200
    lab("auth", "toko", "on")
    assert box.ask("/", headers=HTTP)[0] == 307 and box.ask("/", headers=HTTP | GOOD)[0] == 307
    assert "macpanel public auth toko off" in refused(capsys, "https", "toko", "off") and box.ask("/", headers=HTTP)[0] == 307
    lab("auth", "toko", "off")
    assert box.ask("/", headers=HTTP)[0] == 200


@real
def test_what_is_blocked_stays_blocked_and_hidden_files_stay_hidden(box):
    waf.set_ip(SimpleNamespace(what="block", ip="203.0.113.0/24", note="", site=None))
    lab("auth", "toko", "on")
    box.opened()
    box.start()
    assert box.ask("/", headers=HTTPS | GOOD | {"CF-Connecting-IP": "203.0.113.5"})[0] == 403
    assert box.ask("/.env", headers=HTTPS | GOOD)[0] == 404 and box.ask("/.env", headers=HTTPS)[0] in (401, 404)


# ---------------------------------------------------------------- the setting


def rows(capsys):
    capsys.readouterr()
    lab("status", "--json")
    d = json.loads(capsys.readouterr().out)
    return {r["site"]: r["auth"] for r in d["tunnels"]}, d["auth"]


def asks(box):
    return public.ASKS in public.build_conf("toko", box.port, (box.sites / "toko.conf").read_text())


def test_it_is_off_until_the_owner_turns_it_on(box, capsys):
    box.site(name="blog")
    f, other = box.opened(), box.opened(name="blog")
    keep = other.read_text()
    assert "auth_basic" not in f.read_text() and rows(capsys) == ({"toko": False, "blog": False}, [])
    lab("auth", "toko", "on")
    assert "auth_basic" in f.read_text() and other.read_text() == keep and rows(capsys) == ({"toko": True, "blog": False}, ["toko"])


@pytest.mark.parametrize("text", [None, "", "rusak\n", ":\n"])
def test_it_needs_somebody_who_can_log_in(box, capsys, text):
    f = box.opened()
    before = f.read_text()
    box.users.unlink() if text is None else box.users.write_text(text)
    assert "belum punya pengguna" in refused(capsys, "auth", "toko", "on")
    assert f.read_text() == before and not waf.STATE.exists()


def test_the_setting_outlives_the_address_and_goes_with_the_site(box, capsys):
    lab("auth", "toko", "on")
    assert rows(capsys) == ({}, ["toko"]), "also before the site is opened"
    f = box.opened()
    lab("off", "toko")
    assert not f.exists() and rows(capsys) == ({}, ["toko"])
    waf.set_site(SimpleNamespace(name="toko", mode="block", rate=None, login=None))
    lab("https", "toko", "on")
    assert rows(capsys) == ({}, ["toko"]) and asks(box), "another setting of the same file keeps it"
    waf.forget("toko")
    assert rows(capsys) == ({}, []) and not asks(box)


@pytest.mark.parametrize(
    "text", [None, "{", "[]", '{"public": 7}', '{"public": {"toko": 7}}', '{"public": {"toko": {"auth": 1}}}', '{"public": {"toko": {"auth": "off"}}}', '{"public": {"toko": {"auth": null}}}'], ids=str
)
def test_damage_never_takes_the_password_away(box, capsys, text):
    lab("auth", "toko", "on")
    f = box.opened()
    waf.STATE.unlink() if text is None else waf.STATE.write_text(text)
    assert asks(box) and public.renew() == "" and public.ASKS in f.read_text() and rows(capsys)[1] == ["toko"]
    waf.set_site(SimpleNamespace(name="toko", mode="block", rate=None, login=None))  # writes the file anew
    assert asks(box) and json.loads(waf.STATE.read_text())["public"]["toko"]["auth"] is True
    lab("auth", "toko", "off")
    assert not asks(box)


def test_when_nginx_refuses_nothing_changes(box, capsys):
    f = box.opened()
    before = f.read_text()
    box.bad = "[emerg] boom"
    assert "[emerg] boom" in refused(capsys, "auth", "toko", "on")
    assert f.read_text() == before and rows(capsys) == ({"toko": False}, []) and box.reloads == 0


@pytest.mark.parametrize("name, why", [("panel", "situs sistem"), ("tidak-ada", "tidak ada"), ("../toko", "tidak ada")])
def test_a_site_that_cannot_be_public_has_no_password(box, capsys, name, why):
    assert why in refused(capsys, "auth", name, "on") and not waf.STATE.exists()


def test_an_update_leaves_the_listeners_of_others_alone(box):
    """The settings of 1.13 know nothing about it."""
    waf.DIR.mkdir()
    waf.STATE.write_text('{"public": {"toko": {"https": false}}}')
    f = box.opened()
    assert f.read_text() == older(box) and public.renew() == "" and box.reloads == 0


# ---------------------------------------------------------------- what is made from such a site


@real
def test_a_site_made_from_it_asks_for_the_same_password(box):
    lab("auth", "toko", "on")
    box.site(name="salinan")
    mine = public.auth_file("salinan")
    mine.write_text("lama:{PLAIN}sandi\n")  # of an older site with this name
    assert waf.follow_public("toko", "salinan") is True
    assert mine.read_text() == USERS and mine.stat().st_mode & 0o777 == 0o600 and public.locked_sites() == {"toko", "salinan"}
    f = public.conf_path("salinan")
    f.write_text(public.build_conf("salinan", box.port, (box.sites / "salinan.conf").read_text()))
    box.start()
    assert answers(box) == [401, 401, 200]


def test_a_site_without_that_password_passes_nothing_on(box):
    box.site(name="salinan")
    assert waf.follow_public("toko", "salinan") is False
    assert not public.auth_file("salinan").exists() and public.locked_sites() == set()


@real
def test_without_the_users_nobody_gets_in(box):
    lab("auth", "toko", "on")
    box.site(name="salinan")
    box.users.unlink()
    assert waf.follow_public("toko", "salinan") is True
    f = public.conf_path("salinan")
    f.write_text(public.build_conf("salinan", box.port, (box.sites / "salinan.conf").read_text()))
    box.start()
    assert all(code in (401, 403) for code in answers(box)) and box.seen == []


def test_the_password_of_every_address_is_not_replaced(box):
    lab("auth", "toko", "on")
    mine = public.auth_file("salinan")
    mine.write_text("milik:{PLAIN}sendiri\n")
    box.site(f'auth_basic "x"; auth_basic_user_file {mine};', name="salinan")
    assert waf.follow_public("toko", "salinan") is True and mine.read_text() == "milik:{PLAIN}sendiri\n"


def test_a_refusal_of_nginx_is_not_silent(box):
    lab("auth", "toko", "on")
    box.site(name="salinan")
    box.bad = "nginx: [emerg] rusak"
    with pytest.raises(waf.Problem, match="rusak"):
        waf.follow_public("toko", "salinan")
    assert public.locked_sites() == {"toko"}


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ('{"public": {"toko": {"https": true, "auth": true}, "blog": {"auth": false}, "api": {"https": false}}}', {"toko"}),
        ('{"public": {"toko": {"auth": "ya"}}}', {"toko"}),  # damaged: keep it locked
        ("{}", set()),
        ("{", None),
        ("[]", None),
        ('{"public": []}', None),
        ('{"public": {"toko": 1}}', None),
        (None, None),
    ],
)
def test_what_a_backup_says_about_the_password(text, want):
    assert waf.asked_before(text) == want
