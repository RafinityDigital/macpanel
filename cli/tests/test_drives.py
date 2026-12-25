"""Connected external disks: list (mounted or not), mount, unmount, eject. diskutil and lsof are always fake here."""

import argparse
import os
import plistlib
import subprocess

import pytest
from labcli import dockerloc
from labcli import drives as D
from test_backup_schedule import running_backup

DU = D.DISKUTIL

# Real shape of `diskutil list -plist external physical` (the disk names are only test data, they are not hardcoded in the code):
# disk4 = USB SSD: EFI + Microsoft Reserved + APFS physical store (container disk5 -> disk5s1)
# disk6 = USB HDD, ExFAT, one partition; disk8 = flash drive without a partition table.
LIST = {
    "AllDisksAndPartitions": [
        {
            "DeviceIdentifier": "disk4",
            "Content": "GUID_partition_scheme",
            "Size": 240057409536,
            "Partitions": [
                {"DeviceIdentifier": "disk4s1", "Content": "EFI", "VolumeName": "NO NAME", "Size": 104857600},
                {"DeviceIdentifier": "disk4s2", "Content": "Microsoft Reserved", "Size": 16777216},
                {"DeviceIdentifier": "disk4s3", "Content": "Apple_APFS", "Size": 239934705664},
            ],
        },
        {
            "DeviceIdentifier": "disk6",
            "Content": "GUID_partition_scheme",
            "Size": 500107862016,
            "Partitions": [{"DeviceIdentifier": "disk6s1", "Content": "Microsoft Basic Data", "VolumeName": "HDD - RA", "Size": 500105740288}],
        },
        {"DeviceIdentifier": "disk8", "Content": "DOS_FAT_32", "VolumeName": "STICK", "Size": 8000000000},
    ]
}
APFS = {
    "Containers": [
        {
            "ContainerReference": "disk5",
            "Volumes": [
                {"DeviceIdentifier": "disk5s1", "Name": "SSD - Ext", "Roles": [], "Locked": False},
                {"DeviceIdentifier": "disk5s2", "Name": "Preboot", "Roles": ["Preboot"], "Locked": False},
                {"DeviceIdentifier": "disk5s3", "Name": "Rahasia", "Roles": [], "Locked": True},
            ],
        }
    ]
}


def mounted_info(mp):
    return {"MountPoint": mp} if mp else {}


def make_info(ssd_mp="/Volumes/SSD - Ext", hdd_mp=""):
    return {
        "disk4": {"MediaName": "SA400", "TotalSize": 240057409536, "BusProtocol": "USB", "Ejectable": True, "Internal": False},
        "disk4s3": {"APFSContainerReference": "disk5", "Internal": False},
        "disk5s1": {"VolumeName": "SSD - Ext", "FilesystemType": "apfs", "FilesystemUserVisibleName": "APFS", "TotalSize": 239934705664, "Internal": False, **mounted_info(ssd_mp)},
        "disk5s3": {"VolumeName": "Rahasia", "FilesystemType": "apfs", "FilesystemUserVisibleName": "APFS", "Internal": False},
        "disk6": {"MediaName": "HDD", "Ejectable": True, "Internal": False},
        "disk6s1": {"VolumeName": "HDD - RA", "FilesystemType": "exfat", "FilesystemUserVisibleName": "ExFAT", "TotalSize": 500089094144, "Internal": False, **mounted_info(hdd_mp)},
        "disk8": {"MediaName": "Stick", "VolumeName": "STICK", "FilesystemType": "msdos", "FilesystemUserVisibleName": "MS-DOS (FAT32)", "Ejectable": True, "Internal": False},
    }


class Fake:
    def __init__(self, info=None, lsof=None, rc=None):
        self.info = make_info() if info is None else info
        self.lsof = lsof or {}
        self.rc = rc or {}
        self.calls = []

    def __call__(self, argv, timeout=30):
        self.calls.append(list(argv))
        ok = lambda out=b"": subprocess.CompletedProcess(argv, 0, out, b"")  # noqa: E731
        if argv[:2] == [DU, "list"]:
            return ok(plistlib.dumps(LIST))
        if argv[:3] == [DU, "apfs", "list"]:
            return ok(plistlib.dumps(APFS))
        if argv[:3] == [DU, "info", "-plist"]:
            d = self.info.get(argv[3])
            return ok(plistlib.dumps(d)) if d is not None else subprocess.CompletedProcess(argv, 1, b"", b"")
        if argv[0] == D.LSOF:
            out = self.lsof.get(argv[-1], "")
            return subprocess.CompletedProcess(argv, 0 if out else 1, out.encode(), b"")
        code = self.rc.get(argv[1], 0)
        return subprocess.CompletedProcess(argv, code, b"done" if code == 0 else b"", b"" if code == 0 else b"Unmount was dissented by PID 77")

    def actions(self):
        return [c for c in self.calls if c[0] == DU and c[1] in ("mount", "unmount", "unmountDisk", "eject")]


@pytest.fixture
def fake(monkeypatch):
    f = Fake()
    monkeypatch.setattr(D, "_run", f)
    monkeypatch.setattr(D, "_backup_dirs", lambda: [])
    monkeypatch.setattr(D, "_docker_running", lambda: False)
    monkeypatch.setattr(D, "backup_running", lambda lock=None: False)
    return f


def vols(disks):
    return {v["id"]: v for d in disks for v in d["volumes"]}


def test_layout_apfs_container_volume_not_physical_store(fake):
    disks = D.layout()
    assert [d["id"] for d in disks] == ["disk4", "disk6", "disk8"]
    v = vols(disks)
    # disk4s3 is a physical store; what gets mounted is the container volume disk5s1, and its physical disk is still disk4
    assert "disk4s3" not in v and v["disk5s1"]["disk"] == "disk4"
    assert v["disk5s1"]["mounted"] and v["disk5s1"]["mount"] == "/Volumes/SSD - Ext" and v["disk5s1"]["fs"] == "APFS"


def test_layout_skips_efi_reserved_and_system_roles(fake):
    v = vols(D.layout())
    assert not {"disk4s1", "disk4s2", "disk5s2"} & set(v)


def test_layout_reports_unmounted_exfat_with_name_size_fs(fake):
    hdd = vols(D.layout())["disk6s1"]
    assert hdd == {
        "id": "disk6s1",
        "disk": "disk6",
        "name": "HDD - RA",
        "size": 500089094144,
        "fs": "ExFAT",
        "fs_type": "exfat",
        "mounted": False,
        "mount": "",
        "locked": False,
        "mountable": True,
    }


def test_layout_whole_disk_without_partition_table(fake):
    st = vols(D.layout())["disk8"]
    assert st["disk"] == "disk8" and st["name"] == "STICK" and not st["mounted"]


def test_layout_marks_locked_apfs(fake):
    assert vols(D.layout())["disk5s3"]["locked"] is True


def test_layout_never_includes_internal(fake):
    fake.info["disk6s1"]["Internal"] = True
    fake.info["disk4"]["Internal"] = True
    v = vols(D.layout())
    assert "disk6s1" not in v and "disk5s1" not in v


def test_layout_says_so_when_diskutil_fails(monkeypatch, capsys):
    """An empty list means "no disks"; a failed read must show as an error."""
    monkeypatch.setattr(D, "_run", lambda argv, timeout=30: subprocess.CompletedProcess(argv, 1, b"", b""))
    with pytest.raises(SystemExit):
        D.layout()
    assert "tidak terbaca" in capsys.readouterr().err


@pytest.mark.parametrize("bad", ["disk3s5", "disk99s1", "disk4s3", "disk4s1"])
def test_resolve_rejects_volume_not_on_external_list(fake, bad, capsys):
    with pytest.raises(SystemExit):
        D.resolve(bad)
    assert "bukan volume di disk eksternal" in capsys.readouterr().err


@pytest.mark.parametrize("bad", ["/dev/disk5s1", "disk5s1;rm", "-force", "disk", "disk5s1s1", ""])
def test_id_validation_rejects_anything_but_disk_ids(bad):
    with pytest.raises(argparse.ArgumentTypeError):
        D.drive_id(bad)
    with pytest.raises(SystemExit):
        D.resolve(bad)


def test_cli_parser_wires_drive_commands():
    from labcli.cli import build_parser

    a = build_parser().parse_args(["sys", "drive", "eject", "disk5s1", "--force", "--dry-run"])
    assert (a.act, a.dact, a.id, a.force, a.dry_run) == ("drive", "eject", "disk5s1", True, True)
    with pytest.raises(SystemExit):
        build_parser().parse_args(["sys", "drive", "mount", "/Volumes/X"])


def test_mount_unmounted_volume(fake, capsys):
    assert D.mount("disk6s1") == 0
    assert fake.actions() == [[DU, "mount", "disk6s1"]]
    assert "terpasang" in capsys.readouterr().out


def test_mount_dry_run_runs_nothing(fake, capsys):
    D.mount("disk6s1", dry=True)
    assert fake.actions() == [] and "diskutil mount disk6s1" in capsys.readouterr().out


def test_mount_already_mounted_is_noop(fake):
    assert D.mount("disk5s1") == 0 and fake.actions() == []


def test_mount_locked_refused(fake, capsys):
    with pytest.raises(SystemExit):
        D.mount("disk5s3")
    assert "terkunci" in capsys.readouterr().err and fake.actions() == []


def test_mount_failure_exits_nonzero(fake, capsys):
    fake.rc["mount"] = 1
    with pytest.raises(SystemExit):
        D.mount("disk6s1")
    assert "diskutil gagal" in capsys.readouterr().err


def test_unmount_free_volume(fake):
    assert D.unmount("disk5s1") == 0
    assert fake.actions() == [[DU, "unmount", "disk5s1"]]


def test_unmount_not_mounted_is_noop(fake):
    D.unmount("disk6s1")
    assert fake.actions() == []


def test_eject_targets_physical_disk_not_container(fake, capsys):
    D.eject("disk5s1")
    assert fake.actions() == [[DU, "eject", "disk4"]]
    assert "colok ulang" in capsys.readouterr().out


def docker_on(tmp_path, mount):
    link = dockerloc.LINK
    link.parent.mkdir(parents=True, exist_ok=True)
    target = tmp_path / "ext"
    target.mkdir(exist_ok=True)
    os.symlink(f"{mount}/colima/_disks/colima", link)


def test_unmount_refused_while_docker_runs_on_that_disk(fake, monkeypatch, tmp_path, capsys):
    docker_on(tmp_path, "/Volumes/SSD - Ext")
    monkeypatch.setattr(D, "_docker_running", lambda: True)
    for fn in (D.unmount, D.eject):
        with pytest.raises(SystemExit):
            fn("disk5s1", force=True)  # Docker cannot be forced
        assert "Docker (Colima) sedang berjalan" in capsys.readouterr().err
    assert fake.actions() == []


def test_docker_vm_process_holding_disk_blocks_even_if_socket_down(fake, tmp_path, capsys):
    docker_on(tmp_path, "/Volumes/SSD - Ext")
    fake.lsof["/Volumes/SSD - Ext"] = "p321\nclimactl\n"
    with pytest.raises(SystemExit):
        D.unmount("disk5s1", force=True)
    assert "Docker" in capsys.readouterr().err and fake.actions() == []


def test_docker_data_on_disk_but_stopped_only_warns(fake, tmp_path, capsys):
    docker_on(tmp_path, "/Volumes/SSD - Ext")
    D.unmount("disk5s1")
    assert fake.actions() == [[DU, "unmount", "disk5s1"]]
    assert "Docker tidak bisa dinyalakan" in capsys.readouterr().out


def test_docker_on_other_disk_does_not_block(fake, monkeypatch, tmp_path):
    docker_on(tmp_path, "/Volumes/SSD - Ext2")  # same prefix, another disk
    monkeypatch.setattr(D, "_docker_running", lambda: True)
    D.unmount("disk5s1")
    assert fake.actions() == [[DU, "unmount", "disk5s1"]]


def test_backup_running_to_that_disk_blocks(fake, monkeypatch, capsys):
    monkeypatch.setattr(D, "_backup_dirs", lambda: ["/Volumes/SSD - Ext/backup"])
    monkeypatch.setattr(D, "backup_running", lambda lock=None: True)
    with pytest.raises(SystemExit):
        D.eject("disk5s1", force=True)
    assert "Backup sedang berjalan" in capsys.readouterr().err and fake.actions() == []


def test_backup_destination_idle_only_warns(fake, monkeypatch, capsys):
    monkeypatch.setattr(D, "_backup_dirs", lambda: ["/Volumes/SSD - Ext"])
    D.unmount("disk5s1")
    assert fake.actions() and "tujuan backup" in capsys.readouterr().out


def test_open_files_refuse_without_force_and_name_processes(fake, capsys):
    fake.lsof["/Volumes/SSD - Ext"] = "p10\ncPreview\np11\ncTerminal\np12\ncPreview\n"
    with pytest.raises(SystemExit):
        D.unmount("disk5s1")
    err = capsys.readouterr().err
    assert "Preview, Terminal" in err and fake.actions() == []


def test_open_files_with_force_uses_force(fake):
    fake.lsof["/Volumes/SSD - Ext"] = "p10\ncPreview\n"
    D.unmount("disk5s1", force=True)
    D.eject("disk5s1", force=True)
    assert fake.actions() == [[DU, "unmount", "force", "disk5s1"], [DU, "unmountDisk", "force", "disk4"], [DU, "eject", "disk4"]]


def test_eject_checks_every_mounted_volume_of_physical_disk(fake, monkeypatch):
    seen = []
    monkeypatch.setattr(D, "open_procs", lambda m: seen.append(m) or [])
    fake.info["disk5s3"]["MountPoint"] = "/Volumes/Rahasia"
    D.eject("disk5s1")
    assert seen == ["/Volumes/SSD - Ext", "/Volumes/Rahasia"]


def test_dissenter_message_is_explained(fake, capsys):
    fake.rc["unmount"] = 1
    with pytest.raises(SystemExit):
        D.unmount("disk5s1")
    assert "masih dipakai" in capsys.readouterr().err


def test_open_procs_parse_and_lsof_failure(monkeypatch):
    out = f"p{os.getpid()}\ncpython\np5\ncFinder\n"
    monkeypatch.setattr(D, "_run", lambda argv, timeout=30: subprocess.CompletedProcess(argv, 0, out.encode(), b""))
    assert D.open_procs("/Volumes/X") == [{"pid": 5, "name": "Finder"}]
    monkeypatch.setattr(D, "_run", lambda argv, timeout=30: subprocess.CompletedProcess(argv, 1, b"", b""))
    assert D.open_procs("/Volumes/X") == []
    monkeypatch.setattr(D, "_run", lambda argv, timeout=30: subprocess.CompletedProcess(argv, 2, b"", b"err"))
    assert D.open_procs("/Volumes/X") is None


def test_check_json_reports_reasons(fake, capsys):
    import json

    fake.lsof["/Volumes/SSD - Ext"] = "p10\ncPreview\n"
    D.check_json("disk5s1", whole=True)
    r = json.loads(capsys.readouterr().out)
    assert r["disk"] == "disk4" and r["ok"] is False and r["force_ok"] is True and r["busy"] == [{"pid": 10, "name": "Preview"}]


def test_backup_running_reads_lock_pid(tmp_path):
    lock = tmp_path / ".lock"
    assert D.backup_running(lock) is False
    lock.mkdir()
    with running_backup() as pid:
        (lock / "pid").write_text(str(pid))
        assert D.backup_running(lock) is True
    (lock / "pid").write_text("999999")
    assert D.backup_running(lock) is False


def _refusal(capsys, fn, *args, **kw):
    capsys.readouterr()
    with pytest.raises(SystemExit):
        fn(*args, **kw)
    return capsys.readouterr().err.strip().splitlines()[-1]


def test_refusals_and_notes_are_in_the_error_catalog(fake, monkeypatch, tmp_path, capsys, err_code):
    """Refusals and notes shown in the UI (Unmount dialog, check errors, job output) are listed in internal/core/errtexts.go, so the English UI translates
    them. Arguments that are messages themselves (reasons, macOS suggestions) are listed too."""
    assert err_code(_refusal(capsys, D.resolve, "disk99s1")) == ("err.system.drive_not_external_volume", {"id": "disk99s1"})
    assert err_code(_refusal(capsys, D.resolve, "/dev/x"))[0] == "err.system.invalid_disk_identifier_eg"
    assert err_code(_refusal(capsys, D.mount, "disk5s3")) == ("err.system.drive_locked", {"name": "Rahasia"})
    fake.rc["mount"] = 1
    code, args = err_code(_refusal(capsys, D.mount, "disk6s1"))
    assert (code, args["code"], err_code(args["hint"])[0]) == ("err.system.drive_diskutil_failed_hint", "1", "err.system.drive_hint_busy")
    monkeypatch.setattr(D, "_run", lambda argv, timeout=30: subprocess.CompletedProcess(argv, 3, b"", b"other"))
    assert err_code(_refusal(capsys, D._exec, [DU, "mount", "disk6s1"], False)) == ("err.system.drive_diskutil_failed", {"code": "3"})
    monkeypatch.setattr(D, "_run", fake)

    fake.lsof["/Volumes/SSD - Ext"] = "".join(f"p{i}\ncApp{i}\n" for i in range(10, 20))
    code, args = err_code(_refusal(capsys, D.unmount, "disk5s1"))
    assert code == "err.system.drive_not_released"
    assert err_code(args["reason"]) == ("err.system.drive_busy_procs", {"list": "App10, App11, App12, App13, App14, App15, App16, App17 (+2)"})
    fake.lsof.clear()

    docker_on(tmp_path, "/Volumes/SSD - Ext")
    monkeypatch.setattr(D, "_docker_running", lambda: True)
    code, args = err_code(_refusal(capsys, D.unmount, "disk5s1"))
    assert (code, err_code(args["reason"])) == ("err.system.drive_not_released", ("err.system.drive_docker_running", {"name": "SSD - Ext"}))
    monkeypatch.setattr(D, "_docker_running", lambda: False)
    monkeypatch.setattr(D, "_backup_dirs", lambda: ["/Volumes/SSD - Ext/backup"])
    monkeypatch.setattr(D, "backup_running", lambda lock=None: True)
    code, args = err_code(_refusal(capsys, D.unmount, "disk5s1"))
    assert err_code(args["reason"]) == ("err.system.drive_backup_running", {"name": "SSD - Ext"})

    monkeypatch.setattr(D, "backup_running", lambda lock=None: False)
    monkeypatch.setattr(D, "open_procs", lambda m: None)
    warn = D.in_use(["/Volumes/SSD - Ext"])["warn"]
    assert [err_code(w)[0] for w in warn] == ["err.system.drive_docker_data", "err.system.drive_backup_dest", "err.system.drive_lsof_failed"]

    fake.info["disk4"]["Ejectable"] = False
    assert err_code(_refusal(capsys, D.eject, "disk5s1")) == ("err.system.drive_not_ejectable", {"name": "SA400"})


# ---- disk image (.dmg)

IMAGES = {
    "images": [
        {
            "image-path": "/x/pemasang.dmg",
            "system-entities": [
                {"dev-entry": "/dev/disk21", "content-hint": D.APFS_CONTAINER},
                {"dev-entry": "/dev/disk21s1", "mount-point": "/Volumes/Pemasang"},
                {"dev-entry": "/dev/disk20", "content-hint": "GUID_partition_scheme"},
                {"dev-entry": "/dev/disk20s1", "content-hint": "Apple_APFS"},
            ],
        },
        {"image-path": "/x/cache.zip", "system-entities": [{"dev-entry": "/dev/disk30"}, {"dev-entry": "/dev/disk30s1"}]},
        {"image-path": "/x/sim.dmg", "system-entities": [{"dev-entry": "/dev/disk31"}, {"dev-entry": "/dev/disk31s1", "mount-point": "/Library/Developer/CoreSimulator/Volumes/iOS"}]},
    ]
}


@pytest.fixture
def dmg(fake, monkeypatch):
    fake.info["disk21s1"] = {"VolumeName": "Pemasang", "FilesystemType": "apfs", "TotalSize": 1000, "MountPoint": "/Volumes/Pemasang"}
    run = lambda argv, timeout=30: subprocess.CompletedProcess(argv, 0, plistlib.dumps(IMAGES), b"") if argv[0] == D.HDIUTIL else fake(argv, timeout)  # noqa: E731
    monkeypatch.setattr(D, "_run", run)
    return fake


def test_only_images_mounted_in_volumes_are_listed(dmg):
    assert [(d["id"], d["name"], [v["id"] for v in d["volumes"]]) for d in D.images()] == [("disk20", "Pemasang", ["disk21s1"])]
    assert "disk21s1" not in vols(D.layout())


def test_eject_image_targets_the_image_not_its_apfs_container(dmg, capsys):
    assert D.eject("disk21s1") == 0
    assert dmg.actions() == [[DU, "eject", "disk20"]]
    assert "Berkas unduhannya tidak dihapus" in capsys.readouterr().out


def test_eject_image_refused_while_its_app_is_open(dmg, capsys):
    dmg.lsof["/Volumes/Pemasang"] = "p10\ncInstaller\n"
    with pytest.raises(SystemExit):
        D.eject("disk21s1")
    assert not dmg.actions() and "Installer" in capsys.readouterr().err


@pytest.mark.parametrize("ident", ["disk30s1", "disk31s1"])
def test_images_of_apps_and_the_system_are_never_touched(dmg, ident):
    with pytest.raises(SystemExit):
        D.eject(ident)
    assert not dmg.actions()
