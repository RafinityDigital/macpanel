"""Backup matrix by location: internal (the default), a mounted external APFS/exFAT disk, an external location whose disk is NOT mounted, and a location folder
that cannot be read / is slow (os.scandir raises PermissionError / InterruptedError), x the `macpanel backup` commands.

Purpose: the per-location branches in backup.py / backuploc.py must not crash. An unplugged or broken disk must become a message or an "unavailable" row, not a
traceback. Everything runs through the real CLI dispatch. /Volumes, mount, diskutil, launchctl, du, and shasum are faked; all folders are in tmp_path.
"""

import functools
import hashlib
import json
import os
import plistlib
import re
import subprocess
import tarfile

import pytest
from labcli import backup as B
from labcli import backupdest as bd
from labcli import backupidx as X
from labcli import backuploc as L
from labcli import cli

INT = ["20260101-020000", "20260102-020000"]  # on the internal disk
EXT = ["20260201-020000", "20260202-020000", "20260203-020000"]  # on the external disk "Ext"

WHERE = ["internal", "apfs", "exfat", "unmounted", "unreadable", "slow", "internal-unreadable"]


def make_backup(root, name):
    d = root / name
    d.mkdir(parents=True)
    src = root.parent / f".src-{name}"
    (src / "proj").mkdir(parents=True)
    (src / "proj/a.txt").write_text("isi")
    with tarfile.open(d / "developer.tar.gz", "w:gz") as tf:
        tf.add(src / "proj", arcname="proj")
    data = (d / "developer.tar.gz").read_bytes()
    (d / "SHA256SUMS").write_text(f"{hashlib.sha256(data).hexdigest()}  developer.tar.gz\n")


class Sys:
    def __init__(self, tmp):
        self.vols = tmp / "Volumes"
        self.mounted = set()
        self.fs = {}
        self.calls = []
        self.bad = None  # (path prefix, error class) for os.scandir/os.listdir

    def sh(self, cmd, **kw):
        self.calls.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    def run(self, argv, timeout=15):
        if argv[0].endswith("mount"):
            return subprocess.CompletedProcess(argv, 0, "".join(f"/dev/disk9s1 on {m} ({self.fs[m]}, local, nodev)\n" for m in sorted(self.mounted)), "")
        if argv[0].endswith("diskutil"):
            return subprocess.CompletedProcess(argv, 0, plistlib.dumps({"Internal": False}).decode(), "")
        raise AssertionError(argv)


@pytest.fixture
def world(monkeypatch, tmp_path):
    x = Sys(tmp_path)
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    internal = tmp_path / "mp/backup/staging"
    internal.mkdir(parents=True)
    disk = x.vols / "Ext"
    disk.mkdir(parents=True)
    monkeypatch.setattr(bd, "DEST_CONF", cfg / "backup-dest.conf")
    monkeypatch.setattr(bd, "LAST", cfg / "offsite-last.json")
    monkeypatch.setattr(bd, "DIR_RE", re.compile(r"^" + re.escape(str(x.vols)) + r"/[A-Za-z0-9._ -]+(/[A-Za-z0-9._ -]+){0,3}$"))
    monkeypatch.setattr(bd, "volume_of", lambda p: "/".join(p.split("/")[: len(str(x.vols).split("/")) + 1]))
    monkeypatch.setattr(os.path, "ismount", lambda p: p in x.mounted)
    for k, v in dict(
        CATALOG=cfg / "backup-catalog.json",
        INTERNAL_ROOT=internal,
        MOUNT_PLIST=tmp_path / "mount.plist",
        MOUNT_RE=re.compile(r"^\S+ on (" + re.escape(str(x.vols)) + r"/[^/]+) \(([^)]*)\)$"),
        display_name=lambda loc: "" if loc == L.INTERNAL else loc.rsplit("/", 1)[-1],
        sh=x.sh,
        _run=x.run,
        HOME=tmp_path,
        _verify=lambda folder: all(hashlib.sha256((folder / f).read_bytes()).hexdigest() == h for h, f in (ln.split("  ") for ln in (folder / "SHA256SUMS").read_text().splitlines())),
    ).items():
        monkeypatch.setattr(L, k, v)
    for k, v in dict(
        STAGING=internal,
        BK_CONF=cfg / "backup.conf",
        BK_PLIST=tmp_path / "backup.plist",
        RESTORE_DIR=tmp_path / "restore",
        BK_DB=tmp_path / "bkdb",
        BK_RESTORE=tmp_path / "restore",
        BK_RETIRED=tmp_path / "retired",
        du_kb=lambda p, timeout=40: 4,
        sh=x.sh,
    ).items():
        monkeypatch.setattr(B, k, v)
    monkeypatch.setattr(X, "INDEX_DIR", cfg / "backup-index")
    for n in INT:
        make_backup(internal, n)
    for n in EXT:
        make_backup(disk / L.SUBDIR, n)
    x.internal, x.disk, x.cfg = internal, disk, cfg
    real_scandir, real_listdir = os.scandir, os.listdir

    def guarded(real):
        def f(path="."):
            if x.bad and str(path).startswith(str(x.bad[0])):
                raise x.bad[1](13 if x.bad[1] is PermissionError else 4, "tiruan: folder tidak bisa dibaca", str(path))
            return real(path)

        return f

    monkeypatch.setattr(os, "scandir", guarded(real_scandir))
    monkeypatch.setattr(os, "listdir", guarded(real_listdir))
    real_open = os.open

    def guarded_open(path, flags, mode=0o777, *, dir_fd=None):  # rmtree opens a folder with os.open and then calls scandir(fd)
        if x.bad and isinstance(path, (str, os.PathLike)) and str(path).startswith(str(x.bad[0])) and os.path.isdir(path):
            raise x.bad[1](13, "tiruan: folder tidak bisa dibaca", str(path))
        return real_open(path, flags, mode, dir_fd=dir_fd)

    monkeypatch.setattr(os, "open", guarded_open)
    return x


def setup(x, where):
    """Mount the disk, choose the active location, fill the catalog (while everything is readable), then apply the fault."""
    x.mounted.add(str(x.disk))
    x.fs[str(x.disk)] = "exfat" if where == "exfat" else "apfs"
    bd.write_dest({"BACKUP_DIR": str(x.disk), "OFFSITE_DIR": "", "AGE_RECIPIENT": ""})
    L.refresh()  # the disk was active before, so the catalog knows it (as on a real machine)
    if where.startswith("internal"):
        bd.write_dest({"BACKUP_DIR": "", "OFFSITE_DIR": "", "AGE_RECIPIENT": ""})
        L.refresh()
    if where == "unmounted":
        x.mounted.discard(str(x.disk))
    elif where in ("unreadable", "slow"):
        x.bad = (x.disk / L.SUBDIR, PermissionError if where == "unreadable" else InterruptedError)
    elif where == "internal-unreadable":
        x.bad = (x.internal, PermissionError)


@functools.cache
def _parser():
    return cli.build_parser()


def lab(*argv):
    a = _parser().parse_args([str(v) for v in argv])
    return cli.HANDLERS[a.mod](a)


def names_at(root):
    return sorted(p.name for p in root.iterdir() if L.NAME_RE.match(p.name)) if root.is_dir() else []


ACTIVE_READABLE = {"internal", "apfs", "exfat"}
DISK_ACTIVE = {"apfs", "exfat", "unmounted", "unreadable", "slow"}


def expect(where, cmd, x):
    """(command, None when it must succeed / a piece of the die() message when the refusal is intended)."""
    mounted = where != "unmounted"
    if cmd == "move":
        if where == "unmounted":
            return ["backup", "loc", "move", "--names", INT[0]], "lokasi aktif sedang tidak terpasang"
        src = EXT[0] if where.startswith("internal") else INT[0]
        return ["backup", "loc", "move", "--names", src], None
    if cmd == "set":
        loc = "internal" if where.startswith("internal") else str(x.disk)
        return ["backup", "loc", "set", "--loc", loc], (None if mounted else "tidak ditemukan atau berupa symlink|bukan volume yang sedang terpasang")
    if cmd in ("ls", "extract"):
        n = EXT[2] if mounted else INT[1]
        tail = ["proj"] if cmd == "extract" else []
        return ["backup", cmd, n, "developer", *tail], None
    if cmd == "ls-missing-disk":
        return ["backup", "ls", EXT[2], "developer"], (None if mounted else "disk lokasinya mungkin sedang tidak terpasang")
    if cmd == "delete":
        return ["backup", "delete", INT[0]], ("gagal menghapus" if where == "internal-unreadable" else None)
    return {
        "list": ["backup", "list"],
        "loc-list": ["backup", "loc", "list"],
        "prune-dry": ["backup", "prune", "--dry-run", "--keep", "1"],
        "prune": ["backup", "prune", "--keep", "1"],
        "extras": ["backup", "extras", "info"],
        "config": ["backup", "config", "get"],
        "dest": ["backup", "dest", "status"],
    }[cmd], None


CMDS = ["list", "loc-list", "prune-dry", "prune", "delete", "ls", "ls-missing-disk", "extract", "move", "set", "extras", "config", "dest"]


@pytest.mark.parametrize("cmd", CMDS)
@pytest.mark.parametrize("where", WHERE)
def test_every_location_every_command(world, capsys, where, cmd):
    setup(world, where)
    argv, want_die = expect(where, cmd, world)
    if want_die:
        with pytest.raises(SystemExit) as e:
            lab(*argv)
        assert e.value.code == 1
        assert re.search(want_die, capsys.readouterr().err)
        return
    try:
        lab(*argv)
    except SystemExit as e:
        pytest.fail(f"{where} {' '.join(argv)}: die({capsys.readouterr().err.strip()}) code={e.code}")
    out = capsys.readouterr().out
    world.bad = None  # the checks of the result may read folders again
    active = L.INTERNAL if where.startswith("internal") else str(world.disk)
    ext_root = world.disk / L.SUBDIR

    if cmd == "list":
        j = json.loads(out)
        assert j["active"] == active
        rows = {(r["loc"], r["name"]): r["available"] for r in j["backups"]}
        assert all(rows[(L.INTERNAL, n)] for n in INT), "internal backups must always be available"
        assert all(rows.get((str(world.disk), n)) == (where != "unmounted") for n in EXT), "disk unplugged/unreadable: catalog rows must not disappear"
        saved = {(i["loc"], i["name"]) for i in L.load_catalog()["items"]}
        assert {(L.INTERNAL, n) for n in INT} | {(str(world.disk), n) for n in EXT} <= saved, "the saved catalog must not lose rows"
    elif cmd == "loc-list":
        j = json.loads(out)
        row = {r["id"]: r for r in j["locations"]}[str(world.disk)]
        assert row["mounted"] == (where != "unmounted") and row["active"] == (active != L.INTERNAL)
        if where != "unmounted":
            assert row["fs"] == world.fs[str(world.disk)] and row["weak_perms"] == (where == "exfat")
    elif cmd in ("prune-dry", "prune"):
        if where in ("internal",):
            gone = [INT[0]]
        elif where in ("apfs", "exfat"):
            gone = [EXT[1], EXT[0]]
        else:
            gone = []  # the active location is unreadable/not mounted: nothing may be pruned
        if cmd == "prune-dry":
            assert [r["name"] for r in json.loads(out)["remove"]] == gone
        else:
            assert names_at(world.internal) == sorted(set(INT) - set(gone))
            assert names_at(ext_root) == sorted(set(EXT) - set(gone))
    elif cmd == "delete":
        assert INT[0] not in names_at(world.internal) and "1 backup dihapus" in out
    elif cmd == "ls":
        j = json.loads(out)
        assert [e["name"] for e in j["entries"]] == ["proj"] and j["archive"]["loc"] == (str(world.disk) if where != "unmounted" else L.INTERNAL)
    elif cmd == "extract":
        assert "1 entri" in out or "2 entri" in out
    elif cmd == "move":
        src = EXT[0] if where.startswith("internal") else INT[0]
        dst = world.internal if where.startswith("internal") else ext_root
        assert src in names_at(dst) and "dipindahkan" in out
    elif cmd == "set":
        assert out.startswith("OK: lokasi backup") and L.active() == active
    elif cmd == "extras":
        assert set(json.loads(out)) == {"db", "restore", "retired"}
    elif cmd == "config":
        assert json.loads(out)["keep"] == 7
    elif cmd == "dest":
        assert json.loads(out)["configured"] is False


def test_matrix_covers_every_backup_subcommand():
    sub = next(a for a in _parser()._subparsers._group_actions[0].choices["backup"]._actions if a.dest == "act")
    covered = {"list", "loc", "prune", "delete", "ls", "extract", "extras", "config", "dest"}
    assert set(sub.choices) - covered == {"run", "catchup", "docker-missing", "folders"}, (
        "new backup subcommand: add it to the matrix (run = backup.sh, outside the Python CLI; catchup runs backup.sh, see test_backupcatch; docker-missing: test_backup_docker; folders: test_backupfolders)"
    )
