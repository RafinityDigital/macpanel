"""Retention, deletion, and moving of backups: the newest intact one always remains, and a failure halfway loses nothing."""

import errno
import shutil
import types

import pytest
from labcli import backup as B
from labcli import backupdest as bd
from labcli import backuploc as L
from test_backup_location_matrix import EXT, INT, make_backup, world  # noqa: F401 - fixture


@pytest.fixture
def ext(world):  # noqa: F811
    """Active location = an external disk with three intact backups."""
    world.mounted.add(str(world.disk))
    world.fs[str(world.disk)] = "apfs"
    bd.write_dest({"BACKUP_DIR": str(world.disk), "OFFSITE_DIR": "", "AGE_RECIPIENT": ""})
    L.refresh()
    world.root = world.disk / L.SUBDIR
    return world


def cut_off(root, name="20260301-020000"):
    """An interrupted copy from an old version of backup.sh: SHA256SUMS is already there, the archive is not."""
    (root / name).mkdir()
    (root / name / "SHA256SUMS").write_text("0" * 64 + "  developer.tar.gz\n" + "0" * 64 + "  mariadb-all.sql.gz\n")
    return name


def prune(keep, days=0, dry=False):
    B.bk_prune(types.SimpleNamespace(keep=keep, days=days, dry_run=dry, auto=False, expect=None, loc=""))


def names(root):
    return sorted(p.name for p in root.iterdir())


def test_retention_never_trades_a_good_backup_for_a_cut_off_copy(ext):
    bad = cut_off(ext.root)
    prune(1)
    assert names(ext.root) == [EXT[-1], bad], "the newest intact backup must remain; before, only the interrupted copy remained"


@pytest.mark.parametrize("name", ["20260301-020000", "20260201-120000"])
def test_cut_off_copies_older_than_a_good_backup_are_cleaned(ext, name, capsys):
    cut_off(ext.root, name)
    if name > EXT[-1]:
        make_backup(ext.root, "20260302-020000")
    prune(10)
    assert name not in names(ext.root) and "terputus" in capsys.readouterr().out
    assert set(EXT) <= set(names(ext.root)), "an intact backup must not be deleted along with it"


def test_the_newest_good_backup_cannot_be_deleted_but_a_cut_off_copy_can(ext, capsys):
    bad = cut_off(ext.root)
    with pytest.raises(SystemExit):
        B.bk_delete(types.SimpleNamespace(names=[EXT[-1]], loc=None))
    assert "terbaru" in capsys.readouterr().err
    B.bk_delete(types.SimpleNamespace(names=[bad], loc=None))
    assert names(ext.root) == EXT


def test_a_folder_with_an_impossible_date_does_not_stop_the_cleanup(ext):
    """Made by a person, not a backup: not counted, not deleted, and it does not stop the cleanup."""
    odd = "20260202-999999"
    (ext.root / odd).mkdir()
    prune(2, days=3650)
    assert names(ext.root) == [EXT[1], odd, EXT[2]]


def test_one_folder_that_cannot_be_deleted_does_not_protect_the_older_ones(ext, monkeypatch, capsys):
    real = shutil.rmtree

    def rmtree(p, *a, **k):
        if str(p).endswith(EXT[1]):
            raise PermissionError(errno.EACCES, "Permission denied", str(p))
        return real(p, *a, **k)

    monkeypatch.setattr(shutil, "rmtree", rmtree)
    with pytest.raises(SystemExit) as e:
        prune(1)
    assert e.value.code == 1 and names(ext.root) == [EXT[1], EXT[2]] and EXT[1] in capsys.readouterr().err


# ---------------------------------------------------------------- move


@pytest.mark.parametrize("err", [errno.ENOSPC, errno.EIO])
def test_a_move_that_breaks_halfway_keeps_the_source(ext, monkeypatch, capsys, err):
    real = shutil.copy2

    def copy(src, dst, **k):
        if "developer" in str(src):
            raise OSError(err, "tiruan", str(dst))
        return real(src, dst, **k)

    monkeypatch.setattr(shutil, "copy2", copy)
    monkeypatch.setattr(shutil.copytree, "__kwdefaults__", None)
    monkeypatch.setattr(shutil.copytree, "__defaults__", (False, None, copy, False, False))
    with pytest.raises(SystemExit) as e:
        L.move([INT[0]])
    out = capsys.readouterr().err
    assert e.value.code and INT[0] in out and "tidak dihapus" in out
    assert INT[0] in names(ext.internal) and names(ext.root) == EXT, "there must be no .moving-* leftovers"


def test_a_cut_off_copy_cannot_be_moved(ext, capsys):
    bad = cut_off(ext.internal)
    with pytest.raises(SystemExit):
        L.move([bad])
    assert "tidak lengkap" in capsys.readouterr().err
    assert bad in names(ext.internal) and names(ext.root) == EXT


def test_the_copy_is_on_the_disk_before_the_source_is_deleted(ext, monkeypatch):
    order = []
    flush, rmtree = L._flush, shutil.rmtree
    monkeypatch.setattr(L, "_flush", lambda s, c: (order.append("tulis"), flush(s, c)))
    monkeypatch.setattr(shutil, "rmtree", lambda p, *a, **k: (order.append("hapus sumber") if p == ext.internal / INT[0] else None, rmtree(p, *a, **k))[1])
    L.move([INT[0]])
    assert order == ["tulis", "hapus sumber"]


def test_a_source_that_cannot_be_deleted_is_reported(ext, monkeypatch, capsys):
    real = shutil.rmtree

    def rmtree(p, *a, **k):
        if p == ext.internal / INT[0]:
            raise PermissionError(errno.EACCES, "Permission denied", str(p))
        return real(p, *a, **k)

    monkeypatch.setattr(shutil, "rmtree", rmtree)
    with pytest.raises(SystemExit) as e:
        L.move([INT[0], INT[1]])
    err = capsys.readouterr().err
    assert e.value.code == 1 and INT[0] in err and "sumbernya tidak bisa dihapus" in err
    assert names(ext.root) == [*INT, *EXT] and names(ext.internal) == [INT[0]], "the others should still be moved"


def test_a_moved_backup_keeps_its_time(ext):
    """backup.sh judges "it is time" by the time of the folder: a moved one must not look newly created."""
    import os

    os.utime(ext.internal / INT[1], (1_700_000_000, 1_700_000_000))
    L.move([INT[1]])
    assert int((ext.root / INT[1]).stat().st_mtime) == 1_700_000_000 and INT[1] not in names(ext.internal)


# ---------------------------------------------------------------- pengaturan


@pytest.fixture
def config(world, monkeypatch):  # noqa: F811
    monkeypatch.setattr(B.launchd, "wait_gone", lambda *a: None)
    monkeypatch.setattr(B.launchd, "bootstrap", lambda *a: types.SimpleNamespace(returncode=0, stdout="", stderr=""))
    from labcli import backupcatch

    monkeypatch.setattr(backupcatch, "anchor", lambda: None)
    monkeypatch.setattr(backupcatch, "install", lambda lc: "")
    return lambda **k: B.bk_config(types.SimpleNamespace(**{**dict(cact="set", time="03:15", keep=30, days=0, extra_days=0, enabled="yes", every_days=1), **k}))


def test_a_full_disk_does_not_reset_the_retention(config, monkeypatch, capsys):
    """A truncated backup.conf is read as the defaults (keep 7): the backup of that very night would delete the rest."""
    import builtins
    import os
    from pathlib import Path

    config(keep=30)
    real_open, real_write = builtins.open, Path.write_text

    class Full:
        def __init__(self, f):
            self.f = f

        def __enter__(self):
            return self

        def __exit__(self, *a):
            self.f.close()

        def write(self, data):
            self.f.write(data[:3])
            raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(builtins, "open", lambda f, *a, **k: Full(real_open(f, *a, **k)) if isinstance(f, int) else real_open(f, *a, **k))

    def write_text(self, data, *a, **k):
        if self.name.startswith("backup.conf"):
            real_write(self, data[:3])
            raise OSError(errno.ENOSPC, "No space left on device")
        return real_write(self, data, *a, **k)

    monkeypatch.setattr(Path, "write_text", write_text)
    with pytest.raises((SystemExit, OSError)):
        config(keep=20)
    assert B.bk_read_conf()[0] == 30, "the old settings must stay in effect"
    assert [p for p in os.listdir(B.BK_CONF.parent) if p.endswith(".tmp")] == []


def test_a_damaged_schedule_file_can_be_saved_again(config, capsys):
    import plistlib

    B.BK_PLIST.write_bytes(b"<?xml version")
    config(time="04:05")
    assert plistlib.loads(B.BK_PLIST.read_bytes())["StartCalendarInterval"] == {"Hour": 4, "Minute": 5} and "OK" in capsys.readouterr().out


def test_a_truncated_plist_never_breaks_backup_commands(config, monkeypatch, tmp_path, capsys):
    """A truncated XML plist raises ExpatError, not ValueError. A single damaged plist in LaunchAgents used to make the whole configuration archive disappear
    from the backup without a message, and `macpanel backup config get` (the Backup page) failed with a traceback."""
    from labcli import backupcatch, restore

    B.BK_PLIST.write_bytes(b"<?xml version")
    B.bk_config(types.SimpleNamespace(cact="get"))
    assert '"time": "02:30"' in capsys.readouterr().out
    assert backupcatch._time() == ""
    agents = tmp_path / "agents"
    agents.mkdir()
    (agents / "com.lab.worker.rusak.plist").write_bytes(b"<?xml version")
    (agents / "com.lab.worker.baik.plist").write_bytes(b'<?xml version="1.0"?><plist version="1.0"><dict><key>Label</key><string>x</string></dict></plist>')
    monkeypatch.setattr(restore, "LAUNCH", agents)
    monkeypatch.setattr(restore, "ETC", tmp_path / "etc")
    kept, skipped = restore.plain_files()
    assert [p.name for p in kept if p.parent == agents] == ["com.lab.worker.baik.plist"] and [p.name for p in skipped if p.parent == agents] == ["com.lab.worker.rusak.plist"]
