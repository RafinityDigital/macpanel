"""Automatic backup schedule: can be turned off, interval 1-30 days; backup.sh respects it (fake HOME, does not touch real data)."""

import contextlib
import os
import plistlib
import subprocess
import time
import types

import pytest
from labcli import backup as B

SCRIPT = os.path.join(os.path.dirname(__file__), "..", "backup.sh")


def run_script(tmp_path, conf, force=False, last_age_h=None, dest=None, extra_env=None, lock_pid=None):
    home = tmp_path / "h"
    (home / ".config/macminiops").mkdir(parents=True)
    (home / ".config/macminiops/db.env").write_text("exit 9\n")  # stops at the dump step: only the decision to run or to skip is tested here
    mp = tmp_path / "mp"
    (mp / "backup/staging").mkdir(parents=True)
    if conf is not None:
        (home / ".config/macminiops/backup.conf").write_text(conf)
    if last_age_h is not None:
        d = mp / "backup/staging" / time.strftime("%Y%m%d-%H%M%S", time.localtime(time.time() - last_age_h * 3600))
        d.mkdir()  # its modification time is "just now", like a folder opened in Finder: what counts is its name
    if dest is not None:
        (home / ".config/macminiops/backup-dest.conf").write_text(dest)
    if lock_pid is not None:
        (mp / "backup/.lock").mkdir()
        (mp / "backup/.lock/pid").write_text(str(lock_pid))
    env = dict(os.environ, HOME=str(home), MACPANEL_HOME=str(mp), **(extra_env or {}))
    env.pop("BACKUP_FORCE", None)
    if force:
        env["BACKUP_FORCE"] = "1"
    r = subprocess.run(["/bin/bash", SCRIPT], env=env, capture_output=True, text=True, timeout=60)
    return r


def test_script_skips_when_disabled(tmp_path):
    r = run_script(tmp_path, "KEEP=7\nENABLED=0\nEVERY_DAYS=1\n")
    assert r.returncode == 0 and "dimatikan" in r.stdout and not list((tmp_path / "mp/backup/staging").glob("*/postgres*"))


@pytest.mark.macos
def test_script_skips_when_recent_for_interval(tmp_path):
    r = run_script(tmp_path, "ENABLED=1\nEVERY_DAYS=3\n", last_age_h=24)
    assert r.returncode == 0 and "kurang dari 3 hari" in r.stdout


def test_script_runs_when_interval_elapsed_or_daily(tmp_path):
    # the fake db.env stops the dump step: that is the sign that the script did NOT skip (no "dilewati")
    r = run_script(tmp_path, "ENABLED=1\nEVERY_DAYS=3\n", last_age_h=80)
    assert "dilewati" not in r.stdout and r.returncode != 0
    r = run_script(tmp_path / "x", "ENABLED=1\nEVERY_DAYS=1\n", last_age_h=1) if (tmp_path / "x").mkdir() is None else None
    assert "dilewati" not in r.stdout


def test_force_overrides_disabled_and_interval(tmp_path):
    r = run_script(tmp_path, "ENABLED=0\nEVERY_DAYS=30\n", force=True, last_age_h=1)
    assert "dilewati" not in r.stdout and "dimatikan" not in r.stdout


def test_no_conf_means_daily_enabled(tmp_path):
    r = run_script(tmp_path, None)
    assert "dilewati" not in r.stdout and "dimatikan" not in r.stdout


def test_first_scheduled_backup_runs_and_a_refused_folder_is_reported(tmp_path):
    """Regression 2026-12-24: a folder that is empty or that macOS denies stopped the script without a message."""
    r = run_script(tmp_path, "ENABLED=1\nEVERY_DAYS=7\n")  # no backup at all yet
    assert "dilewati" not in r.stdout and (tmp_path / "mp/backup/.lock").exists(), "it must get as far as starting its work"
    if os.getuid() == 0:
        return
    (tmp_path / "x").mkdir()
    st = tmp_path / "x/mp/backup/staging"
    st.mkdir(parents=True)
    home = tmp_path / "x/h/.config/macminiops"
    home.mkdir(parents=True)
    (home / "backup.conf").write_text("ENABLED=1\nEVERY_DAYS=7\n")
    st.chmod(0)
    try:
        env = {k: v for k, v in os.environ.items() if k != "BACKUP_FORCE"}
        r = subprocess.run(["/bin/bash", SCRIPT], env=dict(env, HOME=str(tmp_path / "x/h"), MACPANEL_HOME=str(tmp_path / "x/mp")), capture_output=True, text=True, timeout=60)
    finally:
        st.chmod(0o700)
    assert r.returncode == 4 and "menolak akses" in r.stdout and '"ok":false' in (home / "backup-last.json").read_text()


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    plist = tmp_path / "bk.plist"
    plist.write_bytes(plistlib.dumps({"Label": "x", "StartCalendarInterval": {"Hour": 2, "Minute": 30}}))
    monkeypatch.setattr(B, "BK_PLIST", plist)
    monkeypatch.setattr(B, "BK_CONF", tmp_path / "backup.conf")
    calls = []
    monkeypatch.setattr(B, "sh", lambda cmd, **k: calls.append(cmd) or types.SimpleNamespace(returncode=0, stdout="", stderr=""))
    return calls


def args(**kw):
    d = dict(cact="set", time="03:15", keep=5, days=0, extra_days=0, enabled="yes", every_days=1)
    d.update(kw)
    return types.SimpleNamespace(**d)


def test_set_disabled_disables_agent_and_persists(cfg, capsys):
    B.bk_config(args(enabled="no", every_days=2))
    out = capsys.readouterr().out
    assert "DIMATIKAN" in out
    assert ["/bin/launchctl", "disable", f"gui/{os.getuid()}/{B.BK_LABEL}"] in cfg
    assert not any(c[1] == "bootstrap" for c in cfg), "turned off: it must not be bootstrapped again"
    assert B.bk_read_sched() == (False, 2)


def test_set_enabled_enables_and_bootstraps(cfg, capsys):
    B.bk_config(args(enabled="no"))
    cfg.clear()
    B.bk_config(args(enabled="yes", every_days=3))
    out = capsys.readouterr().out
    assert "tiap 3 hari" in out
    assert [c[1] for c in cfg if c[1] != "print"][:3] == ["bootout", "enable", "bootstrap"]  # print: waits until the old job is gone
    assert B.bk_read_sched() == (True, 3)


def test_get_reports_schedule_and_defaults(cfg, capsys):
    B.bk_config(types.SimpleNamespace(cact="get"))
    d = __import__("json").loads(capsys.readouterr().out)
    assert d["enabled"] is True and d["every_days"] == 1 and d["time"] == "02:30"


@pytest.mark.parametrize("kw", [dict(every_days=0), dict(every_days=31), dict(enabled="maybe"), dict(time="25:00"), dict(keep=0)])
def test_set_rejects_bad_values(cfg, kw):
    with pytest.raises(SystemExit):
        B.bk_config(args(**kw))
    assert not B.BK_CONF.exists()


def test_schedule_can_be_set_on_a_fresh_install_without_the_agent(cfg, capsys):
    """Before: FileNotFoundError, because the plist had only ever been created by hand."""
    B.BK_PLIST.unlink()
    B.bk_config(args(time="04:20"))
    d = plistlib.loads(B.BK_PLIST.read_bytes())
    assert d["StartCalendarInterval"] == {"Hour": 4, "Minute": 20} and d["ProgramArguments"][1].endswith("scripts/backup.sh")


def test_corrupt_conf_falls_back_to_defaults(cfg):
    B.BK_CONF.write_text("ENABLED=9\nEVERY_DAYS=999\n")
    assert B.bk_read_sched() == (True, 1)


def test_manual_run_forces_backup(monkeypatch):
    seen = {}
    monkeypatch.setattr(B, "stream", lambda cmd, **k: seen.update(k) or 0)
    with pytest.raises(SystemExit):
        B.backup(types.SimpleNamespace(act="run"))
    assert seen["env"]["BACKUP_FORCE"] == "1", "a manual backup must not be skipped by the schedule"


# ----------------------------------------------------------------- single backup location (an external disk can be unplugged)

GONE = "BACKUP_DIR=/Volumes/zz-tidak-ada-disk-ini\n"


def last_json(tmp_path):
    import json

    f = tmp_path / "h/.config/macminiops/backup-last.json"
    return json.loads(f.read_text()) if f.exists() else None


def test_scheduled_run_skips_with_a_warning_when_the_location_disk_is_gone(tmp_path):
    r = run_script(tmp_path, None, dest=GONE)
    assert r.returncode == 0 and "tidak ditemukan" in r.stdout and "saat disk dicolok" in r.stdout
    last = last_json(tmp_path)
    assert last["ok"] is False and last["loc"] == "/Volumes/zz-tidak-ada-disk-ini" and last["error"] == "lokasi tidak ditemukan"
    assert not list((tmp_path / "mp/backup/staging").iterdir()), "there must be no partial backup when the location is missing"
    assert not (tmp_path / "mp/backup/.work").exists()


def test_manual_run_fails_loudly_when_the_location_disk_is_gone(tmp_path):
    r = run_script(tmp_path, None, force=True, dest=GONE)
    assert r.returncode == 6 and "tidak ditemukan" in r.stdout, "a manual run must not look successful, and not 3: there is no partial backup here"


def test_mount_trigger_stays_silent_when_the_location_disk_is_not_the_one_plugged_in(tmp_path):
    r = run_script(tmp_path, None, dest=GONE, extra_env={"BACKUP_ON_MOUNT": "1"})
    assert r.returncode == 0 and r.stdout == "" and last_json(tmp_path) is None


def test_mount_trigger_does_nothing_when_the_location_is_internal(tmp_path):
    r = run_script(tmp_path, None, extra_env={"BACKUP_ON_MOUNT": "1"})
    assert r.returncode == 0 and r.stdout == "" and not list((tmp_path / "mp/backup/staging").iterdir())


@contextlib.contextmanager
def running_backup():
    """pid of a process that shows up in `ps` as a running backup.sh."""
    p = subprocess.Popen(["/bin/bash", "-c", "exec -a /srv/scripts/backup.sh sleep 60"])
    try:
        while "backup.sh" not in subprocess.run(["ps", "-o", "command=", "-p", str(p.pid)], capture_output=True, text=True).stdout.split(" ")[0]:
            time.sleep(0.02)
        yield p.pid
    finally:
        p.kill()
        p.wait()


def test_a_second_run_is_refused_while_one_is_running(tmp_path):
    with running_backup() as pid:
        r = run_script(tmp_path, None, lock_pid=pid)
    assert r.returncode == 0 and "sedang berjalan" in r.stdout


def test_a_stale_lock_from_a_dead_run_is_cleared(tmp_path):
    r = run_script(tmp_path, None, lock_pid=2**22 - 3)
    assert "sedang berjalan" not in r.stdout and "dilewati" not in r.stdout


def test_script_uses_fixed_string_mount_match_and_no_unsupported_rsync_flags():
    src = open(SCRIPT).read()
    assert 'grep -qF " on $VOLX ("' in src and 'grep -qF " on $VOL ("' in src, "a disk name is not a regex: '.' and '+' must not match just anything"
    code = "\n".join(l for l in src.splitlines() if not l.lstrip().startswith("#"))
    assert "--chmod" not in code, "the rsync that ships with macOS (openrsync) rejects --chmod: the backup would fail"
