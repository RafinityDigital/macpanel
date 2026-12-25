"""Guard against a stale postmaster.pid: acts only when it is really stale."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "pg-stale-pid-guard.sh"


def run(data: Path, kick_log: Path):
    env = dict(os.environ, PGDATA=str(data), PG_LABEL="test.pg", KICK=f"/bin/echo kick >> {kick_log};:")
    # KICK runs without a shell: use a small wrapper script
    k = data.parent / "kick.sh"
    k.write_text(f'#!/bin/sh\necho "$@" >> {kick_log}\n')
    k.chmod(0o755)
    env["KICK"] = str(k)
    return subprocess.run(["/bin/bash", str(SCRIPT)], env=env, capture_output=True, text=True, timeout=20)


@pytest.fixture
def d(tmp_path):
    data = tmp_path / "pgdata"
    data.mkdir()
    return data, tmp_path / "kick.log"


def spawn(tag, *extra):
    # a process with the keyword on its command line, so that `ps -o command=` contains it
    return subprocess.Popen([sys.executable, "-c", "import time;time.sleep(60)", tag, *extra])


def dead_pid():
    p = subprocess.Popen(["/usr/bin/true"])
    p.wait()
    return p.pid


def test_does_nothing_without_a_pid_file(d):
    data, kick = d
    r = run(data, kick)
    assert r.returncode == 0 and r.stdout == "" and not kick.exists()


def test_a_dead_pid_is_moved_away_and_the_server_is_started_again(d):
    data, kick = d
    (data / "postmaster.pid").write_text(f"{dead_pid()}\n{data}\n")
    r = run(data, kick)
    assert r.returncode == 0
    assert not (data / "postmaster.pid").exists()
    assert len(list(data.glob("postmaster.pid.stale.*"))) == 1  # moved, not deleted
    assert kick.read_text().strip() == "test.pg"


def test_a_pid_reused_by_another_process_counts_as_stale(d):
    data, kick = d
    other = spawn("bukan-db")
    try:
        (data / "postmaster.pid").write_text(f"{other.pid}\n{data}\n")
        run(data, kick)
        assert not (data / "postmaster.pid").exists() and kick.exists()
    finally:
        other.kill()


def test_the_pid_of_a_live_postgres_is_left_alone(d):
    data, kick = d
    pg = spawn("postgres")
    try:
        (data / "postmaster.pid").write_text(f"{pg.pid}\n{data}\n")
        run(data, kick)
        assert (data / "postmaster.pid").exists() and not kick.exists()
    finally:
        pg.kill()


def test_another_postgres_on_this_data_dir_is_left_alone(d):
    data, kick = d
    pg = spawn("postgres", "-D", str(data))
    try:
        (data / "postmaster.pid").write_text(f"{dead_pid()}\n{data}\n")
        run(data, kick)
        assert (data / "postmaster.pid").exists() and not kick.exists()
    finally:
        pg.kill()


def test_a_corrupt_pid_file_is_ignored(d):
    data, kick = d
    (data / "postmaster.pid").write_text("bukan angka\n")
    run(data, kick)
    assert (data / "postmaster.pid").exists() and not kick.exists()


def test_old_copies_are_pruned_to_five(d):
    data, kick = d
    for i in range(8):
        f = data / f"postmaster.pid.stale.2020010{i}-000000"
        f.write_text("x")
        os.utime(f, (1000 + i, 1000 + i))
    (data / "postmaster.pid").write_text(f"{dead_pid()}\n")
    run(data, kick)
    assert len(list(data.glob("postmaster.pid.stale.*"))) == 5


def test_a_postgres_with_a_long_path_is_still_recognized(d):
    """`ps` on Linux cuts lines at COLUMNS; a running postgres must not count as stale because of that."""
    data, kick = d
    pg = spawn("x" * 300, "postgres")
    try:
        (data / "postmaster.pid").write_text(f"{pg.pid}\n{data}\n")
        run(data, kick)
        assert (data / "postmaster.pid").exists() and not kick.exists()
    finally:
        pg.kill()
