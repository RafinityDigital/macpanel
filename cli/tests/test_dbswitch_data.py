"""Major version switch: the moved contents must be exactly the same, and a rehearsal on a database in use must be able to pass. Fake database clients."""

import json
import os
import subprocess
import tempfile
import tracemalloc
from pathlib import Path
from types import SimpleNamespace

import pytest
from labcli import dbcut, dbver
from labcli import dbswitch as sw
from test_dbswitch_interrupted import CASES, World

CLIENT = """#!/bin/bash
# klien dan mysqldump tiruan: port 1 = sumber (berisi), port 2 = tujuan (kosong sampai dimuat)
sql=""; out=""; port=""
while [ $# -gt 0 ]; do case "$1" in -P*) port="${1#-P}";; -e) sql="$2"; shift;; --result-file=*) out="${1#*=}";; esac; shift; done
case "$(basename "$0")" in
*dump) if [ -n "$out" ]; then cat "$BOX/dump" > "$out"; else cat "$BOX/dump"; fi; exit 0;;
esac
case "$sql" in
"") cat > "$BOX/loaded-$RANDOM$RANDOM";;
*schemata*) if [ "$port" = 1 ]; then echo app; fi;;
*table_name*) echo t;;
*COUNT*) echo 3;;
esac
exit 0
"""


@pytest.fixture(params=["mysql", "mariadb"])
def clients(request, tmp_path, monkeypatch):
    eng, (src, dst) = request.param, {"mysql": ("8.4", "9.0"), "mariadb": ("11.8", "12.3")}[request.param]
    monkeypatch.setattr(dbver, "BREW_OPT", str(tmp_path / "opt"))
    monkeypatch.setenv("BOX", str(tmp_path))
    for v in (src, dst):
        b = tmp_path / "opt" / dbver.formula(eng, v) / "bin"
        b.mkdir(parents=True)
        for n in ("mysql", "mysqldump", "mariadb", "mariadb-dump"):
            (b / n).write_text(CLIENT)
            (b / n).chmod(0o755)
    return SimpleNamespace(dir=tmp_path, src=sw.Inst(eng, src, "/s", 1, "p"), dst=sw.Inst(eng, dst, "/d", 2, "p"))


def loaded(box):
    return max(box.dir.glob("loaded-*"), key=lambda f: f.stat().st_size).read_bytes()


def test_binary_columns_survive_the_move(clients):
    """mysqldump writes BINARY/BLOB columns as raw bytes. The dump used to be read as UTF-8 text: a database with a single image or binary UUID could never
    switch versions."""
    dump = b"INSERT INTO t VALUES (_binary '\xff\xd8\xff\xe0\x00\x10');\r\n-- akhir\r\n"
    (clients.dir / "dump").write_bytes(dump)
    sw.migrate(clients.src, clients.dst, clients.dir / "w")
    assert loaded(clients) == dump


def test_a_large_dump_is_streamed(clients):
    (clients.dir / "dump").write_bytes(b"x" * 60_000_000)
    tracemalloc.start()
    sw.migrate(clients.src, clients.dst, clients.dir / "w")
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert len(loaded(clients)) == 60_000_000 and peak < 20_000_000, f"puncak memori {peak >> 20} MB"


def test_tables_in_the_default_postgres_database_stop_the_move(tmp_path, monkeypatch):
    """The inventory skips the `postgres` database. Tables there used to stay behind in the old version, and the verification still reported "match"."""
    src, dst = sw.Inst("pgsql", "17", "/s", 1, "p"), sw.Inst("pgsql", "18", "/d", 2, "p")
    sql = lambda i, q, db="postgres", check=True, extra=(): SimpleNamespace(returncode=0, stdout="public.pesanan\t12\n" if i is src and db == "postgres" and "query_to_xml" in q else "", stderr="")
    monkeypatch.setattr(sw, "pg_cli", sql)
    monkeypatch.setattr(sw, "sh", lambda *a, **k: SimpleNamespace(returncode=0, stdout="", stderr=""))
    with pytest.raises(sw.SwitchError, match="pesanan"):
        sw.migrate(src, dst, tmp_path / "w")


# ---------------------------------------------------------------- rehearsal


def rehearsal(monkeypatch, tmp_path, before, copied, after):
    fp = lambda t: {"databases": {"app": t}, "users": ["u"]}
    src = sw.Inst("mysql", "8.4", "/s", 1, "p")
    monkeypatch.setattr(sw, "init_start", lambda i: None)
    monkeypatch.setattr(sw, "stop", lambda i: None)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(sw, "migrate", lambda s, d, w: fp(before))
    monkeypatch.setattr(sw, "fingerprint", lambda i: fp(after) if i is src else fp(copied))
    return sw.rehearse(src, tmp_path, "9.0")


def test_rehearsal_passes_while_the_application_keeps_writing(monkeypatch, tmp_path):
    """The source is not frozen during a rehearsal. A session or log table that grew between the count and the dump used to make every rehearsal a "MISMATCH",
    so the guided flow never got as far as the version change."""
    r = rehearsal(monkeypatch, tmp_path, {"sessions": 5, "orders": 10}, {"sessions": 6, "orders": 10}, {"sessions": 9, "orders": 10})
    assert r["ok"] is True and r["problems"] == [] and r["moving"] == 1


def test_rehearsal_still_fails_for_a_table_nobody_was_writing_to(monkeypatch, tmp_path):
    r = rehearsal(monkeypatch, tmp_path, {"sessions": 5, "orders": 10}, {"sessions": 6, "orders": 9}, {"sessions": 9, "orders": 10})
    assert r["ok"] is False and len(r["problems"]) == 1 and "orders" in r["problems"][0]


@pytest.fixture
def rehearse_cmd(tmp_path, monkeypatch):
    monkeypatch.setenv("MACPANEL_DB_VERSIONS", str(tmp_path / "v.json"))
    monkeypatch.setattr(sw, "preflight", lambda *a, **k: [])
    monkeypatch.setattr(sw, "live_inst", lambda e: sw.Inst(e, "8.4", "/x", 1, "pw"))
    monkeypatch.setattr("labcli.core.ROOT", tmp_path)

    def run():
        with pytest.raises(SystemExit) as e:
            sw.cmd_rehearse(SimpleNamespace(engine="mysql", version="9.0", json=False))
        return e.value.code

    return run


def test_a_command_that_takes_too_long_is_a_message_not_a_traceback(rehearse_cmd, monkeypatch, capsys):
    def slow(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, kw["timeout"])

    monkeypatch.setattr(sw.subprocess, "run", slow)
    assert rehearse_cmd() == 1
    assert "GAGAL: mysqld tidak selesai dalam 15 menit" in capsys.readouterr().out


def test_the_whole_run_stays_below_the_limit_of_the_panel():
    """The panel kills the job with SIGKILL after CutoverLimit; the recovery must be finished long before that."""
    src = (Path(__file__).resolve().parents[2] / "internal/core/runner.go").read_text()
    assert "const CutoverLimit = 3 * time.Hour" in src and sw.TOTAL <= 3 * 3600 - 20 * 60


def test_time_left_is_shared_and_recovery_is_exempt(monkeypatch):
    seen = []
    monkeypatch.setattr(sw.subprocess, "run", lambda cmd, **kw: seen.append(kw["timeout"]) or SimpleNamespace(returncode=0, stdout="", stderr=""))
    clock = [1000.0]
    monkeypatch.setattr(sw.time, "monotonic", lambda: clock[0])
    with sw.time_box(600):
        sw.sh(["a"])
        clock[0] += 500
        sw.sh(["a"])
        clock[0] += 200
        with pytest.raises(sw.SwitchError, match="batas waktu total"):
            sw.sh(["a"])
        with sw.time_box(None):
            sw.sh(["a"])
    sw.sh(["a"])
    assert seen == [600, 100, 900, 900]


# ---------------------------------------------------------------- data folders and records


def test_space_is_measured_on_the_folder_really_in_use(tmp_path, monkeypatch):
    """After the first switch, MySQL and MariaDB use a folder suffixed with the version. The space check and the 8 GB limit used to measure the OLD folder."""
    monkeypatch.setenv("MACPANEL_DB_VERSIONS", str(tmp_path / "v.json"))
    monkeypatch.setattr(dbver, "VAR", str(tmp_path))
    for eng, new, target in (("mysql", "9.0", "9.4"), ("mariadb", "12.3", "13.0")):
        (tmp_path / eng).mkdir()
        assert dbver.datadir(eng) == str(tmp_path / eng), "before the switch: Homebrew's default folder"
        dbver.save(eng, new)
        (tmp_path / f"{eng}-{new}").mkdir()
        (tmp_path / f"{eng}-{new}/ibdata1").write_bytes(b"x" * 5000)
        seen = []
        monkeypatch.setattr(sw, "data_bytes", lambda p: seen.append(p) or 0)
        sw.preflight(eng, target, free_bytes=1 << 40, exists=lambda p: True)
        assert seen == [str(tmp_path / f"{eng}-{new}")] == [dbver.datadir(eng)]


def test_mysql_goes_back_to_brew_when_the_version_cannot_be_recorded(tmp_path, monkeypatch):
    """commit() has already recorded "launchd", then recording the version fails (disk full). The recovery used to read that new record and start the plist of
    the NEW version, whose data folder had already been moved away: MySQL was down."""
    w = World(tmp_path, monkeypatch, *CASES["mysql"])

    def full(*a, **k):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(dbver, "save", full)
    w.setup_done = False
    with pytest.raises(sw.SwitchError, match="No space left"):
        dbcut.switch(w.driver(), w.dst_ver, tmp_path / "work", log=lambda m: None)
    assert w.serving() == ("8.4", str(w.data)) and dbver.service_kind("mysql") == "brew" and not w.plist.exists()


def test_a_failed_brew_search_is_not_an_empty_list(monkeypatch, tmp_path):
    monkeypatch.setenv("MACPANEL_DB_VERSIONS", str(tmp_path / "v.json"))
    monkeypatch.setattr(sw.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=1, stdout="", stderr="Error: tidak ada jaringan"))
    assert "tidak terbaca" in sw.available_versions("pgsql", installed=set())["note"]


def test_a_failed_install_says_why(monkeypatch, tmp_path):
    monkeypatch.setattr(dbver, "BREW_OPT", str(tmp_path))
    run = lambda cmd: SimpleNamespace(returncode=1, stdout="", stderr="Error: No available formula with the name")
    with pytest.raises(sw.SwitchError, match="No available formula"):
        sw.install_formula("mysql", "9.9", log=lambda m: None, runner=run, sleep=lambda s: None)


# ---------------------------------------------------------------- the postmaster.pid guard

GUARD = Path(__file__).resolve().parents[1] / "pg-stale-pid-guard.sh"


@pytest.mark.parametrize(("recorded", "want"), [("18", "18"), (None, "17"), ("rusak", "17")])
def test_the_pid_guard_follows_the_active_version(tmp_path, recorded, want):
    """The guard agent stores the folder and the label when it is installed. After a version switch the new version used to be left unguarded: a stale
    postmaster.pid after a power cut kept PostgreSQL from starting until it was cleaned up by hand."""
    for v in ("17", "18"):
        (tmp_path / f"var/postgresql@{v}").mkdir(parents=True)
        (tmp_path / f"var/postgresql@{v}/postmaster.pid").write_text(f"{2**22 + 5}\n")
    cfg = tmp_path / ".config/macminiops"
    cfg.mkdir(parents=True)
    if recorded:
        (cfg / "db-versions.json").write_text(json.dumps({"mariadb": "11.8", "mysql": "8.4", "pgsql": recorded}, indent=2) + "\n")
    env = {"HOME": str(tmp_path), "PATH": os.environ["PATH"], "PGDATA": str(tmp_path / "var/postgresql@17"), "PG_LABEL": "sh.brew.postgresql@17", "KICK": "echo KICK"}
    r = subprocess.run(["/bin/bash", str(GUARD)], env=env, capture_output=True, text=True, timeout=20)
    assert f"KICK sh.brew.postgresql@{want}" in r.stdout, r.stdout + r.stderr
    assert not (tmp_path / f"var/postgresql@{want}/postmaster.pid").exists()
