"""macpanel sys security: the ways to sign in over SSH are read in the order sshd uses. Only temporary files; the config of this machine is not touched."""

import json
from types import SimpleNamespace

from labcli import sysinfo as S


def cfg(tmp_path, main, **drop):
    d = tmp_path / "sshd_config.d"
    d.mkdir()
    for name, text in drop.items():
        (d / f"{name}.conf").write_text(text)
    p = tmp_path / "sshd_config"
    p.write_text(main)
    return p


INCLUDE = "Include sshd_config.d/*\n"


def test_drop_in_wins_when_included_first(tmp_path):
    r = S.ssh_login(cfg(tmp_path, INCLUDE + "PasswordAuthentication yes\n", a="PasswordAuthentication no\n"))
    assert r["password_auth"] == {"value": "no", "is_default": False}


def test_main_file_wins_when_include_comes_last(tmp_path):
    r = S.ssh_login(cfg(tmp_path, "PasswordAuthentication yes\n" + INCLUDE, a="PasswordAuthentication no\n"))
    assert r["password_auth"]["value"] == "yes"


def test_first_drop_in_by_name_wins(tmp_path):
    r = S.ssh_login(cfg(tmp_path, INCLUDE, a="PermitRootLogin no\n", b="PermitRootLogin yes\n"))
    assert r["root_login"] == {"value": "no", "is_default": False}


def test_defaults_are_flagged_not_written_into_the_value(tmp_path):
    r = S.ssh_login(cfg(tmp_path, "# PasswordAuthentication no\n"))
    assert r["password_auth"] == {"value": "yes", "is_default": True}
    assert r["root_login"] == {"value": "prohibit-password", "is_default": True}
    assert r["kbd_interactive"] == {"value": "yes", "is_default": True}


def test_match_block_is_not_the_general_rule(tmp_path):
    r = S.ssh_login(cfg(tmp_path, "PasswordAuthentication no\nMatch User tamu\n  PasswordAuthentication yes\n  PermitRootLogin yes\n"))
    assert r["password_auth"]["value"] == "no" and r["root_login"]["is_default"]


def test_old_name_equals_sign_quotes_and_case(tmp_path):
    r = S.ssh_login(cfg(tmp_path, 'ChallengeResponseAuthentication=no\npasswordauthentication "NO"\n'))
    assert r["kbd_interactive"]["value"] == "no" and r["password_auth"]["value"] == "no"


def test_unreadable_file_is_reported(tmp_path):
    p = cfg(tmp_path, INCLUDE + "PasswordAuthentication no\n")
    (tmp_path / "sshd_config.d/x.conf").mkdir()  # a folder: read_text fails with OSError
    r = S.ssh_login(p)
    assert r["password_auth"]["value"] == "no" and r["unreadable"] == [str(tmp_path / "sshd_config.d/x.conf")]


def test_include_loop_ends(tmp_path):
    r = S.ssh_login(cfg(tmp_path, "Include sshd_config\nPasswordAuthentication no\n"))
    assert r["password_auth"]["value"] == "no"


def test_sys_security_shape(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(S, "SSHD_CONFIG", cfg(tmp_path, "PasswordAuthentication no\n"))
    for out, want in (("Firewall is enabled. (State = 1)", True), ("Firewall is disabled. (State = 0)", False), ("", None)):
        monkeypatch.setattr(S, "sh", lambda argv, out=out: SimpleNamespace(stdout=out))
        S.sys_security()
        d = json.loads(capsys.readouterr().out)
        assert d["firewall"] is want and set(d) == {"firewall", "ssh"}
