"""Reading all mounted disks. Regression: it used to read only /System/Volumes/Data, so an external USB disk never showed up."""

import subprocess
from collections import namedtuple

import pytest
from labcli import volumes as V

MOUNT = """\
/dev/disk3s1s1 on / (apfs, sealed, local, read-only, journaled)
devfs on /dev (devfs, local, nobrowse)
/dev/disk3s6 on /System/Volumes/VM (apfs, local, noexec, journaled, noatime, nobrowse)
/dev/disk3s2 on /System/Volumes/Preboot (apfs, local, journaled, nobrowse)
/dev/disk3s4 on /System/Volumes/Update (apfs, local, journaled, nobrowse)
/dev/disk1s2 on /System/Volumes/xarts (apfs, local, noexec, journaled, noatime, nobrowse)
/dev/disk3s5 on /System/Volumes/Data (apfs, local, journaled, nobrowse, protect, root data)
map auto_home on /System/Volumes/Data/home (autofs, automounted, nobrowse)
/dev/disk8s1 on /Volumes/HDD - RA (exfat, local, nodev, nosuid, noowners, noatime, fskit)
/dev/disk3s3 on /Volumes/Recovery (apfs, local, journaled, nobrowse)
//user@nas.local/share on /Volumes/share (smbfs, nodev, nosuid, mounted by user)
/dev/disk5s1 on /Volumes/com.apple.TimeMachine.localsnapshots (apfs, local)
"""
U = namedtuple("U", "total used free")
INFO = {
    "/": {"VolumeName": "Macintosh HD", "FilesystemType": "apfs", "Internal": True, "SolidState": True, "BusProtocol": "Apple Fabric"},
    "/Volumes/HDD - RA": {"VolumeName": "HDD - RA", "FilesystemType": "exfat", "Internal": False, "SolidState": False, "BusProtocol": "USB", "Ejectable": True},
    "/Volumes/share": {"VolumeName": "share"},
}
USAGE = {"/System/Volumes/Data": U(245, 150, 95), "/Volumes/HDD - RA": U(500, 66, 434), "/Volumes/share": U(1000, 400, 600)}


def run(mount=MOUNT, info=INFO, usage=USAGE):
    return V.collect(mount, info_fn=lambda mp: info.get(mp, {}), disk_usage=lambda mp: usage[mp])


def test_parse_mount_keeps_only_disk_backed_and_network():
    mps = [m["mp"] for m in V.parse_mount(MOUNT)]
    assert "/dev" not in mps and "/System/Volumes/Data/home" not in mps
    assert "/Volumes/HDD - RA" in mps and "/Volumes/share" in mps and "/" in mps


def test_mount_point_with_spaces_and_parentheses_free_options():
    m = V.parse_mount("/dev/disk8s1 on /Volumes/My Disk - 2 (exfat, local, nodev)\n")
    assert m[0]["mp"] == "/Volumes/My Disk - 2" and m[0]["fs"] == "exfat"


def test_external_usb_disk_is_listed_regression():
    names = [r["name"] for r in run()]
    assert "HDD - RA" in names, "an external disk must show up (original bug: only 1 disk was read)"


def test_internal_disk_listed_once_with_friendly_name_and_data_usage():
    rows = run()
    internal = [r for r in rows if r["kind"] == "internal"]
    assert len(internal) == 1 and internal[0]["name"] == "Macintosh HD"
    assert internal[0]["total"] == 245 and internal[0]["free"] == 95 and internal[0]["used"] == 150 and internal[0]["ssd"] is True


def test_system_volumes_and_snapshots_are_hidden():
    mounts = {r["mount"] for r in run()}
    for hidden in ("/System/Volumes/VM", "/System/Volumes/Preboot", "/System/Volumes/Update", "/System/Volumes/xarts", "/Volumes/Recovery", "/", "/Volumes/com.apple.TimeMachine.localsnapshots"):
        assert hidden not in mounts, hidden


def test_external_details_and_ordering():
    rows = run()
    assert [r["kind"] for r in rows] == ["internal", "external", "network"]
    ext = rows[1]
    assert ext["fs"] == "exfat" and ext["bus"] == "USB" and ext["ssd"] is False and ext["removable"] is True and ext["used"] == 66
    assert rows[2]["kind"] == "network"


def test_unreadable_volume_is_skipped_not_fatal():
    def usage(mp):
        if mp == "/Volumes/HDD - RA":
            raise OSError("terlepas")
        return USAGE[mp]

    rows = V.collect(MOUNT, info_fn=lambda mp: INFO.get(mp, {}), disk_usage=usage)
    assert "HDD - RA" not in [r["name"] for r in rows] and any(r["kind"] == "internal" for r in rows)


def test_disk_image_and_missing_info_are_classified_safely():
    assert V.classify({"VirtualOrPhysical": "Virtual"}, "apfs") == "image"
    assert V.classify({"BusProtocol": "Disk Image"}, "hfs") == "image"
    assert V.classify({}, "exfat") == "external"
    assert V.classify({"Internal": True}, "apfs") == "internal"
    rows = V.collect("/dev/disk9s1 on /Volumes/Tanpa Info (exfat, local)\n", info_fn=lambda mp: {}, disk_usage=lambda mp: U(10, 4, 6))
    assert rows[0]["name"] == "Tanpa Info" and rows[0]["ssd"] is None and rows[0]["used"] == 4


def test_used_never_negative():
    assert V.entry({"dev": "/dev/x", "mp": "/Volumes/a", "fs": "apfs", "opts": []}, {}, (5, 9))["used"] == 0


@pytest.mark.macos
def test_real_machine_smoke_lists_at_least_the_internal_disk():
    rows = V.collect()
    assert rows and rows[0]["kind"] == "internal" and rows[0]["total"] > 0
    assert subprocess.run(["/sbin/mount"], capture_output=True).returncode == 0


@pytest.mark.parametrize("raw,want", [("Verified", "Verified"), ("Failing", "Failing"), ("Not Supported", "Not Supported"), ("Aneh", ""), (None, ""), (7, "")])
def test_entry_reports_smart_status_from_a_closed_list(raw, want):
    info = {} if raw is None else {"SMARTStatus": raw}
    assert V.entry({"dev": "/dev/x", "mp": "/Volumes/a", "fs": "apfs", "opts": []}, info, (10, 4))["smart"] == want
