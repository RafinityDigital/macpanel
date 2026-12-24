"""lab clean apps: hapus aplikasi macOS milik pengguna ke Tempat Sampah beserta sisa yang aman, tanpa sudo.

Prinsip (fail-closed: tidak yakin = tidak ditawarkan):
- Hanya `*.app` tingkat atas di /Applications dan ~/Applications. Bundle id dibaca dari Info.plist; plist rusak = "unknown", terkunci.
- Terkunci: bukan milik pengguna atau folder induk tak bisa ditulis ("root", butuh sudo), `com.apple.*`, aplikasi yang dipakai mesin ini
  (Hermes, RustDesk, Tailscale, Cloudflare), aplikasi yang dipasang lewat Homebrew ("cask": dihapus lewat Sistem > Paket), aplikasi yang sedang
  berjalan, atau daftar proses tak terbaca.
- Dipindah ke Tempat Sampah (rename, tanpa hapus permanen): aplikasinya dan sisa yang bisa dibuat ulang (Caches, Saved Application State,
  HTTPStorages, WebKit) milik bundle id itu. Dipertahankan dan hanya dilaporkan: Application Support, Preferences, Containers, LaunchAgent
  berlabel sama (data/pengaturan pribadi).
- Klien hanya mengirim id (`ap:<12 hex>`, hash jalur). `remove` memindai ulang dan mengecek ulang tepat sebelum bertindak.
"""

import hashlib
import json
import os
import plistlib
import re
import subprocess
import time
from pathlib import Path

from labcli import clean
from labcli.core import HOME

APPS_FILE = HOME / ".config/macminiops/clean-apps.json"
# Kode alasan-dilewati bila status bukan ok (dijaga tes terhadap SKIP_CODES di UI).
APP_SKIP = {"unknown": "app_unknown", "protected": "app_protected", "cask": "app_cask", "root": "app_root", "procs": "app_procs", "running": "app_running"}
CASK_WHY = "dipasang lewat Homebrew; hapus di Sistem > Paket"
CASKROOM = Path("/opt/homebrew/Caskroom")
ID_RE = re.compile(r"^ap:[0-9a-f]{12}\Z")
BID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,149}\Z")
PROTECTED_PREFIXES = ("com.apple.", "com.nousresearch.hermes", "com.carriez.rustdesk", "io.tailscale.", "com.cloudflare.")
APP_DIRS = ("/Applications", "~/Applications")
MAX_ROWS = 200
TRASH_LEFTOVERS = (
    ("caches", "Library/Caches", "{b}"),
    ("saved_state", "Library/Saved Application State", "{b}.savedState"),
    ("http_storage", "Library/HTTPStorages", "{b}"),
    ("webkit", "Library/WebKit", "{b}"),
)
KEEP_LEFTOVERS = (
    ("app_support_id", "Library/Application Support", "{b}"),
    ("app_support_name", "Library/Application Support", "{n}"),
    ("preferences", "Library/Preferences", "{b}.plist"),
    ("containers", "Library/Containers", "{b}"),
)


def _id(path):
    return "ap:" + hashlib.sha1(str(path).encode()).hexdigest()[:12]


def _disp(p, home):
    s = str(p)
    h = str(home)
    return "~" + s[len(h) :] if s == h or s.startswith(h + os.sep) else s


def _clean_name(s):
    return "".join(c if c.isprintable() else "?" for c in s)


def running_apps():
    """(daftar baris `comm` penuh, ok). Gagal = tidak ok."""
    try:
        r = subprocess.run(["/bin/ps", "-axo", "comm="], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return [], False
    if r.returncode != 0 or not r.stdout:
        return [], False
    return [line.strip() for line in r.stdout.splitlines() if line.strip()], True


def _is_running(app, comms):
    pre = str(app) + os.sep
    return any(c.startswith(pre) for c in comms)


def _info(app):
    try:
        d = plistlib.loads((Path(app) / "Contents/Info.plist").read_bytes())
        bid = d.get("CFBundleIdentifier")
        if not isinstance(bid, str) or not BID_RE.match(bid):
            return None
        return bid, str(d.get("CFBundleName") or Path(app).stem)[:100], str(d.get("CFBundleShortVersionString") or "")[:40]
    except Exception:
        return None


def _du(p):
    return clean.du_bytes(p, timeout=60)


def cask_apps(room=None):
    """{(perangkat, inode): cask} aplikasi yang dipasang Homebrew; None bila Caskroom ada tetapi tidak terbaca.

    Homebrew memindahkan aplikasinya ke /Applications dan meninggalkan symlink di Caskroom/<cask>/<versi>/, yang dicarinya lagi saat upgrade dan uninstall.
    Aplikasi yang dibuang tanpa sepengetahuannya tetap tercatat terpasang, dan `brew upgrade` berhenti di sana."""
    room, out = Path(room or CASKROOM), {}
    try:
        casks = os.listdir(room)
    except FileNotFoundError:
        return out
    except OSError:
        return None
    for cask in casks:
        for depth in ("*/*.app", "*/*/*.app", "*/*/*/*.app"):  # arsip cask kadang menaruh aplikasinya di dalam folder
            for link in (room / cask).glob(depth):
                try:
                    st = os.stat(link) if link.is_symlink() else None
                except OSError:  # aplikasinya sudah tidak ada
                    continue
                if st:
                    out[(st.st_dev, st.st_ino)] = cask
    return out


def _state(app, bid, uid, comms, procs_ok, casks):
    if bid is None or casks is None:
        return "unknown"
    if bid.startswith(PROTECTED_PREFIXES):
        return "protected"
    try:
        st = os.stat(app, follow_symlinks=False)
    except OSError:
        return "unknown"
    if (st.st_dev, st.st_ino) in casks:
        return "cask"
    if st.st_uid != uid or not os.access(Path(app).parent, os.W_OK):
        return "root"
    if not procs_ok:
        return "procs"
    return "running" if _is_running(app, comms) else "ok"


def _leftovers(home, bid, name, du):
    out = []
    for kind, base, pat in TRASH_LEFTOVERS + KEEP_LEFTOVERS:
        nm = pat.format(b=bid, n=name)
        if "/" in nm or nm in (".", "..", "") or (kind == "app_support_name" and not nm.strip()):
            continue
        if kind == "app_support_name" and nm == bid:
            continue
        p = Path(home) / base / nm
        if not os.path.lexists(p) or p.is_symlink():
            continue
        size, readable = du(p)
        out.append(dict(kind=kind, path=_disp(p, home), bytes=size, readable=readable, action=("trash" if (kind, base, pat) in TRASH_LEFTOVERS else "keep")))
    try:
        for f in (Path(home) / "Library/LaunchAgents").iterdir():
            if f.suffix == ".plist" and not f.is_symlink() and f.name.startswith(bid):
                out.append(dict(kind="launch_agent", path=_disp(f, home), bytes=0, readable=True, action="keep"))
    except OSError:
        pass
    return out


def _apps(home, dirs):
    found = []
    for d in dirs or APP_DIRS:
        root = Path(str(d).replace("~", str(home), 1))
        try:
            found += sorted(p for p in root.iterdir() if p.suffix == ".app" and p.is_dir() and not p.is_symlink())
        except OSError:
            continue
    return found


def scan(home=None, now=None, dirs=None, procs_fn=running_apps, du_fn=_du, uid=None):
    """Hanya membaca. Hasil: dict(at, rows, total, procs_ok)."""
    home = Path(home or HOME)
    uid = os.getuid() if uid is None else uid
    comms, procs_ok = procs_fn()
    casks = cask_apps()
    rows = []
    for app in _apps(home, dirs):
        info = _info(app)
        bid, name, ver = info if info else (None, app.stem[:100], "")
        state = _state(app, bid, uid, comms, procs_ok, casks)
        size, readable = du_fn(app)
        left = _leftovers(home, bid, name, du_fn) if bid and state != "protected" else []
        rows.append(
            dict(
                id=_id(app),
                name=_clean_name(name),
                version=_clean_name(ver),
                bundle_id=bid or "",
                path=_disp(app, home),
                bytes=size,
                complete=readable,
                state=state,
                leftovers=left,
                trash_bytes=sum(x["bytes"] for x in left if x["action"] == "trash"),
            )
        )
    rows.sort(key=lambda r: -r["bytes"])
    kept = rows[:MAX_ROWS]
    return dict(at=int(now if now is not None else time.time()), rows=kept, total=len(rows), procs_ok=procs_ok)


def _unique(trash, name):
    d = trash / name
    if not os.path.lexists(d):
        return d
    p = Path(name)
    return trash / f"{p.stem} {int(time.time() * 1000)}{p.suffix}"


def remove(ids, apply, home=None, now=None, dirs=None, procs_fn=running_apps, du_fn=_du, uid=None, history_path=None, apps_path=None):
    """Bentuk jawaban sama dengan `lab clean run`. Pratinjau bila apply=False."""
    if not ids:
        raise clean.CleanError("sebutkan id aplikasi (lihat: lab clean apps scan)")
    home = Path(home or HOME)
    uid = os.getuid() if uid is None else uid
    fresh = {r["id"]: r for r in scan(home, now, dirs, procs_fn, du_fn, uid)["rows"]}
    roots = {os.path.realpath(str(d).replace("~", str(home), 1)) for d in (dirs or APP_DIRS)}
    trash_bases = {os.path.realpath(Path(home) / base) for _k, base, _p in TRASH_LEFTOVERS}
    items, skipped, seen = [], [], set()
    for i in ids:
        if not ID_RE.match(i or "") or i in seen:
            skipped.append(clean.skip(i, "id tidak sah atau ganda", "bad_id"))
            continue
        seen.add(i)
        r = fresh.get(i)
        if r is None:
            skipped.append(clean.skip(i, "aplikasi sudah tidak ada atau berubah; cari ulang", "gone"))
            continue
        if r["state"] != "ok":
            why = CASK_WHY if r["state"] == "cask" else "aplikasi tidak bisa dihapus (" + r["state"] + ")"
            skipped.append(clean.skip(i, why, APP_SKIP.get(r["state"], "changed")))
            continue
        app = Path(str(r["path"]).replace("~", str(home), 1))
        comms, procs_ok = procs_fn()
        info = _info(app) if app.exists() and not app.is_symlink() else None
        if not info or info[0] != r["bundle_id"] or not procs_ok or _is_running(app, comms) or os.path.realpath(app.parent) not in roots:
            skipped.append(clean.skip(i, "aplikasi berubah atau sedang berjalan; cari ulang", "changed"))
            continue
        err, moved = None, r["bytes"] + r["trash_bytes"]
        if apply:
            trash = home / ".Trash"
            try:
                trash.mkdir(exist_ok=True)
                os.rename(app, _unique(trash, app.name))
            except OSError as x:
                err = (x.strerror or str(x))[:160]
            if not err:
                for lf in r["leftovers"]:
                    if lf["action"] != "trash":
                        continue
                    p = Path(str(lf["path"]).replace("~", str(home), 1))
                    if p.is_symlink() or not os.path.lexists(p) or os.path.realpath(p.parent) not in trash_bases:
                        continue
                    try:
                        os.rename(p, _unique(trash, p.name))
                    except OSError:
                        moved -= lf["bytes"]
        items.append(dict(id=i, label=r["name"], tier="careful", bytes=0 if err else moved, error=err))
    res = dict(dry_run=not apply, items=items, skipped=skipped, bytes=sum(x["bytes"] for x in items if not x["error"]))
    if apply:
        clean.record_history(res, ids, path=history_path)
        forget([x["id"] for x in items if not x["error"]], path=apps_path)
    return res


def save(data, path=None):
    p = Path(path or APPS_FILE)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data))
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)


def load(path=None):
    try:
        d = json.loads(Path(path or APPS_FILE).read_text())
    except (OSError, ValueError):
        return None
    ok = (
        isinstance(d, dict)
        and isinstance(d.get("rows"), list)
        and all(
            isinstance(r, dict)
            and isinstance(r.get("id"), str)
            and isinstance(r.get("name"), str)
            and isinstance(r.get("bytes"), int)
            and isinstance(r.get("state"), str)
            and isinstance(r.get("leftovers"), list)
            for r in d["rows"]
        )
    )
    return d if ok else None


def forget(ids, path=None):
    """Coret aplikasi yang sudah dipindah dari hasil tersimpan."""
    p = Path(path or APPS_FILE)
    d = load(p)
    if d is None or not ids:
        return
    gone = set(ids)
    d["rows"] = [r for r in d["rows"] if r["id"] not in gone]
    d["total"] = max(0, d.get("total", 0) - (len(gone)))
    try:
        save(d, p)
    except OSError:
        pass
