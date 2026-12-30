"""macpanel db login with the REAL Homebrew binaries, only on temporary servers with their own folder and port (live data is not touched).

Run: MACPANEL_DB_INTEGRATION=1 pytest cli/tests/test_dblogin_integration.py. Skipped when the binaries of an engine are not installed.
"""

import io
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from labcli import cli, dbcore, dbslow, dbusers
from labcli import dbswitch as sw
from test_dblogin import OTHERS, from_shell
from test_dbslow_integration import ENABLED, PROBE, VER, server

ENGINES = ["mariadb", "mysql", "pgsql"]
PASSWORDS = ["sandi-baru-baru-baru", "it's (satu) ! *", '$campur"ganda\\', " spasi di ujung ", "é ü 漢字 🙂"]


@pytest.fixture(params=ENGINES)
def live(request, monkeypatch, tmp_path, capsys):
    """A real server whose first password is the one in db.env."""
    eng, load, cred = request.param, dbcore.load_root, tmp_path / "home/.config/macminiops"
    with server(eng, monkeypatch, tmp_path) as i:
        cred.mkdir(parents=True)
        i.key, i.home, i.env = sw.ROOT_KEY[eng], tmp_path / "home", cred / "db.env"
        i.env.write_text(f"{OTHERS}{i.key}={i.rootpw}\n")
        monkeypatch.setattr(dbcore, "load_root", load)
        monkeypatch.setattr(dbusers, "PG", i.bin)
        for m in (dbcore, dbusers):
            monkeypatch.setattr(m, "CRED", cred)

        def login(pw):
            monkeypatch.setattr(sys, "stdin", io.StringIO(f"{pw}\n"))
            capsys.readouterr()
            try:
                code = cli.HANDLERS["db"](cli.build_parser().parse_args(["db", "login", eng, "--password-stdin"])) or 0
            except SystemExit as e:
                code = e.code
            said = capsys.readouterr()
            assert pw not in said.out + said.err
            return code, said.out + said.err

        i.login = login
        yield i


def admin(i, sql):
    return (sw.pg_cli if i.eng == "pgsql" else sw.my_cli)(i, sql).stdout


def change(i, pw):
    """Somebody changes the password without the panel."""
    if i.eng == "pgsql":
        admin(i, f"ALTER ROLE dev PASSWORD {dbcore.lit(i.eng, pw)}")
    else:
        admin(i, "; ".join(f"ALTER USER 'root'@'{h}' IDENTIFIED BY {dbcore.lit(i.eng, pw)}" for h in ("localhost", "127.0.0.1")))
    i.rootpw = pw


def accounts(i):
    """What the server keeps of the passwords."""
    return admin(i, "SELECT rolname, rolpassword FROM pg_authid ORDER BY 1" if i.eng == "pgsql" else "SELECT user, host, plugin, HEX(authentication_string) FROM mysql.user ORDER BY 1, 2")


def as_backup(i):
    """Sign in like cli/backup.sh: with the password as its shell reads it."""
    pw = from_shell(i.home, i.key)
    cmd = [i.bin + "psql", "-h127.0.0.1", "-Udev", "-d", "postgres", "-Atc", "SELECT 1"]
    if i.eng != "pgsql":
        cmd = [i.bin + dbcore.ENG[i.eng]["cli"], "-h127.0.0.1", f"-P{i.port}", "-uroot", "-Ne", "SELECT 1"]
    return subprocess.run(cmd, env=dict(os.environ, PGPASSWORD=pw, MYSQL_PWD=pw), capture_output=True, text=True).stdout.strip()


def test_a_password_changed_outside_the_panel_comes_back(live):
    i = live
    assert json.loads(i.login("apa saja")[1])["saved"] is False and dbslow.read(i.eng)["state"] in ("on", "off")
    for pw in PASSWORDS:
        change(i, pw)
        assert (dbslow.read(i.eng)["state"], dbslow.read(i.eng)["why"]) == ("denied", "login"), pw
        text, server_side = i.env.read_bytes(), accounts(i)
        code, out = i.login("salah-salah-salah")
        assert code == 3 and "menolak kata sandi ini" in out and i.env.read_bytes() == text
        code, out = i.login(pw)
        assert code == 0 and json.loads(out) == {"ok": True, "engine": i.eng, "saved": True}
        assert dbslow.read(i.eng)["state"] in ("on", "off") and as_backup(i) == "1", pw
        assert accounts(i) == server_side, "nothing on the server may change"
        assert i.env.read_text().startswith(OTHERS) and i.env.stat().st_mode & 0o777 == 0o600
    sw.stop(i)
    code, out = i.login(pw)
    assert code == 1 and "sedang mati" in out


def test_a_right_password_of_an_account_that_may_not_sign_in(live):
    """The words of the real servers: another password would not help, so it is no wrong guess (3) either."""
    i, pw = live, "sandi-baru-baru-baru"
    change(i, pw)
    before = i.env.read_bytes()
    if i.eng == "pgsql":
        cases = {"ALTER ROLE dev NOLOGIN": "apa pun kata sandinya"}
        for sql in cases:
            admin(i, sql)
    else:
        cases = {"ACCOUNT LOCK": "apa pun kata sandinya", "ACCOUNT UNLOCK PASSWORD EXPIRE": "masa berlakunya"}
    for sql, says in cases.items():
        if i.eng != "pgsql":  # 'root'@'localhost' stays open, through the socket
            r = subprocess.run(
                [i.bin + dbcore.ENG[i.eng]["cli"], "--no-defaults", f"-S{i.sock}", "-uroot", "-e", f"ALTER USER 'root'@'127.0.0.1' {sql}"],
                env=dict(os.environ, MYSQL_PWD=pw),
                capture_output=True,
                text=True,
            )
            assert not r.returncode, r.stderr
        code, out = i.login(pw)
        assert code == 1 and says in out, out
        assert i.env.read_bytes() == before
    if i.eng != "pgsql":  # the same when it expires while it is stored
        i.env.write_text(f"{OTHERS}{i.key}={pw}\n")
        assert dbslow.read(i.eng)["why"] == "login" and "masa berlakunya" in i.login(pw)[1]


@pytest.mark.parametrize("eng", ENGINES)
def test_a_new_server_gets_the_same_unusual_password(eng):
    """What a change of version does with the stored password."""
    if not ENABLED:
        pytest.skip("integration tests are off (set MACPANEL_DB_INTEGRATION=1)")
    i = sw.new_temp(eng, VER[eng], rootpw='it\'s $a "b" \\c')
    if not Path(i.bin + PROBE[eng]).exists():
        pytest.skip(f"biner {eng} {VER[eng]} belum terpasang")
    try:
        sw.init_start(i)
        assert re.fullmatch(r"\s*1\s*", admin(i, "SELECT 1"))
    finally:
        sw.destroy_temp(i)


def test_a_new_password_is_never_an_argument_of_a_process(live, monkeypatch):
    """Changing it from the panel, and a new server for another version: every program on this Mac can read the arguments of all processes."""
    i, seen, real = live, [], subprocess.Popen.__init__

    def init(self, cmd, *a, **k):
        seen.append(" ".join(map(str, cmd)))
        real(self, cmd, *a, **k)

    monkeypatch.setattr(subprocess.Popen, "__init__", init)
    new = "ganti-sandi-ganti-sandi"
    monkeypatch.setattr(sys, "stdin", io.StringIO(new + "\n"))
    cli.HANDLERS["db"](cli.build_parser().parse_args(["db", "root-passwd", "--engine", i.eng, "--password-stdin"]))
    old, i.rootpw = i.rootpw, new
    assert as_backup(i) == "1" and re.fullmatch(r"\s*1\s*", admin(i, "SELECT 1")) and f"{i.key}={new}" in i.env.read_text()
    second = sw.new_temp(i.eng, VER[i.eng], rootpw=new)
    try:
        sw.init_start(second)
        assert re.fullmatch(r"\s*1\s*", admin(second, "SELECT 1"))
    finally:
        sw.destroy_temp(second)
    assert len(seen) > 5 and not [x for x in seen if new in x or old in x]
