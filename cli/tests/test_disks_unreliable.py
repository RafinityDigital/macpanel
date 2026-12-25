"""Disks that cannot be trusted: diskutil fails, a disk is slow to wake up, is pulled out in the middle of a scan, or is another disk with the same name.

The rule: a failed reading must not show up as "no disk" or "empty", and doubt means do not unmount.
"""

import argparse
import os
import shutil
import subprocess
import types

import pytest
from labcli import backup as B
from labcli import backuploc as L
from labcli import dockerloc, volumes
from labcli import drives as D
from labcli import volscan as S
from test_backup_location_matrix import EXT, INT, world  # noqa: F401 - fixture
from test_backup_retention import ext, names  # noqa: F401 - fixture
from test_backup_schedule import running_backup

# ---------------------------------------------------------------- a read error is not "empty"


@pytest.mark.parametrize("answer", [subprocess.CompletedProcess([], 1, b"", b"boom"), subprocess.CompletedProcess([], 0, b"<?xml version", b"")])
def test_a_failing_diskutil_is_not_an_empty_list(monkeypatch, capsys, answer):
    monkeypatch.setattr(D, "_run", lambda argv, timeout=30: answer)
    with pytest.raises(SystemExit) as e:
        D.sys_drive(argparse.Namespace(dact="list"))
    out = capsys.readouterr()
    assert e.value.code and out.out == "" and "diskutil" in out.err


def test_no_external_disk_is_an_empty_list(monkeypatch, capsys):
    import plistlib

    monkeypatch.setattr(D, "_run", lambda argv, timeout=30: subprocess.CompletedProcess(argv, 0, plistlib.dumps({"AllDisks": [], "AllDisksAndPartitions": [], "WholeDisks": []}), b""))
    D.sys_drive(argparse.Namespace(dact="list"))
    assert capsys.readouterr().out == '{"disks": [], "images": []}\n'


MOUNTS = "/dev/disk3s5 on /System/Volumes/Data (apfs, local)\n/dev/disk5s1 on /Volumes/Lambat (exfat, local)\n/dev/disk6s1 on /Volumes/Cepat (apfs, local)\n"


def test_a_disk_that_wakes_up_slowly_does_not_hide_the_others(monkeypatch):
    """A sleeping HDD can make `diskutil info` take more than 15 seconds. The whole disk list used to fail with a traceback."""
    real = subprocess.run

    def run(argv, **kw):
        if argv[-1] == "/Volumes/Lambat":
            raise subprocess.TimeoutExpired(argv, kw["timeout"])
        return subprocess.CompletedProcess(argv, 1, b"", b"") if argv[0] == volumes.DISKUTIL else real(argv, **kw)

    monkeypatch.setattr(volumes.subprocess, "run", run)
    rows = volumes.collect(MOUNTS, disk_usage=lambda p: types.SimpleNamespace(total=100, free=50))
    assert {r["mount"] for r in rows} == {"/System/Volumes/Data", "/Volumes/Lambat", "/Volumes/Cepat"}


def test_a_failing_mount_command_is_not_an_empty_list(monkeypatch, capsys):
    monkeypatch.setattr(volumes.subprocess, "run", lambda argv, **kw: subprocess.CompletedProcess(argv, 1, "", "boom"))
    with pytest.raises(SystemExit):
        volumes.sys_volumes()
    assert capsys.readouterr().out == ""


# ---------------------------------------------------------------- unmounting a disk


def test_unknown_docker_state_counts_as_running(monkeypatch):
    """A stuck Docker makes its check raise an error. That used to be read as "not running", so its data disk could be unmounted by force."""

    def hang():
        raise subprocess.TimeoutExpired(["docker", "info"], 10)

    monkeypatch.setattr(dockerloc, "_docker_running", hang)
    assert D._docker_running() is True


def test_a_stale_lock_does_not_hold_the_disk_hostage(tmp_path):
    """A lock is left behind every time a backup fails, and its pid is reused after a reboot. The "backup is running" block cannot be forced."""
    (tmp_path / "pid").write_text(str(os.getpid()))
    assert D.backup_running(tmp_path) is False
    with running_backup() as pid:
        (tmp_path / "pid").write_text(str(pid))
        assert D.backup_running(tmp_path) is True


# ---------------------------------------------------------------- scanning a disk that is unplugged


def test_a_disk_pulled_out_during_the_scan_is_not_complete(tmp_path, monkeypatch, capsys):
    """The result used to be "complete" with whatever numbers there were, and it overwrote the correct old result."""
    root = tmp_path / "Ext"
    for d in ("a", "b", "c"):
        (root / d).mkdir(parents=True)
        (root / d / "f.bin").write_bytes(b"x" * 9000)
    vol = dict(mount=str(root), name="Ext", kind="external")
    monkeypatch.setattr(S, "resolve", lambda mount, vols=None: vol)
    monkeypatch.setattr(S, "SCAN_DIR", tmp_path / "scan")
    S.sys_vol(types.SimpleNamespace(vact="scan", mount=str(root)))
    good = S.load_all()[str(root)]
    assert good["complete"] is True
    real, seen = os.scandir, []

    def scandir(p="."):
        if str(p).startswith(str(root)):
            seen.append(p)
            if len(seen) == 3:
                shutil.move(root, tmp_path / "dicabut")
        return real(p)

    monkeypatch.setattr(S.os, "scandir", scandir)
    with pytest.raises(SystemExit):
        S.sys_vol(types.SimpleNamespace(vact="scan", mount=str(root)))
    assert "dicabut" in capsys.readouterr().err
    assert S.load_all()[str(root)] == good, "the correct old result must survive"


# ---------------------------------------------------------------- another disk with the same name


def swap(w):
    """The disk of the location is unplugged, then another disk with the same name is plugged in: mounted, but without the panel's backup folder."""
    shutil.move(w.root, w.disk.parent / "asli")
    (w.disk / "foto.jpg").write_text("x")


def test_another_disk_with_the_same_name_does_not_erase_the_catalog(ext):  # noqa: F811
    """The catalog remembers backups on an unplugged disk. Another disk with the same name used to be read as "mounted and empty", so all its rows vanished."""
    swap(ext)
    rows = [r for r in L.listing() if r["loc"] == str(ext.disk)]
    assert sorted(r["name"] for r in rows) == EXT and not any(r["available"] for r in rows)
    row = {r["id"]: r for r in L.locations()}[str(ext.disk)]
    assert row["active"] and row["mounted"] is False and row["count"] == 3
    assert B.bk_names() == []


def test_backups_are_not_moved_to_another_disk_with_the_same_name(ext, capsys):  # noqa: F811
    swap(ext)
    with pytest.raises(SystemExit):
        L.move([INT[0]])
    assert INT[0] in names(ext.internal) and not (ext.disk / L.SUBDIR).exists()


def test_choosing_the_new_disk_makes_it_the_location(ext, monkeypatch):  # noqa: F811
    """A reformatted disk: the panel only offers locations that are not active, so the way is through the internal disk and back."""
    swap(ext)
    monkeypatch.setattr(L, "sync_mount_agent", lambda on: None)
    L.set_location(L.INTERNAL)
    assert {r["id"]: r for r in L.locations()}[str(ext.disk)]["mounted"] is True, "it must be selectable"
    assert L.set_location(str(ext.disk))["active"] == str(ext.disk)
    assert L.is_mounted(str(ext.disk)) and (ext.disk / L.SUBDIR).is_dir()
