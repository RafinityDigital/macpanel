"""--only-db: what an operator of the panel may let MacPanel do with its own database password. The name of the database comes from .env, which an operator can
change, so the commands themselves compare it with the databases that an admin picked. The servers are stand-ins here; real ones are at the end."""

import os

import pytest
from labcli import cli, dbaccess, dbcore
from test_dbslow_integration import server

PICKED = dbaccess.names("mariadb/toko,pgsql/api")

CLIENT = """#!/bin/sh
printf '%s\\n' "$0 $*" >> "{d}/argv"
env | grep -E '^(HOME|PGPASSFILE)=' >> "{d}/env"
pw="${{MYSQL_PWD:-$PGPASSWORD}}"
[ -f "{d}/anybody" ] || [ "$pw" = "$(cat "{d}/server")" ] || {{ echo "Access denied near '$pw'" >&2; exit 1; }}
echo 1
"""


@pytest.fixture
def client(tmp_path, monkeypatch):
    """mariadb, mysql and psql as programs that only take one password."""
    for name in ("mariadb", "mysql", "psql"):
        (tmp_path / name).write_text(CLIENT.format(d=tmp_path))
        (tmp_path / name).chmod(0o700)
    (tmp_path / "server").write_text("sandi-benar")
    for g in dbcore.ENG.values():
        monkeypatch.setitem(g, "bin", f"{tmp_path}/")
    monkeypatch.setattr(dbcore, "PG", f"{tmp_path}/")
    return tmp_path


def test_a_database_counts_by_its_engine_and_its_whole_name():
    for engine, name in (("mariadb", "toko"), ("pgsql", "api")):
        assert dbaccess.may(PICKED, engine, name)
    for engine, name in (("mysql", "toko"), ("mariadb", "api"), ("mariadb", "tok"), ("mariadb", "toko2"), ("mariadb", "Toko"), ("mariadb", ""), ("", "toko"), ("mariadb", "toko,pgsql/api")):
        assert not dbaccess.may(PICKED, engine, name), (engine, name)


def test_an_empty_list_allows_nothing_and_no_list_allows_everything():
    assert dbaccess.names("") is not None and not dbaccess.may(dbaccess.names(""), "mariadb", "toko")
    assert dbaccess.may(None, "mariadb", "toko")


@pytest.mark.parametrize(
    "argv",
    [
        ["preview", "create", "toko", "--branch", "b", "--data", "copy"],
        ["preview", "refill", "toko-b"],
        ["preview", "check", "toko"],
        ["deploy", "run", "toko", "git_pull"],
        ["deploy", "restore-db", "toko", "20270101-000000"],
        ["laravel", "setup", "toko"],
    ],
    ids=lambda a: " ".join(a[:2]),
)
def test_every_command_takes_the_same_option(argv):
    parse = cli.build_parser().parse_args
    assert parse(argv).only_db is None, "an admin and Terminal have no limit"
    assert parse([*argv, "--only-db", ""]).only_db == frozenset()
    assert parse([*argv, "--only-db", "mariadb/toko,pgsql/api"]).only_db == PICKED


def test_a_refusal_names_the_database_and_what_to_do(capsys):
    dbaccess.need(PICKED, "mariadb", "toko")
    dbaccess.need(None, "mariadb", "gudang")
    with pytest.raises(SystemExit):
        dbaccess.need(PICKED, "mariadb", "gudang")
    said = capsys.readouterr().err
    assert "database gudang (mariadb)" in said and "admin" in said and "menu Pengguna" in said


@pytest.mark.parametrize("engine", ["mariadb", "mysql", "pgsql"])
def test_the_account_of_a_project_opens_its_database_with_the_right_password_only(client, engine, capfd):
    assert dbaccess.opens(engine, "gudang", "gudang", "sandi-benar")
    assert not dbaccess.opens(engine, "gudang", "gudang", "sandi-salah")
    assert not dbaccess.opens(engine, "gudang", "gudang", "") and not dbaccess.opens(engine, "gudang", "", "sandi-benar")
    argv = (client / "argv").read_text()
    assert "sandi" not in argv and "gudang" in argv, "others can read the arguments of a program"
    said = capfd.readouterr()
    assert "sandi" not in said.out + said.err
    assert str(os.environ["HOME"]) not in (client / "env").read_text(), "a stored password of the owner of this Mac must not answer instead"


def test_a_server_that_takes_any_password_proves_nothing(client):
    (client / "anybody").touch()
    assert not dbaccess.opens("pgsql", "gudang", "gudang", "sandi-benar")


def test_without_the_program_nothing_opens(client):
    (client / "psql").unlink()
    assert not dbaccess.opens("pgsql", "gudang", "gudang", "sandi-benar")


# ---------------------------------------------------------------- real servers, in a folder of their own


@pytest.mark.macos
@pytest.mark.parametrize("engine", ["mariadb", "mysql", "pgsql"])
def test_a_real_server_decides(engine, monkeypatch, tmp_path):
    """Run: MACPANEL_DB_INTEGRATION=1 pytest cli/tests/test_dbaccess.py"""
    from labcli import db

    with server(engine, monkeypatch, tmp_path) as i:
        monkeypatch.setattr(db, "PG", i.bin)
        for n in ("toko", "gudang"):
            assert db.make_db(engine, n, n, f"sandi-{n}") == ""
        # What a client would find in the home folder of the owner: the password of the main account.
        home = tmp_path / "rumah"
        home.mkdir()
        root = "dev" if engine == "pgsql" else "root"
        (home / ".my.cnf").write_text(f"[client]\nuser=root\npassword={i.rootpw}\n")
        (home / ".pgpass").write_text(f"*:*:*:*:{i.rootpw}\n")
        for f in home.iterdir():
            f.chmod(0o600)
        monkeypatch.setenv("HOME", str(home))
        monkeypatch.setenv("PGPASSFILE", str(home / ".pgpass"))
        assert dbaccess.opens(engine, "toko", "toko", "sandi-toko") and dbaccess.opens(engine, "gudang", "gudang", "sandi-gudang")
        for name, user, pw in (
            ("gudang", "toko", "sandi-toko"),
            ("toko", "toko", "salah"),
            ("toko", "toko", ""),
            ("gudang", root, "salah"),
            ("gudang", root, ""),
            ("tiada", "toko", "sandi-toko"),
            ("toko", "tiada", "x"),
        ):
            assert not dbaccess.opens(engine, name, user, pw), (name, user)
