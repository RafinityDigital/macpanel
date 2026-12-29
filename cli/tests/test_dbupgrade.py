from pathlib import Path
from types import SimpleNamespace

import pytest
from labcli import dbcut, dbcutdrv, dbrecover, dbver, pkglock
from labcli import dbswitch as sw


@pytest.fixture(autouse=True)
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("MACPANEL_DB_VERSIONS", str(tmp_path / "v.json"))

    def forbidden(*a, **k):
        raise AssertionError("tes unit tidak boleh menyalakan database atau brew sungguhan")

    monkeypatch.setattr(sw, "init_start", forbidden)
    monkeypatch.setattr(sw.subprocess, "Popen", forbidden)
    monkeypatch.setattr(sw.subprocess, "run", forbidden)


def test_available_versions_marks_active_installed_newer_and_sorts_numerically():
    out = "postgresql@9\npostgresql@13\npostgresql@17\npostgresql@18\npostgresql@10\nlibpq\npostgresql@17-extra\n"
    d = sw.available_versions("pgsql", brew_search=lambda: out, installed={"postgresql@17"})
    got = [(v["version"], v["installed"], v["active"], v["newer"]) for v in d["versions"]]
    assert [g[0] for g in got] == ["9", "10", "13", "17", "18"]
    assert ("17", True, True, False) in got and ("18", False, False, True) in got and ("13", False, False, False) in got
    assert d["active"] == "17" and d["engine"] == "pgsql" and d["note"] == ""


def test_available_versions_mysql_and_mariadb_use_major_minor():
    d = sw.available_versions("mysql", brew_search=lambda: "mysql@8.0\nmysql@8.4\nmysql@9.7\nmysql@26.10\nmysql\n", installed={"mysql@8.4"})
    assert [v["version"] for v in d["versions"]] == ["8.0", "8.4", "9.7", "26.10"]
    d = sw.available_versions("mariadb", brew_search=lambda: "mariadb@10.11\nmariadb@11.8\nmariadb@12.3\n", installed=set())
    assert [v["version"] for v in d["versions"]] == ["10.11", "11.8", "12.3"]
    assert next(v for v in d["versions"] if v["version"] == "11.8")["active"] is True


def test_available_versions_offline_still_shows_installed_and_active_with_note():
    def boom():
        raise OSError("offline")

    d = sw.available_versions("pgsql", brew_search=boom, installed={"postgresql@18"})
    assert [v["version"] for v in d["versions"]] == ["17", "18"] and "tidak terbaca" in d["note"]


def test_available_versions_ignores_junk_names():
    d = sw.available_versions("pgsql", brew_search=lambda: "postgresql@1;rm\npostgresql@../17\npostgresql@abc\n", installed=set())
    assert [v["version"] for v in d["versions"]] == ["17"]


class Run:
    def __init__(self, fail=0):
        self.calls, self.fail = [], fail

    def __call__(self, cmd):
        self.calls.append(list(cmd))
        if cmd[1] == "install" and self.fail:
            self.fail -= 1
            return SimpleNamespace(returncode=1, stdout="", stderr="net")
        return SimpleNamespace(returncode=0, stdout="", stderr="")


def test_install_uses_skip_post_install_and_retries(monkeypatch):
    monkeypatch.setattr(dbver, "BREW_OPT", "/nonexistent-opt")
    r = Run(fail=2)
    sw.install_formula("mysql", "9.7", log=lambda m: None, runner=r, sleep=lambda s: None)
    installs = [c for c in r.calls if c[1] == "install"]
    assert len(installs) == 3 and installs[0] == [sw.BREW, "install", "--skip-post-install", "mysql@9.7"]
    assert not any(c[1] == "postinstall" for c in r.calls), "MySQL must not run post_install (it touches var/mysql)"


def test_install_gives_up_after_retries_and_changes_nothing_else(monkeypatch):
    monkeypatch.setattr(dbver, "BREW_OPT", "/nonexistent-opt")
    r = Run(fail=9)
    with pytest.raises(sw.SwitchError, match="gagal"):
        sw.install_formula("mariadb", "12.3", log=lambda m: None, runner=r, sleep=lambda s: None, retries=2)
    assert len(r.calls) == 2


def test_install_skips_brew_when_already_installed(tmp_path, monkeypatch):
    (tmp_path / "mariadb@12.3").mkdir()
    monkeypatch.setattr(dbver, "BREW_OPT", str(tmp_path))
    r = Run()
    sw.install_formula("mariadb", "12.3", log=lambda m: None, runner=r)
    assert r.calls == []


@pytest.mark.parametrize("bad", ["", "x", "18;id", "../18", "1.2.3"])
def test_install_rejects_malformed_version(bad):
    r = Run()
    with pytest.raises(sw.SwitchError):
        sw.install_formula("pgsql", bad, log=lambda m: None, runner=r)
    assert r.calls == []


def test_install_pgsql_runs_postinstall_and_removes_only_a_fresh_cluster(tmp_path, monkeypatch):
    monkeypatch.setattr(dbver, "BREW_OPT", "/nonexistent-opt")
    data = tmp_path / "postgresql@18"
    monkeypatch.setattr(dbver, "datadir", lambda e, v=None: str(data))

    def mk(cmd):
        if cmd[1] == "postinstall":
            (data / "base" / "1").mkdir(parents=True)
            (data / "PG_VERSION").write_text("18")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(Path, "exists", lambda self: False if str(self).startswith("/opt/homebrew/share/") else self.stat() is not None if False else __import__("os").path.exists(str(self)))
    sw.install_formula("pgsql", "18", log=lambda m: None, runner=mk)
    assert not data.exists(), "the empty cluster created by post_install must be thrown away"

    # a cluster that holds user databases must NOT be thrown away
    def mk2(cmd):
        if cmd[1] == "postinstall":
            (data / "base" / "16384").mkdir(parents=True)
            (data / "PG_VERSION").write_text("18")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    sw.install_formula("pgsql", "18", log=lambda m: None, runner=mk2)
    assert (data / "base" / "16384").exists()


def _cmd(name):
    a = SimpleNamespace(engine="pgsql", version="18", rehearse_only=False, dry_run=False, yes=True)
    return {"install": sw.cmd_install, "upgrade": sw.cmd_upgrade, "switch": dbcutdrv.cmd_switch, "recover": dbrecover.cmd_recover}[name](a)


@pytest.mark.parametrize("name", ["install", "upgrade", "switch", "recover"])
def test_a_package_update_in_progress_blocks_every_version_change(flow, monkeypatch, tmp_path, capsys, name):
    """`macpanel update` or automatic updates restart the database server. In the middle of copying, that means an incomplete copy."""
    monkeypatch.setattr("labcli.core.ROOT", tmp_path)
    monkeypatch.setattr(sw, "data_bytes", lambda d: 0)
    monkeypatch.setattr(dbcutdrv, "finish", lambda *a: False)
    monkeypatch.setattr(dbrecover, "LiveProbes", lambda eng: None)
    monkeypatch.setattr(dbrecover, "diagnose", lambda p: [] if "recover" in flow else [("down", "mati")])
    monkeypatch.setattr(dbrecover, "recover", lambda p, log=print: flow.append("recover") or ["ok"])
    with pkglock.try_hold("update db") as got, pytest.raises(SystemExit) as e:
        assert got
        _cmd(name)
    assert e.value.code == 1 and flow == [] and "update db" in capsys.readouterr().err
    try:
        _cmd(name)
    except SystemExit as x:
        assert not x.code
    assert flow, "it must be able to run once the update is finished"
    with pkglock.try_hold("sesudah") as got:
        assert got, "the lock must be released"


# ---- cmd_upgrade


def args(eng="pgsql", ver="18", rehearse_only=False, yes=True):
    return SimpleNamespace(engine=eng, version=ver, rehearse_only=rehearse_only, yes=yes)


@pytest.fixture
def flow(tmp_path, monkeypatch):
    calls = []

    def fake_install(e, v, **k):
        calls.append("install")

    def fake_rehearse(src, work, ver):
        calls.append("rehearse")
        return {"ok": True, "problems": [], "databases": 1, "tables": 2, "rows": 3, "users": 1}

    def fake_switch(drv, target, work, log=print):
        calls.append("switch")
        return {"ok": True, "databases": 1, "tables": 2, "seconds": 1}

    monkeypatch.setattr(sw, "install_formula", fake_install)
    monkeypatch.setattr(sw, "preflight", lambda *a, **k: [])
    monkeypatch.setattr(sw, "live_inst", lambda e: sw.Inst(e, "17", "/x", 5432, "pw"))
    monkeypatch.setattr(sw, "rehearse", fake_rehearse)
    monkeypatch.setattr(dbcut, "switch", fake_switch)
    monkeypatch.setattr(dbcutdrv, "make", lambda e, v: object())
    monkeypatch.setattr(dbcutdrv, "LOCK", tmp_path / "lock")
    monkeypatch.setattr("labcli.core.ROOT", tmp_path)
    return calls


def run_upgrade(a):
    try:
        sw.cmd_upgrade(a)
        return 0
    except SystemExit as e:
        return e.code


def test_upgrade_requires_yes(flow, capsys):
    assert run_upgrade(args(yes=False)) == 2
    assert flow == [] and "--yes" in capsys.readouterr().out


def test_upgrade_full_flow_order(flow, capsys):
    assert run_upgrade(args()) == 0
    assert flow == ["install", "rehearse", "switch"]
    out = capsys.readouterr().out
    assert out.index("tahap 1/3") < out.index("tahap 2/3") < out.index("tahap 3/3") and "SELESAI" in out


def test_upgrade_rehearse_only_stops_before_switch(flow, capsys):
    assert run_upgrade(args(rehearse_only=True)) == 0
    assert flow == ["install", "rehearse"]
    assert "versi aktif tetap 17" in capsys.readouterr().out


def test_upgrade_failed_rehearsal_never_switches(flow, monkeypatch, capsys):
    monkeypatch.setattr(sw, "rehearse", lambda s, w, v: {"ok": False, "problems": ["app.t: sumber=3 tujuan=2"], "databases": 1, "tables": 1, "rows": 3, "users": 0})
    assert run_upgrade(args()) == 1
    assert "switch" not in flow
    assert "latihan tidak cocok" in capsys.readouterr().out


def test_upgrade_failed_install_stops_everything(flow, monkeypatch, capsys):
    def boom(*a, **k):
        raise sw.SwitchError("brew install gagal")

    monkeypatch.setattr(sw, "install_formula", boom)
    assert run_upgrade(args()) == 1
    assert flow == []


@pytest.mark.parametrize("eng,ver", [("pgsql", "17"), ("pgsql", "16"), ("pgsql", "9"), ("pgsql", "18;id"), ("oracle", "18"), ("mysql", "")])
def test_upgrade_refuses_same_older_or_malformed(flow, eng, ver):
    a = args(eng, ver)
    assert run_upgrade(a) == 1 and flow == []


def test_upgrade_refuses_when_another_switch_is_running(flow, tmp_path, capsys):
    (tmp_path / "lock").write_text(str(__import__("os").getpid()))
    assert run_upgrade(args()) == 1
    assert flow == [] and "sedang berjalan" in capsys.readouterr().out


def test_upgrade_always_releases_the_lock(flow, tmp_path):
    run_upgrade(args())
    assert not (tmp_path / "lock").exists()
