"""Single backup location: disks are read from the system (no hard-coded names), the catalog stays when a disk is unplugged, moves are verified."""

import hashlib
import json
import os
import plistlib
import re
import subprocess
import tarfile
import types

import pytest
from labcli import backup as B
from labcli import backupdest as bd
from labcli import backupidx as X
from labcli import backuploc as L


class Sys:
    """Fake system: /Volumes in tmp_path, the list of mounted volumes can be changed, launchctl is recorded."""

    def __init__(self, tmp):
        self.vols = tmp / "Volumes"
        self.vols.mkdir()
        self.mounted = set()
        self.calls = []
        self.mount_out = ""
        self.diskutil = {}

    def add_disk(self, name, mounted=True):
        d = self.vols / name
        d.mkdir()
        if mounted:
            self.mounted.add(str(d))
        return d

    def sh(self, cmd, **kw):
        self.calls.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    def run(self, argv, timeout=15):
        if argv[0].endswith("mount"):
            return subprocess.CompletedProcess(argv, 0, self.mount_out, "")
        if argv[0].endswith("diskutil"):
            info = self.diskutil.get(argv[-1])
            if info is None:
                return subprocess.CompletedProcess(argv, 1, "", "err")
            return subprocess.CompletedProcess(argv, 0, plistlib.dumps(info).decode("latin-1"), "")
        raise AssertionError(argv)


def make_backup(root, name, files=None, mtime=None):
    d = root / name
    d.mkdir(parents=True)
    files = files or {"a.txt": b"isi-a", "b.txt": b"isi-b"}
    sums = []
    for fn, data in files.items():
        (d / fn).write_bytes(data)
        sums.append(f"{hashlib.sha256(data).hexdigest()}  {fn}")
    (d / "SHA256SUMS").write_text("\n".join(sums) + "\n")
    if mtime:
        os.utime(d, (mtime, mtime))
    return d


@pytest.fixture
def sysx(tmp_path, monkeypatch):
    x = Sys(tmp_path)
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    internal = tmp_path / "mp/backup/staging"
    internal.mkdir(parents=True)
    monkeypatch.setattr(bd, "DEST_CONF", cfg / "backup-dest.conf")
    monkeypatch.setattr(bd, "LAST", cfg / "offsite-last.json")
    monkeypatch.setattr(bd, "DIR_RE", re.compile(r"^" + re.escape(str(x.vols)) + r"/[A-Za-z0-9._ -]+(/[A-Za-z0-9._ -]+){0,3}$"))
    monkeypatch.setattr(bd, "volume_of", lambda p: "/".join(p.split("/")[: len(str(x.vols).split("/")) + 1]))
    monkeypatch.setattr(os.path, "ismount", lambda p: p in x.mounted)
    monkeypatch.setattr(L, "CATALOG", cfg / "backup-catalog.json")
    monkeypatch.setattr(L, "INTERNAL_ROOT", internal)
    monkeypatch.setattr(B, "STAGING", internal)
    monkeypatch.setattr(L, "MOUNT_PLIST", tmp_path / "mount.plist")
    monkeypatch.setattr(L, "MOUNT_RE", re.compile(r"^\S+ on (" + re.escape(str(x.vols)) + r"/[^/]+) \(([^)]*)\)$"))
    monkeypatch.setattr(L, "display_name", lambda loc: "" if loc == L.INTERNAL else loc.rsplit("/", 1)[-1])
    monkeypatch.setattr(L, "sh", x.sh)
    monkeypatch.setattr(L, "HOME", tmp_path)
    x.internal = internal
    return x


def loc_of(disk, sub=""):
    return str(disk) + (("/" + sub) if sub else "")


# ----------------------------------------------------------------- disks are read from the system


def test_volumes_come_from_the_system_and_hide_system_and_network_mounts(sysx):
    ssd = sysx.add_disk("SSD - Ext")
    other = sysx.add_disk("Seagate")
    sysx.add_disk("Recovery")
    sysx.mount_out = "\n".join(
        [
            f"/dev/disk4s3 on {ssd} (exfat, local, nodev, nosuid, noowners)",
            f"/dev/disk5s2 on {other} (apfs, local, journaled)",
            f"/dev/disk3s3 on {sysx.vols}/Recovery (apfs, local, journaled, nobrowse)",
            f"//u@nas on {sysx.vols}/Share (smbfs, nodev, nosuid, mounted by u)",
            "/dev/disk3s1 on / (apfs, local, journaled)",
        ]
    )
    sysx.diskutil = {str(ssd): {"Internal": False}, str(other): {"Internal": False}}
    vs = L.volumes(sysx.run)
    assert [v["name"] for v in vs] == ["Seagate", "SSD - Ext"], "only disks that are really mounted and visible; no hard-coded names"
    ssd_v = next(v for v in vs if v["name"] == "SSD - Ext")
    assert ssd_v["fs"] == "exfat" and ssd_v["weak_perms"] is True and ssd_v["kind"] == "external" and ssd_v["free"] > 0 and ssd_v["writable"] is True
    assert next(v for v in vs if v["name"] == "Seagate")["weak_perms"] is False


def test_volume_with_an_unsupported_name_is_listed_but_flagged(sysx):
    ok, bad = sysx.add_disk("Bagus"), sysx.add_disk("Disk (2)")
    sysx.mount_out = f"/dev/d1 on {ok} (apfs, local)\n/dev/d2 on {bad} (apfs, local)"
    sysx.diskutil = {str(ok): {"Internal": False}, str(bad): {"Internal": False}}
    vs = {v["name"]: v for v in L.volumes(sysx.run)}
    assert vs["Bagus"]["supported"] is True and vs["Disk (2)"]["supported"] is False, "set_location would refuse this name: the UI must not offer it"
    with pytest.raises(SystemExit):
        L.set_location(str(bad))


def test_loc_list_does_not_scan_disks(sysx, capsys, monkeypatch):
    d = sysx.add_disk("SSD - Ext")
    L.set_location(loc_of(d))
    monkeypatch.setattr(L, "scan_root", lambda loc: (_ for _ in ()).throw(AssertionError("loc list tidak boleh memindai disk")))
    L.cmd(types.SimpleNamespace(lact="list", loc=None, names=None))
    assert json.loads(capsys.readouterr().out)["active"] == str(d)


def test_internal_disk_is_labelled_and_unknown_defaults_to_external(sysx):
    a, b = sysx.add_disk("Dua"), sysx.add_disk("Tiga")
    sysx.mount_out = f"/dev/d1 on {a} (apfs, local)\n/dev/d2 on {b} (apfs, local)"
    sysx.diskutil = {str(a): {"Internal": True}}  # b: diskutil fails
    kinds = {v["name"]: v["kind"] for v in L.volumes(sysx.run)}
    assert kinds == {"Dua": "internal_disk", "Tiga": "external"}, "not sure = assume external (the more cautious warning)"


def test_volumes_reports_existing_backups_found_on_a_disk(sysx):
    d = sysx.add_disk("Lama")
    make_backup(d / L.SUBDIR, "20260101-020000")
    make_backup(d / L.SUBDIR, "20260102-020000")
    sysx.mount_out = f"/dev/d1 on {d} (apfs, local)"
    sysx.diskutil = {str(d): {"Internal": False}}
    assert L.volumes(sysx.run)[0]["found"] == 2


# ----------------------------------------------------------------- choosing a location


def test_set_external_location_writes_conf_creates_private_root_and_arms_the_mount_trigger(sysx):
    d = sysx.add_disk("SSD - Ext")
    bd.write_dest({"OFFSITE_DIR": loc_of(sysx.add_disk("Lama")), "AGE_RECIPIENT": ""})
    r = L.set_location(loc_of(d))
    assert r == {"active": str(d), "cleared_offsite": True}
    cfg = bd.read_dest()
    assert cfg["BACKUP_DIR"] == str(d) and cfg["OFFSITE_DIR"] == "", "one location: the old offsite copy should be turned off"
    root = d / L.SUBDIR
    assert root.is_dir() and (root.stat().st_mode & 0o777) == 0o700
    assert L.active() == str(d)
    boot = [c for c in sysx.calls if c[:2] == ["/bin/launchctl", "bootstrap"]]
    assert boot, "the 'when the disk is plugged in' agent must be installed for an external location"
    pl = plistlib.loads(L.MOUNT_PLIST.read_bytes())
    assert pl["StartOnMount"] is True and pl["EnvironmentVariables"]["BACKUP_ON_MOUNT"] == "1" and pl["ProgramArguments"][-1].endswith("scripts/backup.sh")


def test_set_internal_removes_backup_dir_and_the_mount_trigger(sysx):
    d = sysx.add_disk("SSD - Ext")
    L.set_location(loc_of(d))
    r = L.set_location(L.INTERNAL)
    assert r["active"] == L.INTERNAL and bd.read_dest()["BACKUP_DIR"] == "" and L.active() == L.INTERNAL
    assert not L.MOUNT_PLIST.exists()


def test_set_location_rejects_bad_targets(sysx, tmp_path):
    ok = sysx.add_disk("Ok")
    off = sysx.add_disk("Off", mounted=False)
    for bad in ("/tmp/x", "/Users/x", "/Volumes/../etc", "", "internal; rm -rf /", loc_of(off), str(ok / "tidak-ada")):
        with pytest.raises(SystemExit):
            L.set_location(bad)
    link = ok / "ln"
    link.symlink_to(tmp_path)
    with pytest.raises(SystemExit):
        L.set_location(str(link))
    ro = sysx.add_disk("RO")
    ro.chmod(0o500)
    try:
        with pytest.raises(SystemExit):
            L.set_location(str(ro))
    finally:
        ro.chmod(0o700)
    assert bd.read_dest()["BACKUP_DIR"] == "", "a refusal must not change the configuration"


def test_garbage_backup_dir_in_config_falls_back_to_internal(sysx):
    bd.write_dest({"BACKUP_DIR": "/etc/passwd"})
    assert L.active() == L.INTERNAL


# ----------------------------------------------------------------- catalog: disk unplugged, the list stays


def test_catalog_keeps_rows_of_an_ejected_disk_and_marks_them_unavailable(sysx):
    d = sysx.add_disk("SSD - Ext")
    L.set_location(loc_of(d))
    make_backup(d / L.SUBDIR, "20260105-020000")
    make_backup(sysx.internal, "20260101-020000")
    rows = {r["name"]: r for r in L.listing()}
    assert rows["20260105-020000"]["available"] and rows["20260101-020000"]["loc"] == L.INTERNAL
    hidden = d.parent / ".dicabut"
    d.rename(hidden)  # really unplugged: /Volumes/<disk> is gone along with its contents
    sysx.mounted.discard(str(d))
    rows = {r["name"]: r for r in L.listing()}
    assert rows["20260105-020000"]["available"] is False, "the row should stay, marked as not found"
    assert rows["20260101-020000"]["available"] is True
    assert json.loads(L.CATALOG.read_text())["items"], "the catalog on the internal disk must not become empty too"
    hidden.rename(d)  # plugged in again
    sysx.mounted.add(str(d))
    assert {r["name"]: r["available"] for r in L.listing()}["20260105-020000"] is True


def test_catalog_drops_rows_deleted_while_the_disk_is_mounted(sysx):
    d = sysx.add_disk("SSD - Ext")
    L.set_location(loc_of(d))
    make_backup(d / L.SUBDIR, "20260105-020000")
    assert len(L.listing()) == 1
    import shutil

    shutil.rmtree(d / L.SUBDIR / "20260105-020000")
    assert L.listing() == [], "the disk is mounted and the folder really does not exist: that is gone, not 'not found'"


def test_corrupt_catalog_is_rebuilt_not_fatal(sysx):
    L.CATALOG.write_text("{rusak")
    make_backup(sysx.internal, "20260101-020000")
    assert [r["name"] for r in L.listing()] == ["20260101-020000"]
    L.CATALOG.write_text(json.dumps({"items": [{"loc": "/etc", "name": "20260101-020000", "at": 1, "size": 1}, {"loc": "internal", "name": "../../x", "at": 1, "size": 1}]}))
    assert L.load_catalog()["items"] == [], "catalog entries with an invalid location/name should be dropped"


def test_catalog_file_is_private(sysx):
    L.refresh()
    assert (L.CATALOG.stat().st_mode & 0o777) == 0o600


def test_locations_lists_internal_mounted_disks_and_remembered_unmounted_ones(sysx):
    d = sysx.add_disk("SSD - Ext")
    sysx.mount_out = f"/dev/d1 on {d} (exfat, local)"
    sysx.diskutil = {str(d): {"Internal": False}}
    gone = sysx.add_disk("Dicabut", mounted=False)
    make_backup(gone / L.SUBDIR, "20260103-020000")
    L.save_catalog({"items": [{"loc": str(gone), "name": "20260103-020000", "at": 5, "size": 9, "files": []}]})
    rows = {r["id"]: r for r in L.locations(sysx.run)}
    assert rows[L.INTERNAL]["active"] and rows[L.INTERNAL]["mounted"] and rows[L.INTERNAL]["kind"] == "internal"
    assert rows[str(d)]["mounted"] and rows[str(d)]["fs"] == "exfat" and rows[str(d)]["weak_perms"] and not rows[str(d)]["active"]
    assert rows[str(gone)]["mounted"] is False and rows[str(gone)]["count"] == 1, "an unplugged location should stay in the list"


# ----------------------------------------------------------------- retention, deletion, archives across locations


def test_retention_only_touches_the_active_location(sysx):
    d = sysx.add_disk("SSD - Ext")
    L.set_location(loc_of(d))
    for n in ("20260101-020000", "20260102-020000", "20260103-020000"):
        make_backup(d / L.SUBDIR, n)
    make_backup(sysx.internal, "20251201-020000")  # old location: must not be pruned too
    assert B.bk_names() == ["20260103-020000", "20260102-020000", "20260101-020000"]
    assert [n for n, _ in B.bk_plan(1, 0)] == ["20260102-020000", "20260101-020000"]


def test_retention_does_nothing_while_the_active_disk_is_unplugged(sysx):
    d = sysx.add_disk("SSD - Ext")
    L.set_location(loc_of(d))
    make_backup(d / L.SUBDIR, "20260101-020000")
    sysx.mounted.discard(str(d))
    assert B.bk_names() == [] and B.bk_plan(1, 0) == [], "nothing may be pruned when the active location cannot be read"


def test_delete_works_across_locations_but_protects_the_newest_and_refuses_unplugged(sysx):
    d = sysx.add_disk("SSD - Ext")
    L.set_location(loc_of(d))
    make_backup(d / L.SUBDIR, "20260105-020000")
    old = make_backup(sysx.internal, "20260101-020000")
    gone = sysx.add_disk("Dicabut", mounted=False)
    make_backup(gone / L.SUBDIR, "20251201-020000")
    L.save_catalog({"items": [{"loc": str(gone), "name": "20251201-020000", "at": 1, "size": 1, "files": []}]})
    ns = lambda *n: types.SimpleNamespace(names=list(n), loc=None)  # noqa: E731
    with pytest.raises(SystemExit):
        B.bk_delete(ns("20260105-020000"))  # newest
    with pytest.raises(SystemExit):
        B.bk_delete(ns("20251201-020000"))  # disk not mounted
    assert (gone / L.SUBDIR / "20251201-020000").exists()
    B.bk_delete(ns("20260101-020000"))
    assert not old.exists()


def test_archive_lookup_finds_other_locations_and_explains_missing_disks(sysx):
    d = sysx.add_disk("SSD - Ext")
    L.set_location(loc_of(d))
    old = make_backup(sysx.internal, "20260101-020000", {"developer.tar.gz": b"x"})
    assert B.bk_archive("20260101-020000", "developer") == old / "developer.tar.gz"
    with pytest.raises(SystemExit):
        B.bk_archive("20260909-020000", "developer")


def test_find_prefers_the_active_location(sysx):
    d = sysx.add_disk("SSD - Ext")
    L.set_location(loc_of(d))
    make_backup(sysx.internal, "20260101-020000")
    new = make_backup(d / L.SUBDIR, "20260101-020000")
    assert L.find("20260101-020000") == (str(d), new)


# ----------------------------------------------------------------- move


def test_move_copies_verifies_then_removes_the_source(sysx):
    d = sysx.add_disk("SSD - Ext")
    src = make_backup(sysx.internal, "20260101-020000")
    L.set_location(loc_of(d))
    L.move(["20260101-020000"])
    dst = d / L.SUBDIR / "20260101-020000"
    assert dst.is_dir() and (dst / "a.txt").read_bytes() == b"isi-a" and not src.exists()
    assert not list((d / L.SUBDIR).glob(".moving-*"))
    assert {r["name"]: r["loc"] for r in L.listing()} == {"20260101-020000": str(d)}


def test_move_keeps_the_source_when_checksums_do_not_match(sysx):
    d = sysx.add_disk("SSD - Ext")
    src = make_backup(sysx.internal, "20260101-020000")
    (src / "a.txt").write_bytes(b"RUSAK")  # SHA256SUMS no longer matches
    L.set_location(loc_of(d))
    with pytest.raises(SystemExit):
        L.move(["20260101-020000"])
    assert src.exists() and not (d / L.SUBDIR / "20260101-020000").exists() and not list((d / L.SUBDIR).glob(".moving-*"))


def test_move_refuses_bad_requests(sysx, monkeypatch):
    d = sysx.add_disk("SSD - Ext")
    src = make_backup(sysx.internal, "20260101-020000")
    with pytest.raises(SystemExit):
        L.move(["20260101-020000"])  # already at the active location (internal)
    L.set_location(loc_of(d))
    for bad in ([], ["../../x"], ["20269999-000000"], [f"20260101-0200{i:02d}" for i in range(11)]):
        with pytest.raises(SystemExit):
            L.move(bad)
    monkeypatch.setattr(L.shutil, "disk_usage", lambda p: types.SimpleNamespace(total=100, used=99, free=1))
    with pytest.raises(SystemExit):
        L.move(["20260101-020000"])
    assert src.exists()
    sysx.mounted.discard(str(d))
    with pytest.raises(SystemExit):
        L.move(["20260101-020000"])


def test_move_refuses_when_already_present_at_destination(sysx):
    d = sysx.add_disk("SSD - Ext")
    make_backup(sysx.internal, "20260101-020000")
    L.set_location(loc_of(d))
    make_backup(d / L.SUBDIR, "20260101-020000")
    with pytest.raises(SystemExit):
        L.move(["20260101-020000"])


# ----------------------------------------------------------------- CLI


def test_backup_list_reports_locations_active_and_availability(sysx, capsys):
    d = sysx.add_disk("SSD - Ext")
    L.set_location(loc_of(d))
    make_backup(sysx.internal, "20260101-020000")
    B.backup(types.SimpleNamespace(act="list"))
    out = json.loads(capsys.readouterr().out)
    assert out["active"] == str(d)
    assert {r["name"]: r["available"] for r in out["backups"]} == {"20260101-020000": True}
    assert {x["id"] for x in out["locations"]} >= {L.INTERNAL, str(d)}
    assert "offsite_info" in out, "the old fields should stay so that old clients do not break"


def test_cli_set_reports_the_offsite_switch_off(sysx, capsys):
    d = sysx.add_disk("SSD - Ext")
    bd.write_dest({"OFFSITE_DIR": str(sysx.add_disk("Lama"))})
    L.cmd(types.SimpleNamespace(lact="set", loc=str(d), names=None))
    assert "offsite lama dimatikan" in capsys.readouterr().out


def test_valid_loc_rejects_parent_traversal_inside_a_volume(sysx):
    disk = sysx.add_disk("Ok")
    assert L.valid_loc(str(disk)) and L.valid_loc(L.INTERNAL)
    for bad in (f"{disk}/..", f"{disk}/a/../b", f"{sysx.vols}/..", "internal/x", "Internal"):
        assert not L.valid_loc(bad), bad


def test_set_location_proves_the_root_is_writable_not_just_creatable(sysx):
    d = sysx.add_disk("SSD - Ext")
    root = d / L.SUBDIR
    root.mkdir()
    root.chmod(0o500)  # the folder exists but is not writable: mkdir(exist_ok) passes, the write test must refuse it
    try:
        with pytest.raises(SystemExit):
            L.set_location(str(d))
    finally:
        root.chmod(0o700)
    assert bd.read_dest()["BACKUP_DIR"] == ""


def test_set_location_rejects_a_symlinked_root(sysx, tmp_path):
    d = sysx.add_disk("SSD - Ext")
    target = tmp_path / "di-tempat-lain"
    target.mkdir()
    (d / L.SUBDIR).symlink_to(target)
    with pytest.raises(SystemExit):
        L.set_location(str(d))
    assert not list(target.iterdir()), "it must not write through a symlink"


# ----------------------------------------------------------------- forget a location


def test_forget_removes_an_unplugged_location_from_the_catalog_only(sysx):
    gone = sysx.add_disk("Dicabut", mounted=False)
    folder = make_backup(gone / L.SUBDIR, "20260103-020000")
    make_backup(sysx.internal, "20260101-020000")
    L.save_catalog({"items": [{"loc": str(gone), "name": "20260103-020000", "at": 5, "size": 9, "files": []}, {"loc": L.INTERNAL, "name": "20260101-020000", "at": 1, "size": 1, "files": []}]})
    assert L.forget(str(gone)) == 1
    assert [i["loc"] for i in L.load_catalog()["items"]] == [L.INTERNAL]
    assert folder.exists(), "the contents of the disk must not be touched"
    assert str(gone) not in {r["id"] for r in L.locations(sysx.run)}


def test_forget_refuses_internal_active_mounted_unknown_and_bad_input(sysx):
    d = sysx.add_disk("SSD - Ext")
    make_backup(d / L.SUBDIR, "20260105-020000")
    L.set_location(str(d))
    L.refresh()
    for bad in (L.INTERNAL, str(d), "/etc", "", f"{sysx.vols}/../x", str(sysx.vols / "tidak-ada")):
        with pytest.raises(SystemExit):
            L.forget(bad)
    L.set_location(L.INTERNAL)
    with pytest.raises(SystemExit):
        L.forget(str(d))  # terpasang
    assert any(i["loc"] == str(d) for i in L.load_catalog()["items"])


def test_cli_forget_prints_result(sysx, capsys):
    gone = sysx.add_disk("Dicabut", mounted=False)
    L.save_catalog({"items": [{"loc": str(gone), "name": "20260103-020000", "at": 5, "size": 9, "files": []}]})
    L.cmd(types.SimpleNamespace(lact="forget", loc=str(gone), names=None))
    assert "1 backup dilupakan" in capsys.readouterr().out and L.load_catalog()["items"] == []


# ----------------------------------------------------------------- browser for archive contents


def make_tar(path, members):
    """members: {name: bytes | None}; None = folder. Names are used exactly as given ('(main)', '[id]', '._x' are allowed)."""
    with tarfile.open(path, "w:gz") as tf:
        for nm, data in members.items():
            ti = tarfile.TarInfo(nm)
            ti.mtime = 1_700_000_000
            if data is None:
                ti.type = tarfile.DIRTYPE
                ti.mode = 0o755
                tf.addfile(ti)
            else:
                ti.size = len(data)
                tf.addfile(ti, __import__("io").BytesIO(data))


TREE = {
    "MacPanel": None,
    "MacPanel/wwwroot": None,
    "MacPanel/wwwroot/app": None,
    "MacPanel/wwwroot/app/(main)": None,
    "MacPanel/wwwroot/app/(main)/[id]": None,
    "MacPanel/wwwroot/app/(main)/[id]/page.tsx": b"x" * 100,
    "MacPanel/wwwroot/app/(main)/other.tsx": b"y" * 40,
    "MacPanel/wwwroot/app/index.php": b"z" * 7,
    "MacPanel/wwwroot/app/._index.php": b"junk",
    "MacPanel/CHANGELOG.md": b"c" * 5,
    "MacPanel/docs": None,
}


@pytest.fixture
def arc(sysx, monkeypatch, tmp_path):
    monkeypatch.setattr(X, "INDEX_DIR", tmp_path / "idx")
    monkeypatch.setattr(B, "RESTORE_DIR", tmp_path / "restore")
    d = make_backup(sysx.internal, "20260102-020000", {"x.txt": b"1"})
    make_tar(d / "developer.tar.gz", TREE)
    return d


def ls(prefix="", name="20260102-020000", part="developer", capsys=None):
    B.bk_ls(types.SimpleNamespace(name=name, part=part, prefix=prefix))
    return json.loads(capsys.readouterr().out)


def test_ls_lists_folders_first_with_recursive_sizes_and_hides_appledouble(arc, capsys):
    r = ls("MacPanel/wwwroot/app", capsys=capsys)
    assert [(e["name"], e["dir"], e["size"]) for e in r["entries"]] == [("(main)", True, 140), ("index.php", False, 7)]  # ._index.php is hidden from the list
    root = ls("MacPanel", capsys=capsys)
    assert [e["name"] for e in root["entries"]] == ["docs", "wwwroot", "CHANGELOG.md"]
    assert {e["name"]: e["size"] for e in root["entries"]}["wwwroot"] == 151, "folder size = everything that is extracted, including hidden metadata"
    assert all(e["mtime"] == 1_700_000_000 for e in r["entries"])


def test_ls_reports_where_the_archive_lives(arc, capsys, sysx):
    a = ls("", capsys=capsys)["archive"]
    assert a["loc"] == L.INTERNAL and a["disk"] == "" and a["file"] == "developer.tar.gz"
    assert a["path"].startswith("~/") and a["path"].endswith("/20260102-020000/developer.tar.gz"), "the path should be shortened to ~, without the user name"
    assert a["files"] == 5 and a["bytes"] == 100 + 40 + 7 + 4 + 5, "the number of files and bytes must be real, not an estimate"
    d = sysx.add_disk("SSD - Ext")
    L.set_location(loc_of(d))
    dd = make_backup(d / L.SUBDIR, "20260103-020000", {"x.txt": b"1"})
    make_tar(dd / "developer.tar.gz", TREE)
    b = ls("", name="20260103-020000", capsys=capsys)["archive"]
    assert b["loc"] == str(d) and b["disk"] == "SSD - Ext" and b["path"].endswith(f"Volumes/SSD - Ext/{L.SUBDIR}/20260103-020000/developer.tar.gz")


def test_ls_unknown_folder_is_reported_not_faked(arc, capsys):
    r = ls("MacPanel/tidak-ada", capsys=capsys)
    assert r["missing"] is True and r["entries"] == []
    assert ls("MacPanel/docs", capsys=capsys)["missing"] is False, "an empty folder is there, it is not missing"


def test_ls_uses_the_cached_index_and_rebuilds_when_the_archive_changes(arc, capsys, monkeypatch):
    ls("", capsys=capsys)
    files = sorted(p.name for p in X.INDEX_DIR.glob("*.json.gz"))
    assert len(files) == 1 and oct(X.INDEX_DIR.stat().st_mode & 0o777) == "0o700" and oct((X.INDEX_DIR / files[0]).stat().st_mode & 0o777) == "0o600"
    real_build = X.build
    monkeypatch.setattr(X, "build", lambda f: (_ for _ in ()).throw(AssertionError("indeks harus dipakai ulang, bukan membaca arsip lagi")))
    assert ls("MacPanel/wwwroot", capsys=capsys)["entries"]
    monkeypatch.setattr(X, "build", real_build)
    make_tar(arc / "developer.tar.gz", {**TREE, "MacPanel/baru.txt": b"n"})
    os.utime(arc / "developer.tar.gz", (1_800_000_000, 1_800_000_000))
    assert "baru.txt" in [e["name"] for e in ls("MacPanel", capsys=capsys)["entries"]]
    assert len(list(X.INDEX_DIR.glob("*.json.gz"))) == 1, "the old index of a changed archive should be thrown away"


def test_corrupt_index_is_rebuilt(arc, capsys):
    ls("", capsys=capsys)
    (p,) = X.INDEX_DIR.glob("*.json.gz")
    p.write_bytes(b"bukan gzip")
    assert ls("MacPanel", capsys=capsys)["entries"]


def test_ls_rejects_bad_prefix_and_unavailable_archive(arc, capsys, sysx):
    for bad in ("../x", "a/../b", "a\x00b"):
        with pytest.raises(SystemExit):
            ls(bad, capsys=capsys)
    with pytest.raises(SystemExit):
        ls("", name="20250101-000000", capsys=capsys)
    with pytest.raises(SystemExit):
        ls("", name="../etc", capsys=capsys)


def extract(path, capsys, name="20260102-020000", part="developer"):
    B.bk_extract(types.SimpleNamespace(name=name, part=part, path=path))
    return capsys.readouterr().out


def test_extract_matches_names_literally_including_brackets_and_parentheses(arc, capsys, tmp_path):
    out = extract("MacPanel/wwwroot/app/(main)/[id]", capsys)
    (dest,) = (tmp_path / "restore").iterdir()
    got = sorted(str(p.relative_to(dest)) for p in dest.rglob("*") if p.is_file())
    assert got == ["MacPanel/wwwroot/app/(main)/[id]/page.tsx"], "only that folder; its siblings (other.tsx, index.php) must not come along"
    assert (dest / "MacPanel/wwwroot/app/(main)/[id]/page.tsx").read_bytes() == b"x" * 100
    assert "2 entri diekstrak" in out and str(dest) in out
    assert oct(dest.stat().st_mode & 0o777) == "0o700"


def test_extract_does_not_expand_glob_characters(arc, capsys, tmp_path):
    for pat in ("*", "MacPanel/*", "MacPanel/wwwroot/app/(main)/[i?]", "MacPanel/wwwroot/app/(main)/["):
        with pytest.raises(SystemExit):
            extract(pat, capsys)
    assert list((tmp_path / "restore").iterdir()) == [], "the destination folder must not be left behind"


def test_extract_prefix_match_does_not_leak_into_sibling_names(arc, capsys, tmp_path):
    extract("MacPanel/wwwroot/app/index.php", capsys)
    (dest,) = (tmp_path / "restore").iterdir()
    assert [p.name for p in dest.rglob("*") if p.is_file()] == ["index.php"], "'index.php' must not bring '._index.php' along"


def test_extract_blocks_archive_members_that_escape_the_destination(sysx, capsys, tmp_path, monkeypatch):
    monkeypatch.setattr(X, "INDEX_DIR", tmp_path / "idx")
    monkeypatch.setattr(B, "RESTORE_DIR", tmp_path / "restore")
    d = make_backup(sysx.internal, "20260104-020000", {"x.txt": b"1"})
    make_tar(d / "developer.tar.gz", {"ok": None, "ok/../../evil.txt": b"pwn", "ok/fine.txt": b"f"})
    with pytest.raises(SystemExit):
        extract("ok", capsys, name="20260104-020000")
    assert not (tmp_path / "evil.txt").exists() and not list(tmp_path.rglob("evil.txt"))
    assert list((tmp_path / "restore").iterdir()) == [], "on failure the destination folder should be cleaned up"


def test_extract_of_a_laravel_site_keeps_everything(sysx, capsys, tmp_path, monkeypatch):
    """`php artisan storage:link` creates an ABSOLUTE link, so nearly every Laravel site has one. That single link used to make the whole extraction fail. The
    same happened with hard links to files outside the chosen folder (a local `git clone`) and with a fifo."""
    monkeypatch.setattr(X, "INDEX_DIR", tmp_path / "idx")
    monkeypatch.setattr(B, "RESTORE_DIR", tmp_path / "restore")
    d = make_backup(sysx.internal, "20260104-020000", {"x.txt": b"1"})
    w = "MacPanel/wwwroot"
    with tarfile.open(d / "developer.tar.gz", "w:gz") as tf:

        def add(name, data=None, kind=None, link="", mode=0o644):
            ti = tarfile.TarInfo(name)
            ti.mtime, ti.mode, ti.linkname, ti.size = 1_700_000_000, mode, link, len(data or b"")
            ti.type = kind or (tarfile.REGTYPE if data is not None else tarfile.DIRTYPE)
            tf.addfile(ti, __import__("io").BytesIO(data or b""))

        add("MacPanel", mode=0o755)
        add(f"{w}/lain/obj", b"objek git", mode=0o444)
        add(f"{w}/toko/artisan", b"#!php", mode=0o755)
        add(f"{w}/toko/public/storage", kind=tarfile.SYMTYPE, link="/srv/lama/MacPanel/wwwroot/toko/storage/app/public")
        add(f"{w}/toko/public/luar", kind=tarfile.SYMTYPE, link="/etc")
        add(f"{w}/toko/public/luar/tembus.txt", b"pwn")
        add(f"{w}/toko/public/naik", kind=tarfile.SYMTYPE, link="../../../../../..")
        add(f"{w}/toko/obj", kind=tarfile.LNKTYPE, link=f"{w}/lain/obj")
        add(f"{w}/toko/pipa", kind=tarfile.FIFOTYPE)
        add(f"{w}/toko/storage/app/public/foto.jpg", b"foto")
        add(f"{w}/toko/.env", b"APP_KEY=x")
    out = extract(f"{w}/toko", capsys, name="20260104-020000")
    (dest,) = (tmp_path / "restore").iterdir()
    site = dest / w / "toko"
    assert (site / ".env").read_bytes() == b"APP_KEY=x" and (site / "public/storage/foto.jpg").read_bytes() == b"foto"
    assert not os.path.isabs(os.readlink(site / "public/storage")), "the link must point to the extracted files, not to the running site"
    assert (site / "obj").read_bytes() == b"objek git" and os.access(site / "artisan", os.X_OK)
    assert not os.path.lexists(site / "public/naik") and not os.path.lexists(site / "pipa")
    assert (site / "public/luar/tembus.txt").read_bytes() == b"pwn" and not (site / "public/luar").is_symlink(), "it must not write through a link"
    assert "public/naik" in out and "tidak ikut" in out, "what was skipped must be named"
    assert not (dest / w / "lain").exists()


def test_extract_of_a_damaged_archive_says_so_and_cleans_up(sysx, capsys, tmp_path, monkeypatch):
    monkeypatch.setattr(X, "INDEX_DIR", tmp_path / "idx")
    monkeypatch.setattr(B, "RESTORE_DIR", tmp_path / "restore")
    d = make_backup(sysx.internal, "20260104-020000", {"x.txt": b"1"})
    make_tar(d / "developer.tar.gz", {"MacPanel": None, "MacPanel/a": os.urandom(400_000), "MacPanel/b": b"b"})
    whole = (d / "developer.tar.gz").read_bytes()
    (d / "developer.tar.gz").write_bytes(whole[: len(whole) // 2])
    with pytest.raises(SystemExit):
        extract("MacPanel", capsys, name="20260104-020000")
    assert list((tmp_path / "restore").iterdir()) == []


def test_extract_rejects_unsafe_paths(arc, capsys):
    for bad in ("", "..", "a/../b", "a\x00b", "a\nb"):
        with pytest.raises(SystemExit):
            extract(bad, capsys)


def test_deleting_a_backup_drops_its_index(sysx, arc, capsys, monkeypatch):
    make_backup(sysx.internal, "20260105-020000", {"x.txt": b"1"})
    make_tar(sysx.internal / "20260105-020000" / "developer.tar.gz", TREE)
    ls("", name="20260105-020000", capsys=capsys)
    ls("", capsys=capsys)
    assert len(list(X.INDEX_DIR.glob("*.json.gz"))) == 2
    B.bk_remove("20260105-020000")
    assert [p.name.split("-developer")[0] for p in X.INDEX_DIR.glob("*.json.gz")] == ["20260102-020000"]


def test_listing_and_locations_say_which_folder_holds_what(sysx):
    d = sysx.add_disk("SSD - Ext")
    sysx.mount_out = f"/dev/d1 on {d} (apfs, local)"
    sysx.diskutil = {str(d): {"Internal": False}}
    make_backup(sysx.internal, "20260101-020000")
    make_backup(d / L.SUBDIR, "20260102-020000")
    rows = {r["name"]: r for r in L.listing()}
    assert rows["20260101-020000"]["path"].endswith("/backup/staging/20260101-020000") and rows["20260101-020000"]["path"].startswith("~/")
    L.set_location(str(d))
    rows = {r["name"]: r for r in L.listing()}
    assert rows["20260102-020000"]["path"].endswith(f"Volumes/SSD - Ext/{L.SUBDIR}/20260102-020000")
    locs = {r["id"]: r for r in L.locations(sysx.run)}
    assert locs[L.INTERNAL]["path"].endswith("/backup/staging") and locs[str(d)]["path"].endswith(f"Volumes/SSD - Ext/{L.SUBDIR}")


def test_archives_written_with_dot_slash_prefix_are_listed_and_extracted(sysx, capsys, tmp_path, monkeypatch):
    monkeypatch.setattr(X, "INDEX_DIR", tmp_path / "idx")
    monkeypatch.setattr(B, "RESTORE_DIR", tmp_path / "restore")
    d = make_backup(sysx.internal, "20260106-020000", {"x.txt": b"1"})
    make_tar(d / "dotfiles.tar.gz", {"./": None, "./.zshrc": b"export A=1", "./.config": None, "./.config/app.toml": b"k=1"})
    r = ls("", name="20260106-020000", part="dotfiles", capsys=capsys)
    assert [(e["name"], e["dir"]) for e in r["entries"]] == [(".config", True), (".zshrc", False)], "a leading './' must not make the root folder look empty"
    assert ls(".config", name="20260106-020000", part="dotfiles", capsys=capsys)["entries"][0]["name"] == "app.toml"
    extract(".config/app.toml", capsys, name="20260106-020000", part="dotfiles")
    (dest,) = (tmp_path / "restore").iterdir()
    assert (dest / ".config/app.toml").read_bytes() == b"k=1"


def test_index_key_changes_with_size_and_mtime(tmp_path):
    f = tmp_path / "20260101-020000" / "developer.tar.gz"
    f.parent.mkdir()
    f.write_bytes(b"abc")
    os.utime(f, ns=(1_000_000_000, 1_000_000_000))
    k1 = X._key(f)
    os.utime(f, ns=(2_000_000_000, 2_000_000_000))
    assert X._key(f) != k1, "an archive rewritten at the same size must be indexed again"
    f.write_bytes(b"abcd")
    assert X._key(f) not in (k1,)


def test_path_rules_match_the_go_validator():
    ok = ["MacPanel", "a/(main)/[id]", "docs/100%/a b.txt", "caf\u00e9/\u65e5\u672c", "a/._b", "x.y-z_1", "a#b", "a=b,c", "a~b", "a'b"]
    bad = ["", "-x", "a/../b", "..", "a;b", "a$b", "a`b", "a|b", "a<b", "a>b", "a\\b", 'a"b', "a*b", "a?b", "a\x00b", "a\nb", "a" * 301]
    assert [B.path_ok(p) for p in ok] == [True] * len(ok)
    assert [B.path_ok(p) for p in bad] == [False] * len(bad)


def test_ls_marks_entries_whose_names_cannot_be_extracted(sysx, capsys, tmp_path, monkeypatch):
    monkeypatch.setattr(X, "INDEX_DIR", tmp_path / "idx")
    monkeypatch.setattr(B, "RESTORE_DIR", tmp_path / "restore")
    d = make_backup(sysx.internal, "20260107-020000", {"x.txt": b"1"})
    make_tar(d / "developer.tar.gz", {"top": None, "top/ok.txt": b"1", "top/a;b": b"2", "top/-lead": b"3", "top/q*": b"4", "top/(p)": b"5"})
    r = ls("top", name="20260107-020000", capsys=capsys)
    assert {e["name"]: e["ok"] for e in r["entries"]} == {"(p)": True, "-lead": True, "a;b": False, "ok.txt": True, "q*": False}, (
        "'-lead' is valid inside a folder; only a leading '-' on the full PATH is forbidden"
    )
    with pytest.raises(SystemExit):
        extract("top/a;b", capsys, name="20260107-020000")
    with pytest.raises(SystemExit):
        extract("top/q*", capsys, name="20260107-020000")
