"""scripts/deploy.sh in a temporary folder: fake launchctl, curl, sleep, and lab; a real panel.db with a jobs table. The real panel is not touched.

Replacing the panel while a job is running cuts that job off (backup, package updates, database version change), so the deploy has to wait.
"""

import os
import re
import shutil
import sqlite3
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.macos

STUBS = {
    "launchctl": 'echo "launchctl $1" >> "$LOG"; [ "$1" != print ] || [ -f "$BOX/panel-hidup" ]',
    "curl": "printf 200",
    # every pause moves the job forward: after $SELESAI pauses the job counts as done
    "sleep": 'echo "sleep $1" >> "$LOG"; n=$(($(cat "$BOX/n" 2>/dev/null || echo 0) + 1)); echo $n > "$BOX/n"\n'
    '[ "$n" != "${SELESAI:-0}" ] || /usr/bin/sqlite3 "$HOME/.config/macminiops/panel/panel.db" "UPDATE jobs SET status=\'ok\'"',
}


@pytest.fixture
def box(tmp_path):
    for d in ("repo/scripts", "repo/cli", "bin", "home/Library/LaunchAgents", "home/.config/macminiops/panel"):
        (tmp_path / d).mkdir(parents=True)
    for n in ("deploy.sh", "wait-jobs.sh"):
        shutil.copy2(REPO / "scripts" / n, tmp_path / "repo/scripts")
    for p, body in ({tmp_path / "bin" / n: b for n, b in STUBS.items()} | {tmp_path / "repo/panel": "", tmp_path / "repo/cli/macpanel": ""}).items():
        p.write_text("#!/bin/bash\n" + body + "\n")
        p.chmod(0o755)
    (tmp_path / "home/Library/LaunchAgents/com.macminiops.panel.plist").write_text("x")
    (tmp_path / "panel-hidup").touch()
    db = sqlite3.connect(tmp_path / "home/.config/macminiops/panel/panel.db")
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("CREATE TABLE jobs(id INTEGER PRIMARY KEY, action TEXT, status TEXT)")
    db.commit()
    yield tmp_path, db
    db.close()


def deploy(tmp, **env):
    base = {"HOME": str(tmp / "home"), "BOX": str(tmp), "LOG": str(tmp / "log"), "PATH": f"{tmp}/bin:/usr/bin:/bin"}
    r = subprocess.run(["/bin/bash", str(tmp / "repo/scripts/deploy.sh")], env=base | env, capture_output=True, text=True, timeout=60)
    log = (tmp / "log").read_text().splitlines() if (tmp / "log").exists() else []
    return r.returncode, r.stdout + r.stderr, log


def add(db, action, status):
    db.execute("INSERT INTO jobs(action,status) VALUES(?,?)", (action, status))
    db.commit()


def test_the_query_follows_the_panel():
    """wait-jobs.sh reads Go's jobs table. A status or column that is renamed would make it never wait again, without any message."""
    go = (REPO / "internal/store/jobs.go").read_text() + (REPO / "internal/store/store.go").read_text()
    sql = (REPO / "scripts/wait-jobs.sh").read_text()
    for name in ("JobQueued", "JobRunning"):
        assert "'" + re.search(rf'\b{name}\s*=\s*"(\w+)"', go).group(1) + "'" in sql, name
    assert re.search(r"CREATE TABLE IF NOT EXISTS jobs\([^;]*\baction TEXT[^;]*\bstatus TEXT", go)


def test_an_idle_panel_is_replaced_at_once(box):
    tmp, db = box
    add(db, "backup_run ", "ok")
    rc, out, log = deploy(tmp)
    assert rc == 0, out
    assert "waiting for the running jobs" not in out and "sleep 5" not in log and "launchctl bootout" in log


@pytest.mark.parametrize("status", ["berjalan", "antre"])
def test_a_running_job_is_waited_for(box, status):
    tmp, db = box
    add(db, "backup_run ", status)
    rc, out, log = deploy(tmp, SELESAI="2")
    assert rc == 0, out
    assert out.count("waiting for the running jobs of the panel") == 1 and "backup_run" in out
    assert log.index("launchctl bootout") > [i for i, x in enumerate(log) if x == "sleep 5"][1], "the panel must be stopped only after the job is finished"


def test_a_job_started_while_the_release_is_applied_is_waited_for(box):
    """`macpanel setup upgrade` can run for several minutes: a job that starts in the meantime must not be cut off either."""
    tmp, db = box
    (tmp / "repo/cli/macpanel").write_text("#!/bin/bash\n/usr/bin/sqlite3 \"$HOME/.config/macminiops/panel/panel.db\" \"INSERT INTO jobs(action,status) VALUES('backup_run ','berjalan')\"\n")
    rc, out, log = deploy(tmp, SELESAI="1")
    assert rc == 0 and "sleep 5" in log, out
    assert log.index("sleep 5") < log.index("launchctl bootout")


def test_a_job_that_never_ends_keeps_the_old_panel(box):
    tmp, db = box
    add(db, "db_upgrade pgsql", "berjalan")
    rc, out, log = deploy(tmp, DEPLOY_WAIT="10")
    assert rc == 1 and "db_upgrade pgsql" in out and "DEPLOY_NOW=1" in out
    assert "launchctl bootout" not in log, "the old panel must not be stopped"


def test_the_wait_can_be_skipped_on_purpose(box):
    tmp, db = box
    add(db, "docker_pull x", "berjalan")
    rc, out, log = deploy(tmp, DEPLOY_NOW="1")
    assert rc == 0 and "launchctl bootout" in log, out


def test_a_dead_panel_with_leftover_rows_does_not_block(box):
    tmp, db = box
    add(db, "backup_run ", "berjalan")
    (tmp / "panel-hidup").unlink()
    rc, out, log = deploy(tmp)
    assert rc == 0 and "sleep 5" not in log, out


def test_an_unreadable_database_does_not_block(box):
    tmp, db = box
    db.close()
    os.remove(tmp / "home/.config/macminiops/panel/panel.db")
    rc, out, _ = deploy(tmp)
    assert rc == 0, out
