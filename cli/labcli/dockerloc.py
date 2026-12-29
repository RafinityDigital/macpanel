"""macpanel docker location: on which disk the Docker data (the data disk of the Colima VM) is stored, and moving it.

Only the folder of the Colima data disk is moved (`~/.colima/_lima/_disks/colima`, with the `datadisk`: images, containers, volumes).
The boot disk of the VM and the Colima configuration stay on the internal disk. Homebrew programs and native databases are never moved.

Order of `move` (every step is checked, nothing is deleted):
  1. validate the target: Internal, or an external disk that is mounted now, APFS, writable, with enough space;
  2. stop Docker when it is running (the same way as the Stop button of the panel);
  3. copy to a temporary folder on the target, compare byte by byte (`cmp`), then rename it to its final name;
  4. switch over: `_disks/colima` becomes a symlink to the target (external) or the real folder (internal), in one step;
     the old location is NOT deleted, it is recorded as a backup in ~/.config/macminiops/docker-location.json;
  5. start Docker again when it was running before and make sure that the containers that were running run again.
     When Docker does not start, the switch is undone (back to the old location) and Docker is started from there.
The backup is only deleted by `macpanel docker location forget-backup` (the panel asks for confirmation).

`_disks/colima` must not be missing for a single moment: without it Colima creates a new, EMPTY data disk, and its LaunchAgent may start it by itself.
The plan is recorded (`pending`) before the copy, so a command that dies halfway is tidied up by the next move.

ExFAT/FAT is not accepted: the VM disk needs sparse files and POSIX permissions. The external disk must also be mounted before Docker is started
(guarded by `datadisk_problem` in `macpanel service start` and by the wrapper of the LaunchAgent), and macOS asks for the "Removable Volumes" permission for
colima the first time it reads the disk.
"""

import argparse
import contextlib
import ctypes
import io
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from labcli.core import HOME, PROG, die

DISKS = HOME / ".colima/_lima/_disks"
LINK = DISKS / "colima"
STATE = HOME / ".config/macminiops/docker-location.json"
EXT_SUBDIR = "colima/_disks/colima"
OK_FS = {"apfs"}
HEADROOM = 2 * 1000**3


def _fail(e):
    raise e


def _alloc(d, strict=False):
    """Bytes really in use (blocks) by all files in the data disk folder. No folder = 0; `strict`: a folder that is not readable raises OSError."""
    total = 0
    for root, _dirs, files in os.walk(d, onerror=_fail if strict else None):
        for f in files:
            try:
                total += os.lstat(os.path.join(root, f)).st_blocks * 512
            except OSError:
                pass
    return total


def _mount_of(path, vols):
    best = None
    for v in vols:
        m = v.get("mount") or ""
        if m and (str(path) == m or str(path).startswith(m.rstrip("/") + "/")) and (best is None or len(m) > len(best["mount"])):
            best = v
    return best


def current(vols, link=None):
    """The current location: {kind: internal|external|missing|broken, path, mount, name}."""
    link = LINK if link is None else link
    if link.is_symlink():
        target = Path(os.readlink(link))
        if not target.is_absolute():
            target = (link.parent / target).resolve()
        v = _mount_of(target, vols)
        ok = target.is_dir()
        return {
            "kind": "external" if ok else "broken",
            "path": str(target),
            "mount": v["mount"] if v else None,
            "name": v["name"] if v else None,
        }
    if link.is_dir():
        return {"kind": "internal", "path": str(link), "mount": None, "name": "Internal"}
    return {"kind": "missing", "path": str(link), "mount": None, "name": None}


VOLUMES = Path("/Volumes")


def datadisk_problem(link=None, ismount=None):
    """The reason why Docker must NOT be started now, or "" when it is safe.

    When the Colima data disk is a symlink to an external disk that is not mounted, `colima start` still starts the VM without its data disk and enlarges
    the boot disk of the VM; once the external disk is mounted, every start fails ("disk shrinking is not supported"). The name of the disk is read from
    the target of the symlink, not hard-coded. An internal data disk (an ordinary folder) or none yet (Colima was never started) is always allowed."""
    link = LINK if link is None else link
    if not link.is_symlink():
        return ""
    raw = os.readlink(link)
    target = Path(raw) if os.path.isabs(raw) else link.parent / raw
    try:
        rel = target.relative_to(VOLUMES)
    except ValueError:
        rel = None
    if rel is not None and rel.parts:
        vol = VOLUMES / rel.parts[0]
        if not (ismount or os.path.ismount)(str(vol)):
            # Both messages are listed in the error catalog (internal/core/errtexts.go) so that the UI can translate them: change them together.
            disk = rel.parts[0]
            return (
                f"disk eksternal '{disk}' yang menyimpan data Docker belum terpasang ({vol}). "
                "Docker tidak dinyalakan supaya Colima tidak berjalan tanpa disk datanya. Pasang disk itu dulu, lalu nyalakan Docker lagi"
            )
    if not target.is_dir():
        return f"folder data Docker tidak ditemukan: {target}. Docker tidak dinyalakan; periksa disk tempat data Docker (macpanel docker location status)"
    return ""


def candidates(vols, need, cur):
    """Targets that can be chosen. Every entry has ok + a reason code when it cannot be chosen (current|fs|readonly|space); it is shown, not hidden."""
    iv = next((v for v in vols if v.get("kind") == "internal"), {})
    ifree = iv.get("free") if isinstance(iv.get("free"), int) else None
    ireason = "current" if cur["kind"] == "internal" else "space" if ifree is not None and ifree < need + HEADROOM else ""
    out = [{"target": "internal", "name": "Internal", "fs": "apfs", "free": ifree, "ok": not ireason, "reason": ireason}]
    for v in vols:
        if v.get("kind") != "external":
            continue
        reason = ""
        if cur["kind"] == "external" and cur.get("mount") == v["mount"]:
            reason = "current"
        elif (v.get("fs") or "").lower() not in OK_FS:
            reason = "fs"
        elif v.get("readonly"):
            reason = "readonly"
        elif isinstance(v.get("free"), int) and v["free"] < need + HEADROOM:
            reason = "space"
        out.append({"target": v["mount"], "name": v["name"], "fs": v.get("fs"), "free": v.get("free"), "ok": not reason, "reason": reason})
    return out


def load_state(p=None):
    try:
        d = json.loads(Path(p or STATE).read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(d, p=None):
    p = Path(p or STATE)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d))
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)


def _sig(d):
    """Signature of the data disk (size and modification time; a cp -p copy has the same one). The name of a disk is not an identity: a folder on another disk
    with the same name does not belong to the panel."""
    try:
        st = (Path(d) / "datadisk").stat()
        return [st.st_size, int(st.st_mtime)]
    except OSError:
        return None


def backup_info(st, cur):
    """The backup that is recorded and still exists. Never the same as the active location."""
    b = st.get("backup")
    if not isinstance(b, str) or not b or (st.get("pending") and cur["path"] != st.get("to")):  # interrupted before the switch: there is no backup yet
        return None
    p = Path(b)
    if p.is_symlink() or not p.is_dir() or not (p / "datadisk").exists() or (st.get("sig") and _sig(p) != st["sig"]):
        return None
    try:
        if p.resolve() == Path(cur["path"]).resolve():
            return None
    except OSError:
        return None
    return {"path": b, "bytes": _alloc(p), "at": st.get("at")}


def _vols():
    from labcli.volumes import collect

    return collect()


def _docker_running():
    """A stuck Docker is NOT a stopped Docker: its VM still has the data disk open, so do not copy or unmount it."""
    from labcli.docker import ping

    st = ping()
    if st == "stuck":
        raise OSError("Docker tidak menjawab")
    return st == "up"


def _containers():
    from labcli.docker import dk

    r = dk("ps", "--format", "{{.Names}}", timeout=20)
    return sorted(x for x in r.stdout.split() if x) if r.returncode == 0 else []


def _svc(act):
    """Start/stop Docker by the same path as the button of the panel. An error is returned and does not end the program. The output is captured: a panel that
    is reloaded closes its pipe, and a print in there must not cut off the move."""
    from labcli.services import service

    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            service(argparse.Namespace(act=act, id="docker"))
        return ""
    except SystemExit:
        why = out.getvalue().strip().splitlines()
        return f"gagal {act} Docker: " + (why[-1].removeprefix(f"{PROG}: ") if why else "tanpa keterangan")
    except (OSError, subprocess.SubprocessError) as e:
        return f"gagal {act} Docker: {e}"


def status(a=None):
    from labcli.docker import ping

    vols = _vols()
    cur = current(vols)
    need = _alloc(Path(cur["path"])) if cur["kind"] in ("internal", "external") else 0
    out = {
        "current": cur,
        "bytes": need,
        "running": ping() != "down",
        "candidates": candidates(vols, need, cur),
        "backup": backup_info(load_state(), cur),
    }
    print(json.dumps(out))


def _say(msg):
    with contextlib.suppress(OSError, ValueError):
        print(msg, flush=True)


def _step(n, msg):
    _say(f"[{n}/5] {msg}")


def _drop(p):
    """Remove a copy that was made here: a folder, or a link left over from the switch."""
    if p.is_symlink():
        p.unlink()
    elif p.exists():
        shutil.rmtree(p, ignore_errors=True)


def _swap(a, b):
    """Swap two names in one step (RENAME_SWAP, APFS): there is no moment in which one of them is missing."""
    f = getattr(ctypes.CDLL(None), "renamex_np", None)
    if f and f(os.fsencode(a), os.fsencode(b), ctypes.c_uint(2)) == 0:
        return
    tmp = a.with_name(a.name + ".tukar")  # file system without a swap: three ordinary steps
    a.rename(tmp)
    try:
        b.rename(a)
    except OSError:
        tmp.rename(a)
        raise
    tmp.rename(b)


def _relink(new, park=None):
    """Make `new` the active location: a folder in _disks becomes LINK itself, a folder on another disk is what LINK points to. The data folder that was at
    LINK moves to `park`."""
    if new.parent == DISKS:
        _swap(LINK, new)
        new.unlink()  # now holds the old link
    elif LINK.is_symlink():
        tmp = DISKS / "colima.link"
        tmp.unlink(missing_ok=True)
        tmp.symlink_to(new)
        os.replace(tmp, LINK)
    else:
        park.symlink_to(new)
        try:
            _swap(LINK, park)
        except OSError:
            park.unlink()
            raise


def _settle(cur):
    """Tidy up a move that died halfway and return the record. A copy that was never used is removed; one already switched over only has to be recorded."""
    st = load_state()
    p = st.pop("pending", None)
    if not p:
        return st
    if cur["path"] == st.get("to"):
        if Path(p).is_symlink():
            Path(p).unlink()
    else:
        _drop(Path(p + ".partial"))
        if _sig(p) == st.get("sig"):
            _drop(Path(p))
        if Path(st.get("backup", "")).is_symlink():
            Path(st["backup"]).unlink()
        st = {}
    save_state(st)
    return st


class _Stop(Exception):
    """The reason why the move was canceled before the switch."""


def _copy(src, work):
    r = subprocess.run(["/bin/cp", "-pR", str(src), str(work)], capture_output=True, text=True)
    if r.returncode:
        raise _Stop(f"salin gagal: {(r.stderr or '').strip()[-200:]}")
    for f in sorted(p for p in src.rglob("*") if p.is_file()):
        rel = f.relative_to(src)
        if subprocess.run(["/usr/bin/cmp", "-s", str(f), str(work / rel)]).returncode:
            raise _Stop(f"salinan {rel} tidak identik")


def move(a):
    from labcli.dbswitch import unbroken

    with unbroken():
        _move(a)


def _move(a):
    from labcli.dbswitch import no_interrupts

    vols = _vols()
    cur = current(vols)
    if cur["kind"] not in ("internal", "external"):
        die(f"lokasi data Docker sekarang tidak terbaca ({cur['kind']}: {cur['path']}); periksa dulu, tidak ada yang diubah")
    src = Path(cur["path"])
    try:
        need = _alloc(src, strict=True)
    except OSError as e:
        die(f"data Docker di {src} tidak terbaca ({e.strerror or e}); tidak ada yang diubah")
    c = next((x for x in candidates(vols, need, cur) if x["target"] == a.target), None)
    if not c:
        die("tujuan bukan Internal atau disk eksternal yang sedang terpasang")
    if not c["ok"]:
        why = {"current": "itu lokasi sekarang", "fs": "disk VM butuh APFS", "readonly": "disk hanya bisa dibaca", "space": "ruang kosong tidak cukup"}
        die(f"tidak bisa pindah ke {c['name']}: {why.get(c['reason'], c['reason'])}")
    if backup_info(_settle(cur), cur):
        die("masih ada cadangan dari pemindahan sebelumnya; hapus atau simpan di tempat lain dulu (macpanel docker location forget-backup)")

    final = DISKS / "colima.new" if a.target == "internal" else Path(a.target) / EXT_SUBDIR
    if os.path.lexists(final):
        die(f"folder tujuan sudah ada: {final}. Pindahkan atau hapus dulu agar tidak tertimpa")
    work = final.with_name(final.name + ".partial")
    try:  # before Docker is stopped: macOS can refuse an external disk even when its file permissions are right
        work.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=work.parent):
            pass
        _drop(work)  # half-finished copy left over from this command itself, never used by Docker
        was_running = _docker_running()
    except (OSError, subprocess.SubprocessError) as e:
        die(f"tujuan {c['name']} tidak bisa ditulis atau Docker tidak menjawab ({getattr(e, 'strerror', None) or e}); Docker tidak dihentikan dan tidak ada yang diubah")
    before = _containers() if was_running else []
    start = lambda: _svc("start") if was_running else ""

    _step(1, f"tujuan {c['name']} siap; data {need / 1e9:.1f} GB")
    backup = DISKS / f"colima.bak-{time.strftime('%Y%m%d-%H%M%S')}" if cur["kind"] == "internal" else src
    try:
        if was_running:
            _step(2, "menghentikan Docker")
            err = _svc("stop")
            if err:
                raise _Stop(err)
        else:
            _step(2, "Docker sudah berhenti")
        if (src / "in_use_by").is_symlink():
            # Lima marks a disk that a VM is using; copying a disk that is still open gives a damaged copy
            raise _Stop("disk data masih dipakai VM (in_use_by); pastikan Docker benar-benar berhenti lalu coba lagi")
        save_state(dict(pending=str(final), sig=_sig(src), backup=str(backup), at=int(time.time()), to=str(LINK if a.target == "internal" else final), **{"from": cur["path"]}))
        _step(3, "menyalin dan membandingkan per byte (bisa beberapa menit di disk USB)")
        _copy(src, work)
        _step(4, "mengalihkan Docker ke lokasi baru (lokasi lama disimpan sebagai cadangan)")
        work.rename(final)
        no_interrupts()
        _relink(final, backup)
    except (Exception, KeyboardInterrupt) as e:
        no_interrupts()
        with contextlib.suppress(OSError):
            _drop(work)
            _settle(cur)
        err = start()
        why = str(e) if isinstance(e, _Stop) else "dihentikan" if isinstance(e, KeyboardInterrupt) else f"pengalihan gagal ({getattr(e, 'strerror', None) or e})"
        die(f"{why}. Dibatalkan, lokasi lama tetap dipakai" + (f"; Docker BELUM berjalan: {err}" if err else ""))
    st = load_state()
    del st["pending"]
    save_state(st)

    if not was_running:
        _step(5, "Docker dibiarkan mati seperti sebelumnya")
        _say(f"OK: data Docker sekarang di {c['name']}")
        return
    _step(5, "menyalakan Docker dari lokasi baru")
    err = start()
    if err:
        # Undo the switch: back to the old, intact location, then start from there. Stopped first, because launchd is still trying with the new copy.
        _svc("stop")
        _relink(backup, final)
        save_state({"backup": str(final), "sig": _sig(final), "at": int(time.time()), "from": str(final), "to": cur["path"], "failed": True})
        hint = " Bila tujuan disk eksternal, macOS mungkin menunggu izin Removable Volumes untuk colima di layar Mac." if a.target != "internal" else ""
        again = start()
        tail = f" Docker BELUM berjalan dari lokasi lama: {again}." if again else ""
        die(f"Docker gagal menyala dari {c['name']}; dikembalikan ke lokasi lama. Salinan baru disimpan sebagai cadangan.{tail}{hint}")
    after = _containers()
    missing = [x for x in before if x not in after]
    if missing:
        _say(f"PERHATIAN: container yang tadi berjalan belum naik: {', '.join(missing)}")
    _say(f"OK: data Docker sekarang di {c['name']}; {len(after)} container berjalan")


def forget_backup(a):
    vols = _vols()
    cur = current(vols)
    b = backup_info(_settle(cur), cur)
    if not b:
        die("tidak ada cadangan lokasi data Docker yang tercatat")
    if cur["kind"] not in ("internal", "external") or not (Path(cur["path"]) / "datadisk").exists():
        die("lokasi aktif tidak terbaca; cadangan tidak dihapus")
    try:
        shutil.rmtree(b["path"])
    except OSError as e:
        die(f"cadangan belum terhapus seluruhnya ({e.strerror or e}): {b['path']}")
    st = load_state()
    for k in ("backup", "sig"):
        st.pop(k, None)
    save_state(st)
    print(f"OK: cadangan dihapus ({b['bytes'] / 1e9:.1f} GB)")


def location(a):
    if a.lact == "status":
        return status(a)
    if a.lact == "move":
        return move(a)
    return forget_backup(a)
