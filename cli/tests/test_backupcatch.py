"""Catching up on one scheduled backup that was missed because the Mac was off (backupcatch.py). No real launchd, database, or backup."""

import json
import plistlib
import time
import types
from datetime import datetime

import pytest
from labcli import autoupdate, backup, setup, update
from labcli import backupcatch as C

DAY = 86400


def at(s):
    return int(datetime.strptime(s, "%Y-%m-%d %H:%M").timestamp())


@pytest.fixture
def box(tmp_path, monkeypatch):
    """Daily schedule 02:30, turned on Dec 1, last backup Dec 10 02:40. b.now = a fake clock; sleep moves it forward."""
    b = types.SimpleNamespace(now=at("2026-12-13 08:00"), ran=[], off=False, down=[], busy="", mounted=True, tmp=tmp_path)
    monkeypatch.setattr(C, "STATE", tmp_path / "catchup.json")
    monkeypatch.setattr(C, "ATTEMPT", tmp_path / "attempt")
    monkeypatch.setattr(backup, "BK_PLIST", tmp_path / "bk.plist")
    monkeypatch.setattr(backup, "BK_CONF", tmp_path / "backup.conf")
    backup.BK_PLIST.write_bytes(plistlib.dumps({"StartCalendarInterval": {"Hour": 2, "Minute": 30}}))
    b.last = at("2026-12-10 02:40")
    monkeypatch.setattr(update, "backup_state", lambda: dict(ok=b.mounted, loc="Disk", last=b.last))
    monkeypatch.setattr(update, "last_ordinary", lambda: b.last, raising=False)
    monkeypatch.setattr(setup, "disabled", lambda label: b.off)
    monkeypatch.setattr(C, "databases_down", lambda: b.down)
    monkeypatch.setattr(autoupdate, "busy", lambda: b.busy)

    def stream(cmd, env=None):
        b.ran.append((b.now, cmd, env))
        b.last = b.now + 600
        return 0

    monkeypatch.setattr(C, "stream", stream)
    C.anchor(at("2026-12-01 09:00"))
    b.sleep = lambda s: setattr(b, "now", b.now + s)
    b.run = lambda: C.run(sleep=b.sleep, now=lambda: b.now)
    return b


def test_three_missed_nights_run_exactly_one_backup(box, monkeypatch):
    monkeypatch.setitem(C.ENV, "BACKUP_FORCE", "1")
    assert box.run() == 0
    assert len(box.ran) == 1 and box.ran[0][1][1].endswith("scripts/backup.sh")
    assert box.ran[0][0] >= at("2026-12-13 08:05"), "the services should get time after login"
    assert "BACKUP_FORCE" not in box.ran[0][2], "it must still obey ENABLED and EVERY_DAYS in backup.sh"
    box.now += 3600
    assert box.run() == 0 and len(box.ran) == 1, "second login on the same day"


def test_a_crash_during_the_catch_up_is_not_repeated_at_every_login(box, monkeypatch):
    monkeypatch.setattr(C, "stream", lambda cmd, env=None: box.ran.append(1) or 1)
    assert box.run() == 1
    box.now += 3600
    assert box.run() == 0 and len(box.ran) == 1


@pytest.mark.parametrize("why", ["conf", "launchctl", "noplist", "notmissed", "attempted", "fresh", "clock"])
def test_nothing_runs_when_there_is_nothing_to_catch_up(box, why):
    if why == "conf":
        backup.BK_CONF.write_text("ENABLED=0\n")
    if why == "launchctl":
        box.off = True
    if why == "noplist":
        backup.BK_PLIST.unlink()
    if why == "notmissed":
        box.last = at("2026-12-13 02:41")
    if why == "attempted":  # the schedule ran but failed: that already shows in the log, it is not "missed"
        C.ATTEMPT.write_text(str(at("2026-12-13 02:30") + 1))
    if why == "fresh":  # the agent has only just been installed by a panel update: there is no record yet
        C.STATE.unlink()
    if why == "clock":
        C.STATE.write_text(json.dumps({"since": box.now + 9 * DAY}))
    assert box.run() == 0 and not box.ran


def test_no_catch_up_right_after_the_schedule_is_changed(box):
    C.anchor(box.now - 60)
    assert box.run() == 0 and not box.ran
    box.now += DAY
    assert box.run() == 0 and len(box.ran) == 1, "the next slot should still be caught up on"


def test_interval_schedules_wait_for_their_own_interval(box):
    backup.BK_CONF.write_text("ENABLED=1\nEVERY_DAYS=7\n")
    assert box.run() == 0 and not box.ran
    box.now += 4 * DAY
    assert box.run() == 0 and len(box.ran) == 1


def test_waits_for_disk_database_and_other_jobs(box):
    box.mounted, box.down, box.busy = False, ["mariadb"], "panel"
    steps = iter([lambda: setattr(box, "mounted", True), lambda: setattr(box, "down", []), lambda: setattr(box, "busy", "")])

    def sleep(s):
        box.now += s
        if s == C.sched.RETRY:
            next(steps)()

    assert C.run(sleep=sleep, now=lambda: box.now) == 0 and len(box.ran) == 1
    assert box.ran[0][0] == at("2026-12-13 08:05") + 3 * C.sched.RETRY


def test_turning_the_schedule_off_while_waiting_cancels(box):
    box.mounted = False

    def sleep(s):
        box.now += s
        if s == C.sched.RETRY:
            backup.BK_CONF.write_text("ENABLED=0\n")
            box.mounted = True

    assert C.run(sleep=sleep, now=lambda: box.now) == 0 and not box.ran


def test_gives_up_after_about_twelve_hours(box, capsys):
    box.mounted = False
    assert box.run() == 1 and not box.ran and "dilepas" in capsys.readouterr().out
    assert box.now < at("2026-12-14 02:30")
    box.mounted = True
    assert box.run() == 0 and not box.ran, "a slot that was given up must not be tried again at the next login"


@pytest.mark.macos
def test_backup_script_records_that_it_started_and_refuses_a_forced_run_while_busy(tmp_path):
    from test_backup_schedule import run_script, running_backup

    a, b, c = (tmp_path / n for n in "abc")
    for d in (a, b, c):
        d.mkdir()
    t0 = int(time.time())
    run_script(a, None)
    assert int((a / "h/.config/macminiops/backup-attempt").read_text()) >= t0
    with running_backup() as pid:
        r = run_script(b, None, force=True, lock_pid=pid)
        assert r.returncode == 5 and "sedang berjalan" in r.stdout, "a person asked for it, but there is no new backup: that is not a success"
        assert run_script(c, None, lock_pid=pid).returncode == 0, "the schedule should stay silent"


def test_agent_is_installed_by_upgrade_only_where_backups_are_scheduled(tmp_path, monkeypatch):
    done = []
    monkeypatch.setattr(setup, "panel_site", lambda: None)
    monkeypatch.setattr(setup, "ensure_agent", lambda label, data: done.append((label, data)))
    monkeypatch.setattr(backup, "BK_PLIST", tmp_path / "bk.plist")
    setup.upgrade()
    assert not done
    backup.BK_PLIST.write_bytes(b"x")
    setup.upgrade()
    assert [d[0] for d in done] == [C.LABEL] and done[0][1]["RunAtLoad"] is True and "StartInterval" not in done[0][1]
    from labcli import uninstall

    assert C.LABEL in uninstall.PANEL_AGENTS
