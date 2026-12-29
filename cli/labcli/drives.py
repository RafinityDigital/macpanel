"""macpanel sys drive: external disks that are plugged in (mounted or not), mounting and unmounting them. No sudo.

The list of disks is not hard-coded: it is read from `diskutil list -plist external physical` and enriched with `diskutil info -plist <id>`.
APFS disks: the physical partition (e.g. disk4s3) is only a "physical store"; its volumes are in a synthesized container (disk5 -> disk5s1), so what is
mounted/unmounted is a volume of the container, while what is ejected is the physical disk (disk4).
EFI, Microsoft Reserved and recovery partitions and the APFS system volumes are hidden.

  mount:   diskutil mount <volume>         the volume shows up in /Volumes again
  unmount: diskutil unmount <volume>       the disk stays plugged in and can be mounted again from the panel
  eject:   diskutil eject <physical disk>  all volumes of that disk are unmounted; the disk is gone from the list until it is plugged in again

Checked before an unmount/eject: the data of a running Docker (Colima), a running backup to that disk (neither can be forced), and files that another
process still has open (`lsof`, only processes of this user).

Disk images (.dmg) that are mounted in /Volumes are read from `hdiutil info -plist` and can only be ejected; their file is not touched.
"""

import json
import os
import plistlib
import re
import subprocess
from pathlib import Path

from labcli.core import ROOT, die

DISKUTIL = "/usr/sbin/diskutil"
LSOF = "/usr/sbin/lsof"
HDIUTIL = "/usr/bin/hdiutil"
APFS_CONTAINER = "EF57347C-0000-11AA-AA11-00306543ECAC"  # a synthesized disk; what is ejected is the disk image itself
ID_RE = re.compile(r"^disk[0-9]+(s[0-9]+)?\Z")
# backup.sh creates this lock folder (with its pid) while it runs
BACKUP_LOCK = ROOT / "backup/.lock"

# Partition contents that are not user storage.
SKIP_CONTENT = {
    "EFI",
    "Microsoft Reserved",
    "Windows Recovery",
    "Apple_Boot",
    "Apple_APFS_Recovery",
    "Apple_APFS_ISC",
    "Apple_partition_map",
    "Apple_Free",
    "Apple_KernelCoreDump",
    "Apple_Driver43",
    "Apple_Driver_ATAPI",
    "Apple_Patches",
    "C12A7328-F81F-11D2-BA4B-00A0C93EC93B",  # EFI as a GUID
    "E3C9E316-0B5C-4DB8-817D-F92DF00215AE",  # Microsoft Reserved
    "DE94BBA4-06D1-4D40-A16A-BFD50179D6AC",  # Windows Recovery
}
SKIP_NAMES = {"EFI", "Recovery", "Preboot", "VM", "Update", "xarts", "iSCPreboot", "Hardware"}
# Roles of APFS system volumes; an ordinary user volume has no role (or Backup for Time Machine).
SYSTEM_ROLES = {"System", "Data", "Preboot", "Recovery", "VM", "Update", "Hardware", "xART", "Baseband", "Installer", "Prelinked", "Enterprise", "IDiags"}
PARTITION_SCHEMES = {"GUID_partition_scheme", "FDisk_partition_scheme", "Apple_partition_scheme"}
TOP_PROCS = 8
VM_PROCS = ("limactl", "colima", "qemu", "com.apple.Virtualization")


def _run(argv, timeout=30):
    try:
        return subprocess.run(argv, capture_output=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as e:
        return subprocess.CompletedProcess(argv, 1, b"", str(e).encode())


def _plist(argv):
    r = _run(argv)
    if r.returncode != 0 or not r.stdout:
        return {}
    try:
        d = plistlib.loads(r.stdout)
    except Exception:
        return {}
    return d if isinstance(d, dict) else {}


def info(ident):
    return _plist([DISKUTIL, "info", "-plist", ident]) if ID_RE.match(ident or "") else {}


def _fs_name(inf):
    return inf.get("FilesystemUserVisibleName") or inf.get("FilesystemName") or inf.get("FilesystemType") or ""


def _volume(ident, disk, inf, *, name="", size=0, locked=False):
    mp = inf.get("MountPoint") or ""
    fs = _fs_name(inf)
    return {
        "id": ident,
        "disk": disk,
        "name": inf.get("VolumeName") or name or ident,
        "size": int(inf.get("TotalSize") or inf.get("Size") or size or 0),
        "fs": fs,
        "fs_type": (inf.get("FilesystemType") or "").lower(),
        "mounted": bool(mp),
        "mount": mp,
        "locked": bool(locked or inf.get("Locked")),
        "mountable": bool(fs),
    }


def _apfs_volumes(container):
    """User volumes in an APFS container: [(id, name, locked)]. Volumes with a system role are skipped."""
    d = _plist([DISKUTIL, "apfs", "list", "-plist", container])
    out = []
    for c in d.get("Containers") or []:
        if c.get("ContainerReference") != container:
            continue
        for v in c.get("Volumes") or []:
            vid = v.get("DeviceIdentifier") or ""
            if not ID_RE.match(vid) or set(v.get("Roles") or []) & SYSTEM_ROLES or v.get("Name") in SKIP_NAMES:
                continue
            out.append((vid, v.get("Name") or "", bool(v.get("Locked"))))
    return out


def _candidates(whole):
    """(id, name, size, APFS container?) for every partition that may contain a user volume."""
    parts = whole.get("Partitions") or []
    if not parts:
        # a disk without a partition table (e.g. a flash drive that was formatted directly): the whole disk is the volume
        if whole.get("Content") in PARTITION_SCHEMES or whole.get("Content") in SKIP_CONTENT:
            return []
        return [(whole.get("DeviceIdentifier") or "", whole.get("VolumeName") or "", whole.get("Size") or 0, False)]
    out = []
    for p in parts:
        content = p.get("Content") or ""
        if content in SKIP_CONTENT or (p.get("VolumeName") or "") in SKIP_NAMES:
            continue
        out.append((p.get("DeviceIdentifier") or "", p.get("VolumeName") or "", p.get("Size") or 0, content == "Apple_APFS"))
    return out


def layout():
    """All physical external disks that are plugged in with their volumes, mounted or not."""
    lst = _plist([DISKUTIL, "list", "-plist", "external", "physical"])
    if not lst:  # a failed read does not mean "no disks"
        die("daftar disk tidak terbaca: diskutil tidak menjawab. Coba lagi sebentar lagi")
    disks = []
    for whole in lst.get("AllDisksAndPartitions") or []:
        wid = whole.get("DeviceIdentifier") or ""
        if not ID_RE.match(wid) or "s" in wid[4:]:
            continue
        winf = info(wid)
        if winf.get("Internal") or winf.get("VirtualOrPhysical") == "Virtual":
            continue  # safeguard: `external physical` should already have filtered this out
        vols = []
        for pid, pname, psize, is_apfs in _candidates(whole):
            if not ID_RE.match(pid):
                continue
            if is_apfs:
                cref = info(pid).get("APFSContainerReference") or ""
                if ID_RE.match(cref):
                    for vid, vname, locked in _apfs_volumes(cref):
                        vinf = info(vid)
                        if vinf.get("Internal"):
                            continue
                        vols.append(_volume(vid, wid, vinf, name=vname, locked=locked))
                continue
            pinf = info(pid)
            if pinf.get("Internal"):
                continue
            vols.append(_volume(pid, wid, pinf, name=pname, size=psize))
        disks.append(
            {
                "id": wid,
                "name": winf.get("MediaName") or winf.get("IORegistryEntryName") or wid,
                "size": int(winf.get("TotalSize") or winf.get("Size") or whole.get("Size") or 0),
                "bus": winf.get("BusProtocol") or "",
                "ejectable": bool(winf.get("Ejectable", True)),
                "volumes": vols,
            }
        )
    return disks


def images():
    """Disk images whose volume is mounted directly in /Volumes. Images of the system and of apps (mounted elsewhere) are not included."""
    out = []
    for img in _plist([HDIUTIL, "info", "-plist"]).get("images") or []:
        whole, mounted = "", []
        for e in img.get("system-entities") or []:
            ident = (e.get("dev-entry") or "").removeprefix("/dev/")
            if not ID_RE.match(ident):
                continue
            if "s" not in ident[4:] and not whole and e.get("content-hint") != APFS_CONTAINER:
                whole = ident
            if re.match(r"^/Volumes/[^/]+$", e.get("mount-point") or ""):
                mounted.append((ident, e["mount-point"]))
        if not whole or not mounted:
            continue
        vols = [_volume(i, whole, {**info(i), "MountPoint": mp}, name=mp.rsplit("/", 1)[-1]) for i, mp in mounted]
        out.append({"id": whole, "name": vols[0]["name"], "size": sum(v["size"] for v in vols), "bus": "Disk Image", "ejectable": True, "image": True, "volumes": vols})
    return out


def resolve_any(ident):
    """Like resolve, plus disk images: only for checking and ejecting."""
    for d in images() if ID_RE.match(ident or "") else []:
        for v in d["volumes"]:
            if v["id"] == ident:
                return v, d
    return resolve(ident)


def resolve(ident, disks=None):
    """A volume (and its physical disk) of a physical external disk. Anything else is refused: internal disks are never touched."""
    if not ID_RE.match(ident or ""):
        die(f"pengenal disk tidak valid: {ident!r} (contoh: disk5s1)")
    for d in layout() if disks is None else disks:
        for v in d["volumes"]:
            if v["id"] == ident:
                if v["mount"] == "/" or v["mount"].startswith("/System/"):
                    die(f"{ident} adalah volume sistem; panel tidak melepasnya")
                return v, d
    die(f"{ident} bukan volume di disk eksternal yang tercolok. Muat ulang daftar disk lalu coba lagi")


# ---------------------------------------------------------------- usage check


def _under(path, mount):
    m = mount.rstrip("/")
    return bool(m) and (path == m or path.startswith(m + "/"))


def _docker_target():
    from labcli import dockerloc

    link = dockerloc.LINK
    if not link.is_symlink():
        return ""
    raw = os.readlink(link)
    target = Path(raw) if os.path.isabs(raw) else link.parent / raw
    return os.path.normpath(str(target))


def _docker_running():
    from labcli.dockerloc import _docker_running as running

    try:
        return bool(running())
    except Exception:  # unknown (Docker is stuck): assume that it runs, because unmounting its data disk can damage all volumes
        return True


def backup_running(lock=None):
    from labcli import backuploc

    return backuploc.backup_running(Path(lock or BACKUP_LOCK) / "pid")


def _backup_dirs():
    from labcli import backupdest as bd

    d = bd.read_dest()
    return [v for v in (d.get("BACKUP_DIR"), d.get("OFFSITE_DIR")) if v]


def open_procs(mount):
    """Processes (of this user) that still have files open on the volume: [{pid, name}], sorted by name. None = lsof failed."""
    r = _run([LSOF, "-Fpc", "+f", "--", mount], timeout=20)
    # lsof exits with 1 when nothing matches; empty output + code 1 = not in use
    if r.returncode not in (0, 1):
        return None
    out, pid = {}, None
    for ln in (r.stdout or b"").decode(errors="replace").splitlines():
        if ln.startswith("p") and ln[1:].isdigit():
            pid = int(ln[1:])
        elif ln.startswith("c") and pid is not None:
            if pid != os.getpid():
                out[pid] = ln[1:]
    return sorted(({"pid": p, "name": n} for p, n in out.items()), key=lambda x: (x["name"].lower(), x["pid"]))


def in_use(mounts):
    """May it be unmounted? block = reasons that cannot be forced; busy = processes that have files open (can be forced); warn = notes."""
    block, warn, busy = [], [], []
    mounts = [m for m in mounts if m]
    dk = _docker_target()
    for m in mounts:
        name = m.rsplit("/", 1)[-1]
        procs = open_procs(m)
        vm_open = any(p["name"].startswith(VM_PROCS) for p in procs or [])
        if dk and _under(dk, m):
            # A VM that is starting/shutting down can have the disk open even though the Docker socket does not answer yet/anymore
            if vm_open or _docker_running():
                block.append(
                    f"Docker (Colima) sedang berjalan dan menyimpan datanya di '{name}'. "
                    "Matikan Docker dulu di halaman Docker, lalu lepas disk ini. Melepasnya sekarang bisa merusak image, container, dan volume"
                )
            else:
                warn.append(f"Data Docker tersimpan di '{name}'. Docker tidak bisa dinyalakan sampai disk ini dipasang lagi")
        dests = [b for b in _backup_dirs() if _under(b, m)]
        if dests:
            if backup_running():
                block.append(f"Backup sedang berjalan dan disk '{name}' adalah tujuannya. Tunggu backup selesai, lalu lepas disk ini")
            else:
                warn.append(f"'{name}' adalah tujuan backup. Backup berikutnya menunggu disk ini dipasang lagi")
        if procs is None:
            warn.append(f"Tidak bisa memeriksa file yang terbuka di '{name}' (lsof gagal); macOS tetap menolak bila disk masih dipakai")
        else:
            busy.extend(p for p in procs if p not in busy)
    return {"ok": not block and not busy, "block": block, "busy": busy, "warn": warn, "force_ok": not block}


def _busy_text(busy):
    names = []
    for p in busy:
        if p["name"] not in names:
            names.append(p["name"])
    # The remaining names are written as "(+N)", not as a word: the UI translates this text through the error catalog, and {list} is shown as it is.
    shown = ", ".join(names[:TOP_PROCS]) + (f" (+{len(names) - TOP_PROCS})" if len(names) > TOP_PROCS else "")
    return f"disk masih dipakai oleh: {shown}. Tutup aplikasi itu (atau file yang terbuka di disk ini), lalu coba lagi"


# ---------------------------------------------------------------- actions


def _exec(argv, dry):
    print("$ " + " ".join(argv[0:1] + [a if " " not in a else repr(a) for a in argv[1:]]))
    if dry:
        return
    r = _run(argv, timeout=120)
    text = ((r.stdout or b"") + (r.stderr or b"")).decode(errors="replace").strip()
    if text:
        print(text)
    if r.returncode != 0:
        hint = _hint(text)
        die(f"diskutil gagal (kode {r.returncode}). {hint}" if hint else f"diskutil gagal (kode {r.returncode})")


def _hint(text):
    t = text.lower()
    if "dissent" in t or "in use" in t or "busy" in t:
        return "macOS menolak karena disk masih dipakai (bisa oleh proses sistem seperti Spotlight). Tunggu sebentar lalu coba lagi"
    if "not permitted" in t or "privilege" in t:
        return "macOS meminta izin yang tidak dimiliki panel (panel tidak memakai sudo)"
    return ""


def mount(ident, dry=False):
    v, _d = resolve(ident)
    if v["mounted"]:
        print(f"{v['name']} sudah terpasang di {v['mount']}")
        return 0
    if v["locked"]:
        die(f"{v['name']} terenkripsi dan terkunci. Buka kuncinya lewat Finder atau Disk Utility (panel tidak menyimpan kata sandi disk)")
    if not v["mountable"]:
        die(f"{v['name']} memakai format yang tidak dikenali macOS, jadi tidak bisa dipasang")
    _exec([DISKUTIL, "mount", ident], dry)
    if not dry:
        print(f"OK: volume {v['name']} terpasang")
    return 0


def _guard(mounts, force):
    c = in_use(mounts)
    for w in c["warn"]:
        print("catatan:", w)
    if c["block"]:
        reason = " ".join(c["block"])
        die(f"tidak dilepas: {reason}")
    if c["busy"] and not force:
        reason = _busy_text(c["busy"])
        die(f"tidak dilepas: {reason}")
    if c["busy"]:
        print("dipaksa walau masih dipakai oleh: " + ", ".join(sorted({p["name"] for p in c["busy"]})))


def unmount(ident, force=False, dry=False):
    v, _d = resolve(ident)
    if not v["mounted"]:
        print(f"{v['name']} sudah tidak terpasang")
        return 0
    _guard([v["mount"]], force)
    _exec([DISKUTIL, "unmount"] + (["force"] if force else []) + [ident], dry)
    if not dry:
        print(f"OK: {v['name']} dilepas. Disk tetap tercolok dan bisa dipasang lagi dari panel")
    return 0


def eject(ident, force=False, dry=False):
    v, d = resolve_any(ident)
    if not d.get("ejectable", True):
        die(f"disk {d['name']} tidak bisa dikeluarkan lewat perangkat lunak; lepas volumenya saja")
    _guard([x["mount"] for x in d["volumes"] if x["mounted"]], force)
    if force:
        _exec([DISKUTIL, "unmountDisk", "force", d["id"]], dry)
    _exec([DISKUTIL, "eject", d["id"]], dry)
    if not dry and d.get("image"):
        print(f"OK: disk image {v['name']} dikeluarkan. Berkas unduhannya tidak dihapus")
    elif not dry:
        print(f"OK: disk {d['name']} dikeluarkan. Aman dicabut; colok ulang untuk memakainya lagi")
    return 0


def check_json(ident, whole=False):
    v, d = resolve_any(ident)
    mounts = [x["mount"] for x in d["volumes"] if x["mounted"]] if whole else [v["mount"]] if v["mounted"] else []
    out = {"id": ident, "disk": d["id"], "name": v["name"], "mounts": mounts, **in_use(mounts)}
    print(json.dumps(out))


def sys_drive(a):
    if a.dact == "list":
        print(json.dumps({"disks": layout(), "images": images()}))
        return 0
    if a.dact == "check":
        return check_json(a.id, whole=a.eject)
    dry = getattr(a, "dry_run", False)
    if a.dact == "mount":
        return mount(a.id, dry)
    if a.dact == "unmount":
        return unmount(a.id, a.force, dry)
    return eject(a.id, a.force, dry)


def drive_id(s):
    """Argparse type: only valid diskutil identifiers (no path, option or free name reaches diskutil)."""
    import argparse

    if not ID_RE.match(s):
        raise argparse.ArgumentTypeError("pengenal disk harus berbentuk diskN atau diskNsM, mis. disk5s1")
    return s
