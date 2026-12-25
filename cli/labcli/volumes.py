"""List of all mounted disks/volumes (internal, external, network), read-only.

The panel used to report only one mount point (/System/Volumes/Data), so USB disks and external SSDs never showed up. The list now comes from `mount` (what is
really mounted), enriched with `diskutil info` (name, type, internal/external, SSD/HDD). macOS system volumes (Preboot, VM, Update, Recovery, etc.) are hidden
because they are not disks a user can fill.
"""

import json
import plistlib
import re
import shutil
import subprocess

from labcli.core import die

DISKUTIL = "/usr/sbin/diskutil"
MOUNT = "/sbin/mount"
DATA = "/System/Volumes/Data"

MOUNT_RE = re.compile(r"^(?P<dev>.+?) on (?P<mp>/.*?) \((?P<opts>[^)]*)\)\s*$")
NETWORK_FS = {"smbfs", "nfs", "afpfs", "webdav"}
# Mount points that macOS manages; not user storage.
SYSTEM_MOUNTS = ("/System/Volumes/", "/private/var/", "/Library/Developer/")
SYSTEM_NAMES = {"Recovery", "Preboot", "Update", "VM", "xarts", "iSCPreboot", "Hardware", "Data"}


def parse_mount(text):
    """`mount` lines -> [{dev, mp, fs, opts}] for those that can be a disk: a /dev/ device or a network fs."""
    out = []
    for ln in text.splitlines():
        m = MOUNT_RE.match(ln)
        if not m:
            continue
        opts = [o.strip() for o in m["opts"].split(",")]
        fs = opts[0] if opts else ""
        if not (m["dev"].startswith("/dev/disk") or fs in NETWORK_FS):
            continue
        out.append({"dev": m["dev"], "mp": m["mp"], "fs": fs, "opts": opts})
    return out


def is_system_mount(mp):
    if mp == DATA:
        return False  # this is the real internal disk of the Mac (reported as "/")
    if mp == "/":
        return True  # read-only system volume; its size is the same as Data, show only one of them
    if any(mp.startswith(p) for p in SYSTEM_MOUNTS):
        return True
    if mp.startswith("/Volumes/"):
        name = mp[len("/Volumes/") :]
        if name in SYSTEM_NAMES:
            return True
        if name.startswith("com.apple.TimeMachine.localsnapshots"):
            return True
    return False


# SMART status as reported by diskutil. Any other value (or none) = unknown, written as "".
SMART_STATES = ("Verified", "Failing", "Not Supported")


def classify(info, fs):
    """Kind to display: internal | external | network | image."""
    if fs in NETWORK_FS:
        return "network"
    if info.get("VirtualOrPhysical") == "Virtual" or (info.get("BusProtocol") or "").lower() == "disk image":
        return "image"
    return "internal" if info.get("Internal") else "external"


def entry(mnt, info, usage):
    kind = classify(info, mnt["fs"])
    mp = mnt["mp"]
    name = info.get("VolumeName") or mp.rsplit("/", 1)[-1] or mp
    total, free = usage
    ssd = info.get("SolidState")
    return {
        "name": name,
        "mount": mp,
        "device": mnt["dev"],
        "fs": info.get("FilesystemType") or mnt["fs"],
        "kind": kind,
        "bus": info.get("BusProtocol") or "",
        "ssd": ssd if isinstance(ssd, bool) else None,
        "removable": bool(info.get("Ejectable")) and kind == "external",
        "readonly": "read-only" in mnt["opts"],
        "smart": info.get("SMARTStatus") if info.get("SMARTStatus") in SMART_STATES else "",
        "total": total,
        "free": free,
        "used": max(total - free, 0),
    }


def diskutil_info(mp):
    try:  # a sleeping disk can run past the time limit: its volume is still shown, only without the extra details
        return plistlib.loads(subprocess.run([DISKUTIL, "info", "-plist", mp], capture_output=True, timeout=15).stdout)
    except Exception:
        return {}


def collect(mount_text=None, info_fn=diskutil_info, disk_usage=shutil.disk_usage):
    """All user volumes. One volume that cannot be read must not make the whole list fail."""
    if mount_text is None:
        r = subprocess.run([MOUNT], capture_output=True, text=True, timeout=15)
        if r.returncode or not r.stdout:  # the internal disk is always there: an empty list means the reading failed
            die("daftar disk tidak terbaca: perintah mount gagal")
        mount_text = r.stdout
    rows, seen = [], set()
    for mnt in parse_mount(mount_text):
        if is_system_mount(mnt["mp"]) or mnt["mp"] in seen:
            continue
        seen.add(mnt["mp"])
        try:
            u = disk_usage(mnt["mp"])
            usage = (u.total, u.free)
        except OSError:
            continue
        info = info_fn("/" if mnt["mp"] == DATA else mnt["mp"])
        rows.append(entry(mnt, info, usage))
    # the internal disk first, then external ones, then the rest; within a group sorted by name
    order = {"internal": 0, "external": 1, "network": 2, "image": 3}
    rows.sort(key=lambda r: (order.get(r["kind"], 9), r["name"].lower()))
    return rows


def sys_volumes():
    print(json.dumps({"volumes": collect()}))
