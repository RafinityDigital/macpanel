"""macpanel backup dest: validation of the offsite destination/age key, and the REAL offsite status (not just a marker file)."""

import json
import os
import time
from pathlib import Path

import pytest
from labcli import backupdest as bd

KEYS = json.loads((Path(__file__).resolve().parents[2] / "internal/backup/testdata/recipients.json").read_text())
AGE_OK, AGE_PQ = (k["key"] for k in KEYS if not k["problem"])


class A:
    def __init__(self, dact="set", dir=None, age=None):
        self.dact, self.dir, self.age_recipient = dact, dir, age


@pytest.fixture
def env(tmp_path, monkeypatch):
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    monkeypatch.setattr(bd, "DEST_CONF", cfg / "backup-dest.conf")
    monkeypatch.setattr(bd, "LAST", cfg / "offsite-last.json")
    vol = tmp_path / "Volumes" / "disk"
    (vol / "mm").mkdir(parents=True)
    # fake /Volumes: mounted() and DIR_RE are redirected to tmp_path
    monkeypatch.setattr(bd, "DIR_RE", __import__("re").compile(r"^" + str(tmp_path / "Volumes") + r"/[A-Za-z0-9._ -]+(/[A-Za-z0-9._ -]+){0,3}$"))
    monkeypatch.setattr(bd, "volume_of", lambda p: str(tmp_path / "Volumes" / "disk"))
    monkeypatch.setattr(os.path, "ismount", lambda p: p == str(vol))
    monkeypatch.setattr(bd, "AGE", tmp_path / "bin" / "age")  # not installed; this machine's own `age` is never run
    monkeypatch.setattr(bd.pkglock, "PATH", cfg / "update.lock")
    return vol


def test_rejects_dir_outside_volumes_and_dotdot(env):
    for bad in ("/tmp/x", "/Users/x", "/Volumes/../etc", "/Volumes"):
        with pytest.raises(SystemExit):
            bd.cmd_dest(A(dir=bad))


def age(env, body="cat >/dev/null"):
    """Install a fake `age`."""
    bd.AGE.parent.mkdir(exist_ok=True)
    bd.AGE.write_text(f"#!/bin/sh\n{body}\n")
    bd.AGE.chmod(0o755)


def status(capsys):
    capsys.readouterr()
    bd.cmd_dest(A("status"))
    return json.loads(capsys.readouterr().out)["age"]


@pytest.mark.parametrize("k", KEYS, ids=lambda k: k["what"])
def test_a_public_key_is_checked_down_to_its_checksum(env, capsys, err_code, k):
    """The panel (Go) and the browser use the same examples. One miscopied letter means a backup nobody can open."""
    want = {"": "", "private": "err.backup.secrets_private_key", "shape": "err.backup.secrets_unknown_key", "broken": "err.backup.secrets_broken_key"}[k["problem"]]
    if k["key"] == "":  # empty turns it off, it is not a typo
        return
    if not want:
        bd.cmd_dest(A(age=k["key"]))
        assert bd.read_dest()["AGE_RECIPIENT"] == k["key"]
        return
    with pytest.raises(SystemExit):
        bd.cmd_dest(A(age=k["key"]))
    err = capsys.readouterr().err
    assert err_code(err)[0] == want
    assert "QQQQ" not in err.upper(), "error messages end up in the job log; the key must not be in them"
    assert not bd.DEST_CONF.exists()


def test_status_names_the_key_without_printing_all_of_it(env, capsys):
    """The panel masks runs of 40 or more letters, so a full key would show up as [disamarkan]."""
    assert status(capsys) == {"key": "", "ok": False, "installed": False}
    bd.cmd_dest(A(age=AGE_OK))
    assert status(capsys) == {"key": f"{AGE_OK[:16]}…{AGE_OK[-6:]}", "ok": True, "installed": False}
    age(env)
    assert status(capsys)["installed"]
    bd.write_dest({"AGE_RECIPIENT": AGE_OK[:-1]})  # saved by an older version, which only checked the prefix
    assert not status(capsys)["ok"]


def test_turning_it_off_keeps_the_rest_of_the_settings(env):
    bd.cmd_dest(A(dir=str(env / "mm"), age=AGE_OK))
    bd.cmd_dest(A(age=""))
    assert bd.read_dest() == {"OFFSITE_DIR": str(env / "mm"), "AGE_RECIPIENT": "", "BACKUP_DIR": ""}


def test_a_key_this_age_cannot_use_is_refused_before_the_first_backup(env, capsys):
    """age before 1.3 does not know post-quantum keys. Without trying the key here, the next backup silently lacks the secrets."""
    bd.cmd_dest(A(age=AGE_OK))
    age(env, 'case "$*" in *age1pq1*) echo "age: error: unknown recipient type" >&2; exit 1;; esac; cat')
    with pytest.raises(SystemExit):
        bd.cmd_dest(A(age=AGE_PQ))
    assert "Perbarui age" in capsys.readouterr().err and bd.read_dest()["AGE_RECIPIENT"] == AGE_OK
    bd.cmd_dest(A(age=AGE_OK))


@pytest.fixture
def brew(env, monkeypatch):
    calls = []

    def run(cmd, **_):
        calls.append(cmd)
        if run.rc == 0:
            age(env)
        return run.rc

    run.rc, run.calls = 0, calls
    monkeypatch.setattr(bd, "stream", run)
    return run


def test_install_age_once(brew, capsys):
    bd.cmd_dest(A("install-age"))
    bd.cmd_dest(A("install-age"))
    assert brew.calls == [[bd.BREW, "install", "age"]]
    assert capsys.readouterr().out.splitlines() == ["OK: age terpasang", "sudah terpasang: age"]


def test_a_failed_install_can_be_repeated(brew, capsys):
    brew.rc = 1
    with pytest.raises(SystemExit):
        bd.cmd_dest(A("install-age"))
    assert "OK" not in capsys.readouterr().out
    brew.rc = 0
    bd.cmd_dest(A("install-age"))
    assert "OK: age terpasang" in capsys.readouterr().out


def test_install_waits_for_other_package_work(brew):
    with bd.pkglock.hold("macpanel update apply"), pytest.raises(SystemExit):
        bd.cmd_dest(A("install-age"))
    assert brew.calls == []


def test_config_file_is_0600_and_dir_validated_exists_and_writable(env):
    bd.cmd_dest(A(dir=str(env / "mm"), age=AGE_OK))
    assert oct(bd.DEST_CONF.stat().st_mode & 0o777) == "0o600"
    assert (env / "mm/macmini-backup").is_dir(), "the marker for backup.sh: this is the disk that was chosen"
    with pytest.raises(SystemExit):
        bd.cmd_dest(A(dir=str(env / "tidak-ada")))


def conf(env):
    bd.cmd_dest(A(dir=str(env / "mm")))


def last(env, **kw):
    d = {"ok": True, "name": "20261204-020000", "dir": str(env / "mm"), "at": int(time.time())}
    d.update(kw)
    bd.LAST.write_text(json.dumps(d))
    (env / "mm" / "macmini-backup" / d["name"]).mkdir(parents=True, exist_ok=True)


def test_not_configured_is_not_offsite(env):
    st = bd.offsite_state()
    assert not st["configured"] and not st["ok"]


def test_marker_file_alone_is_not_offsite(env):
    conf(env)
    assert not bd.offsite_state()["ok"] and bd.offsite_state()["error"] == "belum pernah tersalin"


def test_verified_recent_copy_present_is_offsite(env):
    conf(env)
    last(env)
    assert bd.offsite_state()["ok"]


def test_failed_last_sync_reports_reason(env):
    conf(env)
    last(env, ok=False, error="disk tidak terpasang")
    st = bd.offsite_state()
    assert not st["ok"] and st["error"] == "disk tidak terpasang"


def test_stale_copy_is_not_offsite(env):
    conf(env)
    last(env, at=int(time.time()) - 15 * 86400)
    st = bd.offsite_state()
    assert not st["ok"] and "14 hari" in st["error"]


def test_copy_missing_from_disk_is_not_offsite(env):
    conf(env)
    last(env)
    os.rmdir(env / "mm" / "macmini-backup" / "20261204-020000")
    assert not bd.offsite_state()["ok"]


def test_record_for_other_dir_is_ignored(env):
    conf(env)
    last(env, dir="/Volumes/lain/mm")
    assert not bd.offsite_state()["ok"]


def test_clear_removes_destination(env):
    bd.cmd_dest(A(dir=str(env / "mm"), age=AGE_OK))
    bd.cmd_dest(A("clear"))
    assert bd.read_dest() == {"OFFSITE_DIR": "", "AGE_RECIPIENT": "", "BACKUP_DIR": ""}


def test_dotdot_inside_a_valid_looking_path_is_rejected(env):
    """DIR_RE allows dots (disk names contain dots), so a '..' component must be rejected by a check of its own."""
    vol = env.parent
    with pytest.raises(SystemExit):
        bd.cmd_dest(A(dir=f"{vol}/disk/../disk/mm"))  # exists, is writable, and passes DIR_RE: only the ".." check rejects it


def test_clear_keeps_the_active_backup_location(env):
    bd.write_dest({"OFFSITE_DIR": str(env / "mm"), "BACKUP_DIR": str(env)})
    bd.cmd_dest(A("clear"))
    assert bd.read_dest()["BACKUP_DIR"] == str(env) and bd.read_dest()["OFFSITE_DIR"] == ""
