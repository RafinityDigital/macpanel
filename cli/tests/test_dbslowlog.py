"""`macpanel db slow mysql clear-log`: which files it takes, and above all which it leaves. Real files in a temporary folder. Whether MySQL goes on writing after its
log was emptied is in the last test, with a real server on its own folder and port (MACPANEL_DB_INTEGRATION=1, like test_dbslow_integration.py)."""

import argparse
import contextlib
import json
import os
import subprocess
from pathlib import Path

import pytest
from labcli import cli, dbcfg, dbslow, dbslowlog, dbslowset, dbver
from labcli import dbswitch as sw

KEPT = "data that has to stay"


@pytest.fixture
def var(tmp_path, monkeypatch):
    """var/mysql with a log, two packed parts, and what stands next to them in a real one."""
    d = Path(os.path.realpath(tmp_path)) / "var/mysql"
    d.mkdir(parents=True)
    log = d / "macpanel-slow.log"
    log.write_text("x" * 5000)
    log.chmod(0o600)
    for n in ("20261201-030000", "20261202-030000"):
        (d / f"{log.name}.{n}.gz").write_bytes(b"y" * 1000)
    monkeypatch.setattr(dbcfg, "MYSQL_SLOW", str(log))
    for mod in (dbslowset, dbslow):  # a server that is asked is a mistake: the log can be deleted when there is none
        monkeypatch.setattr(mod, "my_run", lambda *a, **k: pytest.fail("the server was asked"))
    return d


def clear(*more):
    return dbslowset.cmd_slow(cli.build_parser().parse_args(["db", "slow", "mysql", "clear-log", *more]))


def names(d):
    return sorted(p.name for p in d.iterdir())


def test_the_log_is_emptied_in_place_and_its_packed_parts_go(var, capsys):
    log = Path(dbcfg.MYSQL_SLOW)
    before = log.stat()
    with open(log, "a") as server:  # as MySQL has it open
        clear("--yes")
        assert names(var) == [log.name] and log.stat().st_size == 0
        assert (log.stat().st_ino, log.stat().st_mode) == (before.st_ino, before.st_mode), "a new file would not get what the server writes"
        server.write("next\n")
    assert log.read_text() == "next\n"
    assert capsys.readouterr().out == "OK: berkas log query lambat MySQL dihapus (7 KB)\n"


def test_without_yes_it_says_what_goes_and_touches_nothing(var, capsys):
    before = {p: p.read_bytes() for p in var.iterdir()}
    with pytest.raises(SystemExit) as e:
        clear()
    out = capsys.readouterr()
    assert e.value.code == 1 and out.out == f"{dbcfg.MYSQL_SLOW} dan arsipnya (7 KB) dihapus dan tidak bisa dikembalikan.\n" and "ulangi dengan --yes" in out.err
    assert before == {p: p.read_bytes() for p in var.iterdir()}


@pytest.mark.parametrize("state", ["empty", "gone", "no folder"])
def test_nothing_to_delete_is_not_an_error(var, capsys, state):
    for p in var.iterdir():
        p.unlink()
    if state == "empty":
        Path(dbcfg.MYSQL_SLOW).write_text("")
    if state == "no folder":
        var.rmdir()
    assert dbslowlog.size(dbcfg.MYSQL_SLOW) == 0
    clear()  # there is nothing to confirm either
    assert capsys.readouterr().out == "OK: berkas log query lambat MySQL dihapus (0 KB)\n"
    assert var.exists() == (state != "no folder") and (not var.exists() or names(var) == ([Path(dbcfg.MYSQL_SLOW).name] if state == "empty" else []))


OTHERS = [
    "ibdata1", "mysql.ibd", "mac.local.err", "mac-slow.log", "macpanel-slow.log.bak", "macpanel-slow.log.gz", "macpanel-slow.log.20261201-030000", "macpanel-slow.log.20261201-030000.gz.bak",
    "macpanel-slow.log.20261201-030000.gz\n", "macpanel-slow.log.x20261201-030000.gz", "macpanel-slow.log.٢٠٢٦١٢٠١-030000.gz", "xmacpanel-slow.log", "macpanel-slowXlog.20261201-030000.gz", "macpanel-slow.log2",
]  # fmt: skip


def test_nothing_else_in_the_folder_of_the_server_is_touched(var):
    for n in OTHERS:
        (var / n).write_text(KEPT)
    size = dbslowlog.size(dbcfg.MYSQL_SLOW)
    clear("--yes")
    assert size == 7000 and names(var) == sorted([*OTHERS, "macpanel-slow.log"])
    assert all((var / n).read_text() == KEPT for n in OTHERS)


@pytest.mark.parametrize("how", ["link", "hard link", "folder", "pipe"])
def test_a_log_that_is_something_else_is_refused_and_so_are_its_parts(var, tmp_path, capsys, how):
    """A link could lead to any file of this account. Whoever put it there did it on purpose, so the packed parts stay as well."""
    theirs, log = tmp_path / "theirs.txt", Path(dbcfg.MYSQL_SLOW)
    theirs.write_text(KEPT)
    log.unlink()
    {"link": lambda: log.symlink_to(theirs), "hard link": lambda: os.link(theirs, log), "folder": log.mkdir, "pipe": lambda: os.mkfifo(log)}[how]()
    before = names(var)
    for args in ([], ["--yes"]):
        with pytest.raises(SystemExit):
            clear(*args)
        assert f"{log} adalah tautan atau milik akun lain" in capsys.readouterr().err
    assert theirs.read_text() == KEPT and names(var) == before and dbslowlog.size(str(log)) == 0


def test_files_of_another_account_are_left_alone(var, monkeypatch, capsys):
    """Another account cannot be made in a test, so this one gets another number instead."""
    me = os.getuid()
    monkeypatch.setattr(dbslowlog.os, "getuid", lambda: me + 1)
    with pytest.raises(SystemExit):
        clear("--yes")
    assert "milik akun lain" in capsys.readouterr().err and dbslowlog.size(dbcfg.MYSQL_SLOW) == 0
    assert Path(dbcfg.MYSQL_SLOW).read_text() == "x" * 5000 and len(names(var)) == 3


def test_a_packed_part_that_is_a_link_stays_and_so_does_what_it_leads_to(var, tmp_path):
    theirs = tmp_path / "theirs.txt"
    theirs.write_text(KEPT)
    link, hard = var / "macpanel-slow.log.20261203-030000.gz", var / "macpanel-slow.log.20261204-030000.gz"
    link.symlink_to(theirs)
    os.link(theirs, hard)
    assert dbslowlog.size(dbcfg.MYSQL_SLOW) == 7000
    clear("--yes")
    assert theirs.read_text() == KEPT and names(var) == ["macpanel-slow.log", link.name, hard.name]


@pytest.mark.parametrize("level", ["mysql", "var"])
def test_a_folder_that_is_reached_through_a_link_is_refused(var, tmp_path, monkeypatch, capsys, level):
    real = Path(os.path.realpath(tmp_path)) / "disk"
    at = {"mysql": var, "var": var.parent}[level]
    at.rename(real)
    at.symlink_to(real)
    assert Path(dbcfg.MYSQL_SLOW).read_text() == "x" * 5000, "it can be read that way"
    with pytest.raises(SystemExit):
        clear("--yes")
    assert f"{var} adalah tautan" in capsys.readouterr().err and dbslowlog.size(dbcfg.MYSQL_SLOW) == 0
    assert Path(dbcfg.MYSQL_SLOW).read_text() == "x" * 5000 and len(names(var)) == 3


def test_a_log_that_is_swapped_for_a_link_at_the_last_moment(var, tmp_path, monkeypatch, capsys):
    theirs, log, real = tmp_path / "theirs.txt", Path(dbcfg.MYSQL_SLOW), dbslowlog._files
    theirs.write_text(KEPT)
    for swap in (log.symlink_to, lambda to: os.link(to, log)):

        def then_swap(fd, name, _swap=swap):
            found = real(fd, name)
            log.unlink()
            _swap(theirs)
            return found

        log.unlink()
        log.write_text("x")
        monkeypatch.setattr(dbslowlog, "_files", then_swap)
        with pytest.raises(SystemExit):
            clear("--yes")
        assert theirs.read_text() == KEPT and "tidak" in capsys.readouterr().err
        assert len(names(var)) == 3


def test_a_folder_without_permission_says_so(var, capsys):
    var.chmod(0o500)
    try:
        with pytest.raises(SystemExit):
            clear("--yes")
        assert "tidak bisa dihapus: Permission denied" in capsys.readouterr().err
    finally:
        var.chmod(0o700)


def test_only_mysql_has_such_a_file(var, capsys):
    for eng in ("mariadb", "pgsql"):
        with pytest.raises(SystemExit):
            dbslowset.cmd_slow(argparse.Namespace(engine=eng, do="clear-log", yes=True))
        assert f"macpanel db slow {eng} clear" in capsys.readouterr().err
    assert len(names(var)) == 3


@pytest.mark.parametrize(("on", "file", "want"), [("0", "", 7000), ("1", "", 7000), ("1", "/x/own-slow.log", None), (None, "", 7000)])
def test_the_settings_tell_the_size_only_of_our_own_file(var, monkeypatch, capsys, on, file, want):
    """None: MySQL is stopped. With another file in the my.cnf of the owner the panel shows that name, so a button next to it must not delete this one."""
    monkeypatch.setattr(dbcfg, "my_live", lambda eng, k: {"slow_query_log": on, "slow_query_log_file": file or dbcfg.MYSQL_SLOW}.get(k, "1") if on else None)
    monkeypatch.setattr(dbcfg, "MYSQL_FILE", var / "none.cnf")
    dbcfg.dbcfg(argparse.Namespace(engine="mysql", act="get"))
    log = next(k for k in json.loads(capsys.readouterr().out)["keys"] if k["key"] == "slow_query_log")
    assert log.get("size") == want and log["file"] == (file or dbcfg.MYSQL_SLOW)


def test_the_names_are_those_of_the_log_rotation():
    text = (Path(__file__).parents[1] / "logrotate.sh").read_text()
    assert "ts=$(date +%Y%m%d-%H%M%S)" in text and 'gzip -c "$f" > "$f.$ts.gz"' in text
    stamp = subprocess.run(["date", "+%Y%m%d-%H%M%S"], capture_output=True, text=True).stdout.strip()
    assert dbslowlog.PACKED.match(f".{stamp}.gz")


# ---------------------------------------------------------------- a real server


@pytest.mark.skipif(os.environ.get("MACPANEL_DB_INTEGRATION") != "1", reason="integration tests are off (set MACPANEL_DB_INTEGRATION=1)")
def test_mysql_goes_on_writing_in_the_emptied_file(tmp_path, monkeypatch, capsys):
    if not Path(dbver.bindir("mysql", "8.4") + "mysqld").exists():
        pytest.skip("MySQL 8.4 is not installed")
    i = sw.new_temp("mysql", "8.4")
    try:
        sw.init_start(i)
        log = Path(os.path.realpath(i.run)) / "macpanel-slow.log"
        monkeypatch.setattr(dbcfg, "MYSQL_SLOW", str(log))

        def sql(text):
            env = dict(os.environ, MYSQL_PWD=i.rootpw)
            r = subprocess.run([i.bin + "mysql", "-h127.0.0.1", f"-P{i.port}", "-uroot", "-N", "-e", text], env=env, capture_output=True, text=True)
            assert not r.returncode, r.stderr

        sql(f"SET GLOBAL slow_query_log_file='{log}'; SET GLOBAL long_query_time=0.1; SET GLOBAL slow_query_log=1")
        sql("SELECT SLEEP(0.3), 'before'")
        assert "before" in log.read_text() and dbslowlog.size(str(log)) == log.stat().st_size
        clear("--yes")
        assert log.stat().st_size == 0
        sql("SELECT SLEEP(0.3), 'after'")
        text = log.read_text()
        assert "after" in text and "before" not in text and not text.startswith("\0"), "it goes on at the start, not at the old position"
    finally:
        with contextlib.suppress(Exception):
            sw.destroy_temp(i)
