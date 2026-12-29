"""macpanel db sizes: database sizes per engine (bytes), robust against a dead engine and odd output."""

import json
import subprocess

from labcli import db as D


def cp(out="", rc=0):
    return subprocess.CompletedProcess([], rc, out, "")


def test_sizes_collects_each_engine_and_skips_unreachable_ones(monkeypatch):
    def my(sql=None, args=(), stdin=None, binary="cli", eng="mysql"):
        return cp("untung_demo\t2048\nuntung_landlord\t4096\n") if eng == "mysql" else cp("", 1)

    monkeypatch.setattr(D, "my_run", my)
    monkeypatch.setattr(D, "pg_run", lambda *a, **k: cp("dev\t7000000\nproj\t123\n"))
    assert D.db_sizes() == {"mariadb": {}, "mysql": {"untung_demo": 2048, "untung_landlord": 4096}, "pgsql": {"dev": 7000000, "proj": 123}}


def test_sizes_ignores_malformed_lines_and_null_sums(monkeypatch):
    monkeypatch.setattr(D, "my_run", lambda *a, **k: cp("ok\t10\nnosize\nbad\tabc\n\t5\nneg\t-3\nnull\tNULL\n"))
    monkeypatch.setattr(D, "pg_run", lambda *a, **k: cp("", 1))
    r = D.db_sizes()
    assert r["mysql"] == {"ok": 10} and r["mariadb"] == {"ok": 10} and r["pgsql"] == {}


def test_cmd_sizes_prints_one_json_document(monkeypatch, capsys):
    monkeypatch.setattr(D, "my_run", lambda *a, **k: cp("a\t1\n"))
    monkeypatch.setattr(D, "pg_run", lambda *a, **k: cp("b\t2\n"))
    D.cmd_sizes(None)
    assert json.loads(capsys.readouterr().out) == {"mariadb": {"a": 1}, "mysql": {"a": 1}, "pgsql": {"b": 2}}


def test_sizes_queries_exclude_system_schemas(monkeypatch):
    seen = []
    monkeypatch.setattr(D, "my_run", lambda sql=None, *a, **k: seen.append(sql) or cp(""))
    monkeypatch.setattr(D, "pg_run", lambda sql=None, *a, **k: seen.append(sql) or cp(""))
    D.db_sizes()
    assert all("information_schema" in s and "performance_schema" in s for s in seen[:2])
    assert "datistemplate" in seen[-1] and "postgres" in seen[-1]


def test_one_installed_engine_is_listed_when_the_others_are_not(monkeypatch, tmp_path, capsys):
    """`install.sh --with recommended` installs one engine; the whole database list used to fail because the other two engines were missing."""
    import types

    from labcli import dbcore

    monkeypatch.setattr(dbcore, "CRED", tmp_path)
    (tmp_path / "db.env").write_text("MARIADB_ROOT_PASSWORD=x\n")
    monkeypatch.setattr(dbcore.subprocess, "run", lambda cmd, **k: types.SimpleNamespace(returncode=0, stdout="toko\n", stderr=""))
    D.cmd_list(None)
    out = capsys.readouterr().out
    assert "  toko\n" in out and out.count("(belum dipasang)") == 2
    monkeypatch.setattr(dbcore.subprocess, "run", lambda cmd, **k: types.SimpleNamespace(returncode=0, stdout="toko\t5\n", stderr=""))
    assert D.db_sizes() == {"mariadb": {"toko": 5}, "mysql": {}, "pgsql": {}}
    (tmp_path / "db.env").unlink()
    assert D.db_sizes() == {"mariadb": {}, "mysql": {}, "pgsql": {}}


def test_restored_credentials_without_the_program_do_not_break_the_list(monkeypatch, tmp_path, capsys):
    """A new Mac: db.env from the backup is already there, the engines are not installed yet."""
    from labcli import dbcore

    monkeypatch.setattr(dbcore, "CRED", tmp_path)
    (tmp_path / "db.env").write_text("MARIADB_ROOT_PASSWORD=x\nMYSQL_ROOT_PASSWORD=x\nPOSTGRES_PASSWORD=x\n")

    def gone(cmd, **k):
        raise FileNotFoundError(cmd[0])

    monkeypatch.setattr(dbcore.subprocess, "run", gone)
    D.cmd_list(None)
    assert capsys.readouterr().out.count("(belum dipasang)") == 3
