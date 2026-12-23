"""lab docker location: di disk mana data Docker (disk data VM Colima) disimpan, dan memindahkannya.

Yang dipindah hanya folder disk data Colima (`~/.colima/_lima/_disks/colima`, berisi `datadisk`: image, container, volume).
Disk boot VM dan konfigurasi Colima tetap di internal. Program Homebrew dan database native tidak pernah dipindah.

Urutan `move` (tiap langkah dicek, tidak ada yang dihapus):
  1. validasi tujuan: Internal, atau disk eksternal yang sedang terpasang, APFS, bisa ditulis, ruang cukup;
  2. hentikan Docker bila sedang berjalan (cara yang sama dengan tombol Stop panel);
  3. salin ke folder sementara di tujuan, bandingkan per byte (`cmp`), lalu ganti nama ke nama akhirnya;
  4. alihkan: `_disks/colima` menjadi symlink ke tujuan (eksternal) atau folder asli (internal);
     lokasi lama TIDAK dihapus, dicatat sebagai cadangan di ~/.config/macminiops/docker-location.json;
  5. nyalakan Docker lagi bila tadi berjalan dan pastikan container yang tadi jalan jalan lagi.
     Bila Docker gagal menyala, pengalihan dibatalkan (kembali ke lokasi lama) dan Docker dinyalakan dari sana.
Cadangan hanya dihapus lewat `lab docker location forget-backup` (panel meminta konfirmasi).

ExFAT/FAT tidak diterima: disk VM butuh file sparse dan izin POSIX. Disk eksternal juga harus terpasang sebelum Docker
dinyalakan (dijaga oleh `datadisk_problem` di `lab service start` dan pembungkus LaunchAgent), dan macOS meminta izin
"Removable Volumes" untuk colima saat pertama kali membacanya.
"""

import argparse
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


def _alloc(d):
    """Byte terpakai nyata (blok) semua file di folder disk data. Folder tidak ada = 0."""
    total = 0
    for root, _dirs, files in os.walk(d):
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


def backup_info(st, cur):
    """Cadangan yang tercatat dan masih ada. Tidak pernah sama dengan lokasi aktif."""
    b = st.get("backup")
    if not isinstance(b, str) or not b:
        return None
    p = Path(b)
    if not p.is_dir() or not (p / "datadisk").exists():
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
    from labcli.docker import running

    return running()


def _containers():
    from labcli.docker import dk

    r = dk("ps", "--format", "{{.Names}}", timeout=20)
    return sorted(x for x in r.stdout.split() if x) if r.returncode == 0 else []


def _svc(act):
    """Nyalakan/hentikan Docker lewat jalur yang sama dengan tombol panel. Galat dikembalikan, bukan menghentikan program."""
    from labcli.services import service

    try:
        service(argparse.Namespace(act=act, id="docker"))
        return ""
    except SystemExit as e:
        return f"gagal {act} Docker (kode {e.code})"


def status(a=None):
    vols = _vols()
    cur = current(vols)
    need = _alloc(Path(cur["path"])) if cur["kind"] in ("internal", "external") else 0
    out = {
        "current": cur,
        "bytes": need,
        "running": _docker_running() if Path("/opt/homebrew/bin/docker").exists() else False,
        "candidates": candidates(vols, need, cur),
        "backup": backup_info(load_state(), cur),
    }
    print(json.dumps(out))


def _step(n, msg):
    print(f"[{n}/5] {msg}", flush=True)


def move(a):
    vols = _vols()
    cur = current(vols)
    if cur["kind"] not in ("internal", "external"):
        die(f"lokasi data Docker sekarang tidak terbaca ({cur['kind']}: {cur['path']}); periksa dulu, tidak ada yang diubah")
    src = Path(cur["path"])
    need = _alloc(src)
    c = next((x for x in candidates(vols, need, cur) if x["target"] == a.target), None)
    if not c:
        die("tujuan bukan Internal atau disk eksternal yang sedang terpasang")
    if not c["ok"]:
        why = {"current": "itu lokasi sekarang", "fs": "disk VM butuh APFS", "readonly": "disk hanya bisa dibaca", "space": "ruang kosong tidak cukup"}
        die(f"tidak bisa pindah ke {c['name']}: {why.get(c['reason'], c['reason'])}")
    st = load_state()
    if backup_info(st, cur):
        die("masih ada cadangan dari pemindahan sebelumnya; hapus atau simpan di tempat lain dulu (lab docker location forget-backup)")

    if a.target == "internal":
        final = DISKS / f"colima.new-{int(time.time())}"
    else:
        final = Path(a.target) / EXT_SUBDIR
        if final.exists() or final.is_symlink():
            die(f"folder tujuan sudah ada: {final}. Pindahkan atau hapus dulu agar tidak tertimpa")
    work = final.with_name(final.name + ".partial")
    try:  # sebelum Docker dihentikan: macOS bisa menolak disk eksternal walau izin berkasnya benar
        work.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=work.parent):
            pass
    except OSError as e:
        die(f"tujuan {c['name']} tidak bisa ditulis ({e.strerror or e}); Docker tidak dihentikan dan tidak ada yang diubah")
    if work.exists():
        shutil.rmtree(work)  # sisa salinan setengah jadi milik perintah ini sendiri, tidak pernah dipakai Docker
    was_running = _docker_running()
    before = _containers() if was_running else []

    _step(1, f"tujuan {c['name']} siap; data {need / 1e9:.1f} GB")
    if was_running:
        _step(2, "menghentikan Docker")
        err = _svc("stop")
        if err:
            die(err + "; tidak ada yang diubah")
    else:
        _step(2, "Docker sudah berhenti")

    if (src / "in_use_by").is_symlink():
        # Lima menandai disk yang sedang dipakai VM; menyalin disk yang masih terbuka menghasilkan salinan rusak
        if was_running:
            _svc("start")
        die("disk data masih dipakai VM (in_use_by); pastikan Docker benar-benar berhenti lalu coba lagi")
    _step(3, "menyalin dan membandingkan per byte (bisa beberapa menit di disk USB)")
    r = subprocess.run(["/bin/cp", "-pR", str(src), str(work)], capture_output=True, text=True)
    if r.returncode:
        shutil.rmtree(work, ignore_errors=True)
        if was_running:
            _svc("start")
        die(f"salin gagal: {(r.stderr or '').strip()[-200:]}; lokasi lama tetap dipakai")
    for f in sorted(p for p in src.rglob("*") if p.is_file()):
        rel = f.relative_to(src)
        if subprocess.run(["/usr/bin/cmp", "-s", str(f), str(work / rel)]).returncode:
            shutil.rmtree(work, ignore_errors=True)
            if was_running:
                _svc("start")
            die(f"salinan {rel} tidak identik; dibatalkan, lokasi lama tetap dipakai")

    _step(4, "mengalihkan Docker ke lokasi baru (lokasi lama disimpan sebagai cadangan)")
    backup = DISKS / f"colima.bak-{time.strftime('%Y%m%d-%H%M%S')}" if cur["kind"] == "internal" else src
    new_path = LINK if a.target == "internal" else final
    try:
        work.rename(final)
        if cur["kind"] == "internal":
            LINK.rename(backup)
        else:
            LINK.unlink()
        if a.target == "internal":
            final.rename(LINK)
        else:
            LINK.symlink_to(final)
    except OSError as e:
        # Tanpa LINK, Colima membuat disk data baru yang kosong saat dinyalakan: kembalikan dulu.
        if not os.path.lexists(LINK):
            if cur["kind"] == "internal":
                backup.rename(LINK)
            else:
                LINK.symlink_to(src)
        if was_running:
            _svc("start")
        die(f"pengalihan gagal ({e.strerror or e}); lokasi lama tetap dipakai. Salinan baru ada di {final if final.exists() else work}")
    save_state({"backup": str(backup), "at": int(time.time()), "from": cur["path"], "to": str(new_path)})

    if not was_running:
        _step(5, "Docker dibiarkan mati seperti sebelumnya")
        print(f"OK: data Docker sekarang di {c['name']}")
        return
    _step(5, "menyalakan Docker dari lokasi baru")
    err = _svc("start")
    after = _containers() if not err else []
    missing = [x for x in before if x not in after]
    if err:
        # batalkan pengalihan: kembali ke lokasi lama yang utuh, lalu nyalakan dari sana
        if LINK.is_symlink():
            LINK.unlink()
        elif a.target == "internal":
            LINK.rename(final)
        if cur["kind"] == "internal":
            backup.rename(LINK)
        else:
            LINK.symlink_to(backup)
        save_state({"backup": str(final), "at": int(time.time()), "from": str(final), "to": cur["path"], "failed": True})
        _svc("start")
        hint = " Bila tujuan disk eksternal, macOS mungkin menunggu izin Removable Volumes untuk colima di layar Mac." if a.target != "internal" else ""
        die(f"Docker gagal menyala dari {c['name']}; dikembalikan ke lokasi lama. Salinan baru disimpan sebagai cadangan.{hint}")
    if missing:
        print(f"PERHATIAN: container yang tadi berjalan belum naik: {', '.join(missing)}")
    print(f"OK: data Docker sekarang di {c['name']}; {len(after)} container berjalan")


def forget_backup(a):
    vols = _vols()
    cur = current(vols)
    b = backup_info(load_state(), cur)
    if not b:
        die("tidak ada cadangan lokasi data Docker yang tercatat")
    if cur["kind"] not in ("internal", "external") or not (Path(cur["path"]) / "datadisk").exists():
        die("lokasi aktif tidak terbaca; cadangan tidak dihapus")
    shutil.rmtree(b["path"])
    st = load_state()
    st.pop("backup", None)
    save_state(st)
    print(f"OK: cadangan dihapus ({b['bytes'] / 1e9:.1f} GB)")


def location(a):
    if a.lact == "status":
        return status(a)
    if a.lact == "move":
        return move(a)
    return forget_backup(a)
