"""lab docker location: di disk mana data Docker (disk data VM Colima) disimpan, dan memindahkannya.

Yang dipindah hanya folder disk data Colima (`~/.colima/_lima/_disks/colima`, berisi `datadisk`: image, container, volume).
Disk boot VM dan konfigurasi Colima tetap di internal. Program Homebrew dan database native tidak pernah dipindah.

Urutan `move` (tiap langkah dicek, tidak ada yang dihapus):
  1. validasi tujuan: Internal, atau disk eksternal yang sedang terpasang, APFS, bisa ditulis, ruang cukup;
  2. hentikan Docker bila sedang berjalan (cara yang sama dengan tombol Stop panel);
  3. salin ke folder sementara di tujuan, bandingkan per byte (`cmp`), lalu ganti nama ke nama akhirnya;
  4. alihkan: `_disks/colima` menjadi symlink ke tujuan (eksternal) atau folder asli (internal), dalam satu langkah;
     lokasi lama TIDAK dihapus, dicatat sebagai cadangan di ~/.config/macminiops/docker-location.json;
  5. nyalakan Docker lagi bila tadi berjalan dan pastikan container yang tadi jalan jalan lagi.
     Bila Docker gagal menyala, pengalihan dibatalkan (kembali ke lokasi lama) dan Docker dinyalakan dari sana.
Cadangan hanya dihapus lewat `lab docker location forget-backup` (panel meminta konfirmasi).

`_disks/colima` tidak boleh hilang sesaat pun: tanpa itu Colima membuat disk data baru yang KOSONG, dan LaunchAgent-nya bisa menyalakannya sendiri.
Rencananya dicatat (`pending`) sebelum menyalin, jadi perintah yang mati di tengah dirapikan oleh pemindahan berikutnya.

ExFAT/FAT tidak diterima: disk VM butuh file sparse dan izin POSIX. Disk eksternal juga harus terpasang sebelum Docker
dinyalakan (dijaga oleh `datadisk_problem` di `lab service start` dan pembungkus LaunchAgent), dan macOS meminta izin
"Removable Volumes" untuk colima saat pertama kali membacanya.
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

from labcli.core import HOME, die

DISKS = HOME / ".colima/_lima/_disks"
LINK = DISKS / "colima"
STATE = HOME / ".config/macminiops/docker-location.json"
EXT_SUBDIR = "colima/_disks/colima"
OK_FS = {"apfs"}
HEADROOM = 2 * 1000**3


def _fail(e):
    raise e


def _alloc(d, strict=False):
    """Byte terpakai nyata (blok) semua file di folder disk data. Folder tidak ada = 0; `strict`: folder yang tidak terbaca melempar OSError."""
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
    """Lokasi sekarang: {kind: internal|external|missing|broken, path, mount, name}."""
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
    """Alasan Docker TIDAK boleh dinyalakan sekarang, atau "" bila aman.

    Bila disk data Colima adalah symlink ke disk eksternal yang belum terpasang, `colima start` tetap menyalakan VM tanpa
    disk datanya dan memperbesar disk boot VM; setelah disk eksternal terpasang setiap start gagal ("disk shrinking is not
    supported"). Nama disk dibaca dari target symlink, tidak ditulis mati. Disk data internal (folder biasa) atau belum ada
    (Colima belum pernah dinyalakan) selalu boleh."""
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
            # Kedua pesan ini terdaftar di katalog galat (internal/core/errtexts.go) supaya UI menerjemahkannya: ubah bersama.
            disk = rel.parts[0]
            return (
                f"disk eksternal '{disk}' yang menyimpan data Docker belum terpasang ({vol}). "
                "Docker tidak dinyalakan supaya Colima tidak berjalan tanpa disk datanya. Pasang disk itu dulu, lalu nyalakan Docker lagi"
            )
    if not target.is_dir():
        return f"folder data Docker tidak ditemukan: {target}. Docker tidak dinyalakan; periksa disk tempat data Docker (lab docker location status)"
    return ""


def candidates(vols, need, cur):
    """Tujuan yang bisa dipilih. Tiap entri punya ok + kode alasan bila tidak bisa (current|fs|readonly|space), ditampilkan, bukan disembunyikan."""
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
    """Ciri disk data (ukuran dan waktu ubah; salinan cp -p sama). Nama disk bukan identitas: folder di disk lain yang bernama sama bukan milik kita."""
    try:
        st = (Path(d) / "datadisk").stat()
        return [st.st_size, int(st.st_mtime)]
    except OSError:
        return None


def backup_info(st, cur):
    """Cadangan yang tercatat dan masih ada. Tidak pernah sama dengan lokasi aktif."""
    b = st.get("backup")
    if not isinstance(b, str) or not b or (st.get("pending") and cur["path"] != st.get("to")):  # terputus sebelum dialihkan: belum ada cadangan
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
    """Docker yang macet BUKAN Docker yang mati: VM-nya masih membuka disk data, jadi jangan disalin atau dilepas."""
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
    """Nyalakan/hentikan Docker lewat jalur yang sama dengan tombol panel. Galat dikembalikan, bukan menghentikan program. Keluarannya ditampung:
    panel yang dimuat ulang menutup pipanya, dan print di dalamnya tidak boleh memutus pemindahan."""
    from labcli.services import service

    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            service(argparse.Namespace(act=act, id="docker"))
        return ""
    except SystemExit:
        why = out.getvalue().strip().splitlines()
        return f"gagal {act} Docker: " + (why[-1].removeprefix("lab: ") if why else "tanpa keterangan")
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
    """Buang salinan kita sendiri: folder, atau tautan sisa pengalihan."""
    if p.is_symlink():
        p.unlink()
    elif p.exists():
        shutil.rmtree(p, ignore_errors=True)


def _swap(a, b):
    """Tukar dua nama dalam satu langkah (RENAME_SWAP, APFS): tidak ada saat di mana salah satunya hilang."""
    f = getattr(ctypes.CDLL(None), "renamex_np", None)
    if f and f(os.fsencode(a), os.fsencode(b), ctypes.c_uint(2)) == 0:
        return
    tmp = a.with_name(a.name + ".tukar")  # sistem berkas tanpa penukaran: tiga langkah biasa
    a.rename(tmp)
    try:
        b.rename(a)
    except OSError:
        tmp.rename(a)
        raise
    tmp.rename(b)


def _relink(new, park=None):
    """Jadikan `new` lokasi aktif: folder di _disks menjadi LINK itu sendiri, folder di disk lain ditunjuk LINK. Folder data yang tadinya menempati LINK
    pindah ke `park`."""
    if new.parent == DISKS:
        _swap(LINK, new)
        new.unlink()  # sekarang berisi tautan lama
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
    """Rapikan pemindahan yang mati di tengah, lalu kembalikan catatannya. Salinan yang belum pernah dipakai dibuang; yang sudah dialihkan tinggal dicatat."""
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
    """Sebab pemindahan dibatalkan sebelum dialihkan."""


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
        die("masih ada cadangan dari pemindahan sebelumnya; hapus atau simpan di tempat lain dulu (lab docker location forget-backup)")

    final = DISKS / "colima.new" if a.target == "internal" else Path(a.target) / EXT_SUBDIR
    if os.path.lexists(final):
        die(f"folder tujuan sudah ada: {final}. Pindahkan atau hapus dulu agar tidak tertimpa")
    work = final.with_name(final.name + ".partial")
    try:  # sebelum Docker dihentikan: macOS bisa menolak disk eksternal walau izin berkasnya benar
        work.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=work.parent):
            pass
        _drop(work)  # sisa salinan setengah jadi milik perintah ini sendiri, tidak pernah dipakai Docker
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
            # Lima menandai disk yang sedang dipakai VM; menyalin disk yang masih terbuka menghasilkan salinan rusak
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
        # Batalkan pengalihan: kembali ke lokasi lama yang utuh, lalu nyalakan dari sana. Dihentikan dulu, karena launchd masih mencoba dengan salinan baru.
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
