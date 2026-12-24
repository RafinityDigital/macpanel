"""Tes `lab webrtc`: hanya Firefox yang punya sakelar, nilai lama dikembalikan persis. `defaults` selalu tiruan; berkas preferensi asli tidak disentuh."""

import plistlib
import types

import pytest
from labcli import proxysrc as P
from labcli import webrtc as W


class Defaults:
    def __init__(self):
        self.user, self.admin, self.fail, self.calls = {}, {}, "", []

    def __call__(self, argv, timeout=30, input=None):
        self.calls.append(argv)
        assert argv[0] == "/usr/bin/defaults" and argv[2] in (W.USER_DOMAIN, W.ADMIN_DOMAIN)
        d = self.user if argv[2] == W.USER_DOMAIN else self.admin
        rc, out = 0, ""
        if argv[1] == "export":
            out = plistlib.dumps(d).decode()
        else:
            assert argv[2] == W.USER_DOMAIN, "tidak pernah menulis ke domain administrator"
            if self.fail and self.fail in argv[3]:
                rc = 1
            elif argv[1] == "delete":
                d.pop(argv[3])
            else:
                d[argv[3]] = {"-bool": lambda v: v == "true", "-int": int, "-float": float, "-string": str}[argv[4]](argv[5])
        return types.SimpleNamespace(returncode=rc, stdout=out, stderr="")


@pytest.fixture()
def ff(tmp_path, monkeypatch):
    for app in ("Google Chrome", "Firefox", "Safari"):
        (tmp_path / "Apps" / f"{app}.app").mkdir(parents=True)
    monkeypatch.setattr(W, "APP_DIRS", (str(tmp_path / "Apps"),))
    monkeypatch.setattr(W, "STATE", tmp_path / "cfg" / "webrtc.json")
    return Defaults()


def test_only_installed_browsers_and_only_firefox_can_be_set(ff):
    rows = {b["id"]: b for b in W.status(ff)["browsers"]}
    assert set(rows) == {"chrome", "firefox", "safari"}
    assert [i for i, b in rows.items() if b["can_set"]] == ["firefox"] and rows["firefox"]["on"] is False and rows["chrome"]["on"] is None


@pytest.mark.parametrize("before", [{}, {"Homepage__URL": "http://a", "EnterprisePoliciesEnabled": False, f"Preferences__{W.PREF}__Value": True}])
def test_on_then_off_restores_exactly_what_was_there(ff, before):
    ff.user = dict(before)
    W.turn_on(ff)
    W.turn_on(ff)
    assert W.WANT.items() <= ff.user.items() and W.firefox(ff)["on"] and ff.user.get("Homepage__URL") == before.get("Homepage__URL")
    assert W.STATE.stat().st_mode & 0o077 == 0
    W.turn_off(ff)
    assert ff.user == before and not W.STATE.exists()
    W.turn_off(ff)
    assert ff.user == before


def test_values_changed_by_someone_else_are_left_alone(ff):
    W.turn_on(ff)
    ff.user[f"Preferences__{W.PREF}__Status"] = "default"
    W.turn_off(ff)
    assert ff.user == {f"Preferences__{W.PREF}__Status": "default"}


@pytest.mark.parametrize("admin,user,why", [({"DisableMacOSUserPolicies": True}, {}, "admin"), ({f"Preferences__{W.PREF}__Value": True}, {}, "admin"), ({}, {"Preferences": "{}"}, "custom")])
def test_refused_when_it_would_not_work(ff, err_code, admin, user, why):
    ff.admin, ff.user = admin, dict(user)
    row = next(b for b in W.status(ff)["browsers"] if b["id"] == "firefox")
    assert (row["can_set"], row["on"], row["why"]) == (False, False, why)
    with pytest.raises(P.SourceError) as e:
        W.turn_on(ff)
    assert err_code(str(e.value))[0] == f"err.warp.webrtc_{why}" and ff.user == user


@pytest.mark.parametrize("other", [{}, {"Homepage__URL": "http://a"}])
def test_it_can_be_turned_off_without_a_record_of_the_original(ff, other):
    """Kebijakan yang sama ditulis sendiri, atau catatannya hilang bersama ~/.config: sakelarnya tampil menyala, dan mematikannya dijawab OK tanpa mengubah apa pun."""
    ff.user = {**W.WANT, **other}
    assert not W.STATE.exists() and W.firefox(ff)["on"]
    W.turn_off(ff)
    assert not W.firefox(ff)["on"] and ff.user == {"EnterprisePoliciesEnabled": True, **other}, "kebijakan lain mungkin masih dipakai"
    before = dict(ff.user)
    W.turn_off(ff)
    assert ff.user == before


def test_a_failed_write_is_undone(ff):
    ff.fail = "__Status"
    with pytest.raises(P.SourceError, match="gagal menulis"):
        W.turn_on(ff)
    assert ff.user == {} and not W.STATE.exists()


def test_refused_without_firefox(ff, monkeypatch):
    monkeypatch.setattr(W, "APP_DIRS", ())
    with pytest.raises(P.SourceError, match="tidak terpasang"):
        W.turn_on(ff)
    assert W.status(ff) == {"browsers": []}
