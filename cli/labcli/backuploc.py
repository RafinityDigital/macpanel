"""macpanel backup loc: ONE backup location that can be chosen (the internal disk or a readable external disk), the backup catalog, and moving backups.

Model:
  - The active location is stored as BACKUP_DIR in backup-dest.conf (empty = internal disk, ~/MacPanel/backup/staging).
    External disk: backups are written to <BACKUP_DIR>/macmini-backup/<timestamp>.
  - The list of disks is NOT hard-coded: it is read from `mount` (/Volumes/<name>) + `diskutil info`, so any disk that is mounted shows up.
  - The catalog (backup-catalog.json, on the internal disk) remembers the backups in every location. Disk unplugged: its rows stay and are marked not found.
  - Old backups stay in their old location; `move` copies them to the active location, verifies the checksums, and only then deletes the source.
Choosing a location turns off the old offsite copy (OFFSITE_DIR): the model is now a single location.
"""

import fcntl
import json
import os
import plistlib
import re
import shutil
import subprocess
import time
from pathlib import Path

from labcli import backupdest as bd
from labcli import dbver, launchd
from labcli.core import ENV, HOME, OPS, ROOT, die, sh

INTERNAL = "internal"
SUBDIR = "macmini-backup"
INTERNAL_ROOT = ROOT / "backup/staging"
CATALOG = HOME / ".config/macminiops/backup-catalog.json"
NAME_RE = re.compile(r"^\d{8}-\d{6}\Z")
MOUNT_LABEL = "com.macminiops.backup-mount"
MOUNT_PLIST = HOME / "Library/LaunchAgents" / f"{MOUNT_LABEL}.plist"
MOUNT_LOG = HOME / "Library/Logs/macminiops-backup.log"
MOUNT_RE = re.compile(r"^\S+ on (/Volumes/[^/]+) \(([^)]*)\)$")
WEAK_FS = {"exfat", "msdos", "ntfs", "fat32", "fat16", "fat"}  # no file permissions: anyone who plugs in the disk can read its content
KEEP_UPDATES = 2  # backups made for an update that are kept next to the ordinary ones; the same number is in backup.sh, for the offsite copy
MAX_PER_LOC = 60 + KEEP_UPDATES
MAX_MOVE = 10


def _run(argv, timeout=15):
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return subprocess.CompletedProcess(argv, 1, "", "")


def valid_loc(loc):
    if loc == INTERNAL:
        return True
    d = (loc or "").rstrip("/")
    return bool(bd.DIR_RE.match(d)) and ".." not in d.split("/")


def active():
    d = bd.read_dest().get("BACKUP_DIR", "")
    return d if d and valid_loc(d) else INTERNAL


def root_of(loc):
    return INTERNAL_ROOT if loc == INTERNAL else Path(loc) / SUBDIR


def is_mounted(loc):
    """The location can be used now. External disk: mounted AND it contains the backup folder of the panel (created when the location was chosen). The name
    of a disk is not an identity: another disk that is also called "Untitled" must not receive backups, or make the catalog believe that it is empty."""
    if loc == INTERNAL:
        return True
    try:
        return bd.mounted(loc) and root_of(loc).is_dir()
    except OSError:
        return False


def tilde(p):
    """Path for display: /Users/<name>/... becomes ~/... (on an external disk it stays /Volumes/...)."""
    s = str(p)
    h = str(HOME)
    return "~" + s[len(h) :] if s == h or s.startswith(h + "/") else s


def display_name(loc):
    return "" if loc == INTERNAL else loc[len("/Volumes/") :]


def backup_running(pid_file=ROOT / "backup/.lock/pid"):
    """Is backup.sh running? Judged by the pid AND its command, like lock_live in backup.sh: a lock stays behind when a backup fails, and its pid can be
    reused by another process."""
    try:
        pid = int(pid_file.read_text())
    except (OSError, ValueError):
        return False
    return pid > 0 and "backup.sh" in subprocess.run(["/bin/ps", "-ww", "-o", "command=", "-p", str(pid)], capture_output=True, text=True).stdout


# ---------------------------------------------------------------- readable disks


def volumes(run=None):
    """Volumes that are mounted in /Volumes now (no hidden system volumes). Read from the system, not hard-coded."""
    run = run or _run
    out = []
    for ln in run(["/sbin/mount"]).stdout.splitlines():
        m = MOUNT_RE.match(ln.strip())
        if not m:
            continue
        mp, flags = m.group(1), [f.strip() for f in m.group(2).split(",")]
        if "nobrowse" in flags or "local" not in flags or os.path.islink(mp):
            continue
        fs = flags[0].lower() if flags else ""
        internal = None
        try:
            info = plistlib.loads(run(["/usr/sbin/diskutil", "info", "-plist", mp]).stdout.encode() or b"")
            internal = bool(info["Internal"]) if "Internal" in info else None
        except (*bd.PLIST_ERRORS, KeyError, TypeError, AttributeError):
            internal = None
        try:
            du = shutil.disk_usage(mp)
            total, free = du.total, du.free
        except OSError:
            total = free = 0
        root = Path(mp) / SUBDIR
        found = sum(1 for p in root.glob("20*") if NAME_RE.match(p.name) and p.is_dir() and not p.is_symlink()) if root.is_dir() and not root.is_symlink() else 0
        out.append(
            {
                "id": mp,
                "name": display_name(mp),
                "fs": fs,
                "kind": "internal_disk" if internal else "external",
                "total": total,
                "free": free,
                "writable": os.access(mp, os.W_OK),
                "weak_perms": fs in WEAK_FS,
                "found": found,
                "supported": valid_loc(mp),  # set_location rejects names outside the safe pattern (e.g. with parentheses); show it, do not let it be chosen
            }
        )
    return sorted(out, key=lambda v: v["name"].lower())


# ---------------------------------------------------------------- catalog


def _clean_item(i):
    try:
        loc, name = i["loc"], i["name"]
        if not valid_loc(loc) or not NAME_RE.match(name):
            return None
        files = [f for f in i.get("files", []) if isinstance(f, str)][:40]
        row = {"loc": loc, "name": name, "at": int(i["at"]), "size": int(i["size"]), "files": files}
        if "purpose" in i:
            row["purpose"] = _purpose(i["purpose"])
        return dict(row, skipped=_engines(i["skipped"])) if isinstance(i.get("skipped"), list) else row
    except (KeyError, TypeError, ValueError):
        return None


def load_catalog():
    try:
        raw = json.loads(CATALOG.read_text())
        items = [c for c in (_clean_item(i) for i in raw.get("items", [])) if c]
    except (OSError, ValueError, AttributeError):
        items = []
    return {"items": items}


def save_catalog(cat):
    CATALOG.parent.mkdir(parents=True, exist_ok=True)
    tmp = CATALOG.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(cat, f)
    os.replace(tmp, CATALOG)


def cut_off(folder):
    """An interrupted copy (the disk was unplugged or the Mac went off while copying): SHA256SUMS is not there yet, or it names a file that does not exist.
    OSError or ValueError when that cannot be read."""
    have = {f.name for f in folder.iterdir()}
    if "SHA256SUMS" not in have:
        return True
    want = {ln.split(None, 1)[1].lstrip("*") for ln in (folder / "SHA256SUMS").read_text().splitlines() if len(ln.split(None, 1)) == 2}
    return not want or not want <= have


def incomplete(folder):
    """cut_off(), but not readable is NO proof of incomplete; the result is False then, so that nothing is deleted because of it."""
    try:
        return cut_off(folder)
    except (OSError, ValueError):
        return False


APP = re.compile(r"^docker:[a-z0-9][a-z0-9_-]{0,60}\Z")


def _engines(names):
    """The entries of a `skipped` list this version knows: database engines, then Docker apps (docker:<project>)."""
    return [e for e in dbver.DUMPS if e in names] + sorted(n for n in names if isinstance(n, str) and APP.match(n))


def skipped(folder):
    """Database engines that are not in this backup (partial backup), according to its manifest. Empty for a complete backup and for old backups, which
    always contained all engines or were aborted."""
    got = bd.read_json(folder / "manifest.json").get("skipped")
    return _engines(got) if isinstance(got, list) else []


def _purpose(p):
    return "update" if p == "update" else ""


def purpose(folder):
    """What this backup was made for: "update", or "" for an ordinary one (scheduled or by hand). Backups from before this mark are ordinary."""
    return _purpose(bd.read_json(folder / "manifest.json").get("purpose"))


def scan_root(loc, known=()):
    """known = the old catalog rows: the manifest of a backup that did not change is not read again (up to 60 files on a USB disk)."""
    root = root_of(loc)
    if not root.is_dir() or root.is_symlink():
        return []
    seen = {(i["loc"], i["name"], i["at"], i["size"]): (i["skipped"], i["purpose"]) for i in known if "skipped" in i and "purpose" in i}
    rows = []
    # iterdir, not glob: glob swallows the OSError and returns an empty list, so that an unreadable folder looks "empty"
    for d in sorted((p for p in root.iterdir() if p.name.startswith("20")), reverse=True)[:MAX_PER_LOC]:
        if not NAME_RE.match(d.name) or d.is_symlink() or not d.is_dir():
            continue
        fs = [f for f in d.iterdir() if f.is_file()]
        at, size = int(d.stat().st_mtime), sum(f.stat().st_size for f in fs)
        lost, why = seen.get((loc, d.name, at, size)) or (skipped(d), purpose(d))
        rows.append({"loc": loc, "name": d.name, "at": at, "size": size, "files": sorted(f.name for f in fs), "skipped": lost, "purpose": why})
    return rows


def refresh():
    """Scan the mounted locations and update the catalog; locations that are not mounted are left as they are (not found, not gone)."""
    cat = load_catalog()
    items = cat["items"]
    for loc in {INTERNAL, active()} | {i["loc"] for i in items}:
        if is_mounted(loc):
            try:
                rows = scan_root(loc, items)
            except OSError:  # permission denied / slow disk (EINTR) / I/O: the old catalog rows of this location are kept
                continue
            items = [i for i in items if i["loc"] != loc] + rows
    cat["items"] = sorted(items, key=lambda i: (i["name"], i["loc"]), reverse=True)
    save_catalog(cat)
    return cat


def listing():
    return [dict(i, available=is_mounted(i["loc"]), path=tilde(root_of(i["loc"]) / i["name"])) for i in refresh()["items"]]


def made_at(name):
    """Unix time from the name of a backup, 0 when that date does not exist (a folder somebody made, not a backup)."""
    try:
        return time.mktime(time.strptime(name, "%Y%m%d-%H%M%S"))
    except (ValueError, OverflowError):
        return 0


def copies(name):
    """(location, folder) of every copy of this backup that can be read now: the active location first, then the internal disk, then other disks."""
    if not NAME_RE.match(name or ""):
        die("nama backup tidak valid")
    # the internal disk is always searched: the catalog may not know it yet
    for loc in dict.fromkeys([active(), INTERNAL, *(i["loc"] for i in load_catalog()["items"])]):
        if is_mounted(loc):
            p = root_of(loc) / name
            if p.is_dir() and not p.is_symlink():
                yield loc, p


def find(name):
    """(location, folder) for READING a backup: one copy is as good as the other. What deletes or moves uses one_copy."""
    return next(copies(name), None)


def one_copy(name, where=""):
    """The copy that is going to be deleted or moved, or None. The same backup may be on two disks; without `where` that is refused, because a guess could take
    the wrong one."""
    hits = [h for h in copies(name) if not where or h[0] == where]
    if len(hits) > 1:
        die(f"backup {name} ada di {len(hits)} lokasi: {', '.join(loc for loc, _ in hits)}. Sebutkan lokasinya supaya tidak salah salinan")
    return hits[0] if hits else None


def per_name(names, where):
    """A location for each name, from none at all, one for all of them, or one each in the same order."""
    if len(where) not in (0, 1, len(names)):
        die("beri satu lokasi untuk semua nama, atau satu untuk tiap nama dengan urutan yang sama")
    return list(where) if len(where) == len(names) else (list(where) or [""]) * len(names)


def available_names():
    """All backup names that can be read now (union of all mounted locations), newest first."""
    return sorted({i["name"] for i in listing() if i["available"]}, reverse=True)


# ---------------------------------------------------------------- locations


def locations(run=None):
    act, vols, cat = active(), {v["id"]: v for v in volumes(run)}, load_catalog()
    ids = [INTERNAL, *vols]
    for loc in [i["loc"] for i in cat["items"]] + [act]:
        if loc not in ids:
            ids.append(loc)
    rows = []
    for loc in ids:
        v = vols.get(bd.volume_of(loc)) if loc != INTERNAL else None
        count = sum(1 for i in cat["items"] if i["loc"] == loc)
        if loc == INTERNAL:
            du = shutil.disk_usage(HOME)
            row = {"fs": "apfs", "total": du.total, "free": du.free, "writable": True, "weak_perms": False, "found": count, "supported": True}
        elif v:
            row = {k: v[k] for k in ("fs", "total", "free", "writable", "weak_perms", "found", "supported")}
        else:
            row = {"fs": "", "total": 0, "free": 0, "writable": False, "weak_perms": False, "found": 0, "supported": valid_loc(loc)}
        rows.append(
            {
                "id": loc,
                "name": display_name(loc),
                "kind": "internal" if loc == INTERNAL else "external",
                "mounted": is_mounted(loc) if loc in (act, INTERNAL) else bd.mounted(loc),  # other locations only need to be mounted to be selectable
                "active": loc == act,
                "count": count,
                "path": tilde(root_of(loc)),
                **row,
            }
        )
    return rows


def sync_mount_agent(on):
    """LaunchAgent with StartOnMount: when the disk of the location is plugged in and a backup is due, run it (backup.sh in BACKUP_ON_MOUNT mode)."""
    uid = os.getuid()
    sh(["/bin/launchctl", "bootout", f"gui/{uid}/{MOUNT_LABEL}"])
    if not on:
        MOUNT_PLIST.unlink(missing_ok=True)
        return
    MOUNT_PLIST.parent.mkdir(parents=True, exist_ok=True)
    pl = {
        "Label": MOUNT_LABEL,
        "ProgramArguments": launchd.via_panel("backup-mount", ["/bin/bash", str(OPS / "scripts/backup.sh")]),
        "EnvironmentVariables": {"HOME": str(HOME), "PATH": ENV["PATH"], "BACKUP_ON_MOUNT": "1"},
        "StartOnMount": True,
        "Nice": 10,
        "StandardOutPath": str(MOUNT_LOG),
        "StandardErrorPath": str(MOUNT_LOG),
    }
    MOUNT_PLIST.write_bytes(plistlib.dumps(pl))
    lc = lambda *a: sh(["/bin/launchctl", *a])
    launchd.wait_gone(lc, f"gui/{uid}/{MOUNT_LABEL}")
    r = launchd.bootstrap(lc, f"gui/{uid}", MOUNT_PLIST)
    if r.returncode:
        die("agen pemicu saat disk dicolok gagal dipasang: " + (r.stderr or r.stdout).strip()[-160:])


def set_location(loc):
    if not valid_loc(loc):
        die("lokasi harus 'internal' atau folder di bawah /Volumes/<nama disk> (maks 4 tingkat, tanpa '..')")
    d = loc.rstrip("/") if loc != INTERNAL else INTERNAL
    if d != INTERNAL:
        if not os.path.isdir(d) or os.path.islink(d):
            die(f"{d} tidak ditemukan atau berupa symlink; colok disk dan buat folder dulu")
        if not os.path.ismount(bd.volume_of(d)):
            die(f"{bd.volume_of(d)} bukan volume yang sedang terpasang")
        root = root_of(d)
        if root.is_symlink():
            die(f"{root} berupa symlink")
        try:
            root.mkdir(mode=0o700, exist_ok=True)
            probe = root / f".macpanel-write-test-{os.getpid()}"
            probe.write_text("x")
            probe.unlink()
        except OSError:
            die(f"{d} tidak bisa ditulis oleh user ini")
    cfg = bd.read_dest()
    had_offsite = bool(cfg["OFFSITE_DIR"])
    cfg["BACKUP_DIR"] = "" if d == INTERNAL else d
    cfg["OFFSITE_DIR"] = ""  # one location: the old offsite copy no longer runs
    bd.write_dest(cfg)
    sync_mount_agent(d != INTERNAL)
    refresh()
    return {"active": d, "cleared_offsite": had_offsite}


# ---------------------------------------------------------------- move


def _verify(folder):
    r = subprocess.run(["/usr/bin/shasum", "-a", "256", "-c", "SHA256SUMS"], cwd=folder, capture_output=True, text=True)
    return r.returncode == 0


def _flush(src, copy):
    """Force the copy to be really written to the disk. The checksum after copying reads from the cache, so a disk that is unplugged right after the source
    was deleted can lose the only copy."""
    for p in src.rglob("*"):
        if p.is_file() and not p.is_symlink():
            with open(copy / p.relative_to(src), "rb") as f:
                try:
                    fcntl.fcntl(f, getattr(fcntl, "F_FULLFSYNC", 51))
                except OSError:  # not every file system supports it
                    os.fsync(f)


def move(names, where=()):
    """Copy backups from their old location to the active one, verify the checksums, and only then delete the source."""
    if not names or len(names) > MAX_MOVE:
        die(f"pilih 1-{MAX_MOVE} backup")
    act = active()
    if not is_mounted(act):
        die("lokasi aktif sedang tidak terpasang")
    dst_root = root_of(act)
    dst_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    plan = []
    for n, at in zip(names, per_name(names, where)):
        if any(place == act for place, _ in copies(n)) or (dst_root / n).exists():
            die(f"backup {n} sudah ada di lokasi aktif")
        hit = one_copy(n, at)
        if not hit:
            die(f"backup {n} tidak ditemukan di lokasi yang terpasang")
        src = hit[1]
        if incomplete(src):
            die(f"backup {n} tidak lengkap (salinan yang terputus); tidak dipindahkan")
        plan.append((n, src, sum(f.stat().st_size for f in src.iterdir() if f.is_file())))
    need = sum(s for _, _, s in plan)
    if shutil.disk_usage(dst_root).free < need * 1.1 + 64 * 1024 * 1024:
        die("ruang kosong di lokasi aktif tidak cukup")
    kept = []
    try:
        for n, src, _ in plan:
            tmp = dst_root / f".moving-{n}"
            shutil.rmtree(tmp, ignore_errors=True)
            try:
                shutil.copytree(src, tmp, symlinks=False)
                good = _verify(tmp)
                if good:
                    _flush(src, tmp)
                    os.replace(tmp, dst_root / n)
            except OSError as e:  # disk full, unplugged or damaged while copying (shutil.Error is also an OSError)
                shutil.rmtree(tmp, ignore_errors=True)
                why = e.strerror or (e.args[0][0][2] if e.args and isinstance(e.args[0], list) else e)
                die(f"backup {n} gagal disalin: {why}; sumber tidak dihapus")
            if not good:
                shutil.rmtree(tmp, ignore_errors=True)
                die(f"verifikasi checksum {n} gagal; sumber tidak dihapus")
            try:
                shutil.rmtree(src)
            except OSError as e:
                kept.append(f"{n} ({e.strerror or e})")
            print(f"dipindahkan: {n} -> {display_name(act) or 'internal'}")
    finally:
        refresh()  # what was moved before the failure stays recorded
    if kept:
        die("backup sudah tersalin dan terverifikasi, tetapi sumbernya tidak bisa dihapus: " + ", ".join(kept))
    print(f"OK: {len(plan)} backup dipindahkan ({need // (1024 * 1024)} MB), checksum terverifikasi sebelum sumber dihapus")


def forget(loc):
    """Forget a location whose disk is no longer used: delete its rows from the catalog. Does NOT touch the content of the disk. Only a location that is not
    mounted and not the active one (a mounted one would come back by itself, so forgetting it is pointless)."""
    if loc == INTERNAL or not valid_loc(loc):
        die("lokasi tidak valid atau disk internal tidak bisa dilupakan")
    if loc == active():
        die("lokasi aktif tidak bisa dilupakan; pilih lokasi lain dulu")
    if is_mounted(loc):
        die("disk sedang terpasang; hanya lokasi yang tidak terpasang yang bisa dilupakan")
    cat = load_catalog()
    keep = [i for i in cat["items"] if i["loc"] != loc]
    n = len(cat["items"]) - len(keep)
    if n == 0:
        die("lokasi itu tidak ada di katalog")
    cat["items"] = keep
    save_catalog(cat)
    return n


def cmd(a):
    if a.lact == "list":
        print(json.dumps({"active": active(), "locations": locations(), "backups": len(load_catalog()["items"])}))  # no refresh: the panel calls this every 10 s, do not wake up the external disk
    elif a.lact == "set":
        r = set_location(a.loc)
        print(f"OK: lokasi backup = {r['active']}." + (" Salinan offsite lama dimatikan (satu lokasi)." if r["cleared_offsite"] else ""))
    elif a.lact == "move":
        move(a.names, a.src or ())
    elif a.lact == "forget":
        print(f"OK: {forget(a.loc)} backup dilupakan dari katalog (isi disk tidak disentuh)")
