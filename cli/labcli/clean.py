"""macpanel clean / macpanel mem: disk analysis, safe cleanup based on a catalog, and a memory summary.

Safety principles:
- ONLY entries of the catalog below are deleted (paths are declared in the code, not taken from input). There are no free paths.
- One extra tier "detected": direct subfolders of ~/Library/Caches and ~/.cache that are found automatically (see cleandetect.py); the class is
  worked out again on every use.
- Three tiers: safe (caches that are rebuilt by themselves), careful (needs consent; one-time backup folders), show (only displayed, never deleted).
- `run` is only a preview by default (dry run); `--apply` carries it out. The careful tier needs `--confirm-careful`.
- An entry is refused while a related process is running (go, brew, npm, ...). Symlinks are never followed out of the path of the entry.
- Sizes come from the real `du`; what cannot be read is marked, not guessed.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from labcli import cleandetect
from labcli.core import HOME, LABBIN, PROG, ROOT, die, sh

SCAN_FILE = HOME / ".config/macminiops/clean-scan.json"
WHITELIST_FILE = HOME / ".config/macminiops/clean-whitelist.json"
HISTORY_FILE = HOME / ".config/macminiops/clean-history.jsonl"
HISTORY_KEEP = 200
WL_MAX = 200
WL_ID = re.compile(r"^(?:bk:|cx:|lc:|xc:)?[A-Za-z0-9][A-Za-z0-9._-]{0,89}\Z")
LOG_DIR = HOME / "Library/Logs"
LOG_AGE_DAYS = 14
CAREFUL_BK = re.compile(r"^(migrasi-[A-Za-z0-9._-]{1,80}|unduh-mac|pre-macpanel-[0-9-]{1,30})\Z")
MAX_ITEMS = 8


class CleanError(Exception):
    """A cleanup error. `code`/`args` (optional) are stable so that the UI can translate them; the Indonesian text stays as the fallback and for the CLI."""

    def __init__(self, msg, code="", **args):
        super().__init__(msg)
        self.code, self.args_ = code, args


def skip(id_, reason, code, **args):
    return dict(id=id_, reason=reason, code=code, args=args)


def db_data_dirs(var="/opt/homebrew/var"):
    """Data folders of the databases (mysql, mariadb, and ALL postgresql@X). Read from the disk, not from hard-coded versions, so that the data of an old
    version that is still kept after `macpanel db switch` stays protected and visible."""
    v = Path(var)
    return [v / "mysql", v / "mariadb", *sorted(v.glob("postgresql@*"))]


def E(id_, label, tier, paths, why, cost="", busy=(), kind="contents", items=False, **extra):
    return dict(id=id_, label=label, tier=tier, paths=[str(p) for p in paths], why=why, cost=cost, busy=list(busy), kind=kind, items=items, **extra)


def catalog(home=None, root=None):
    """The catalog of entries. `home`/`root` can be replaced for testing."""
    h = Path(home or HOME)
    r = Path(root or ROOT)
    c = h / "Library/Caches"
    cat = [
        E("go-build", "Cache build Go", "safe", [c / "go-build"], "Hasil kompilasi sementara; Go membuatnya ulang sendiri.", "Build Go berikutnya lebih lambat.", ["go"]),
        E("homebrew-cache", "Cache unduhan Homebrew", "safe", [c / "Homebrew"], "Berkas unduhan paket yang sudah terpasang.", "Instal ulang paket akan mengunduh lagi.", ["brew"]),
        E("npm-cache", "Cache npm", "safe", [h / ".npm/_cacache"], "Salinan paket npm yang pernah diunduh.", "Instal npm berikutnya mengunduh ulang.", ["npm", "pnpm"]),
        E("pnpm-cache", "Cache pnpm", "safe", [c / "pnpm"], "Metadata dan cache unduhan pnpm.", "Instal pnpm berikutnya lebih lambat.", ["pnpm"]),
        E("pip-uv-cache", "Cache pip dan uv", "safe", [c / "pip", h / ".cache/uv"], "Cache paket Python.", "Instal Python berikutnya mengunduh ulang.", ["pip", "pip3", "uv"]),
        E("composer-cache", "Cache Composer", "safe", [c / "composer", h / ".composer/cache"], "Cache paket PHP.", "Composer berikutnya mengunduh ulang.", ["composer"]),
        E("node-gyp", "Cache node-gyp", "safe", [c / "node-gyp"], "Header Node untuk kompilasi modul native.", "Kompilasi modul native mengunduh header lagi.", ["node-gyp"]),
        E("golangci-lint", "Cache golangci-lint", "safe", [c / "golangci-lint"], "Cache analisis lint.", "Lint berikutnya lebih lambat.", ["golangci-lint"]),
        E(
            "colima-cache",
            "Cache image Colima",
            "careful",
            [c / "colima"],
            "Image OS untuk VM Docker; dipakai Colima untuk membuat ulang disk boot VM yang sudah ada.",
            "Bila disk boot VM perlu dibuat ulang, Colima tidak mengunduh ulang sendiri dan gagal start sampai image diunduh manual.",
            ["limactl", "colima"],
        ),
        E("panel-cache", "Cache proxy npm panel", "safe", [h / ".cache/macpanel"], "Tarball yang disimpan proxy resume (macpanel proxy).", "Unduhan berikutnya mengulang dari registry.", []),
        E(
            "chrome-cache",
            "Cache Google Chrome",
            "safe",
            [c / "Google"],
            "Cache halaman dan profil peramban.",
            "Situs dimuat lebih lambat sekali. Chrome harus ditutup.",
            ["Google Chrome", "Google Chrome Helper"],
        ),
        E(
            "puppeteer-cache",
            "Chromium unduhan Puppeteer",
            "safe",
            [h / ".cache/puppeteer"],
            "Peramban uji yang diunduh Puppeteer.",
            "Puppeteer mengunduh ulang (±500 MB) saat dipakai lagi.",
            ["node", "chrome-headless-shell"],
        ),
        E(
            "hermes-pnpm",
            "Cache pnpm milik Hermes",
            "safe",
            [h / ".hermes/cache/pnpm"],
            "Cache unduhan paket untuk alat Hermes.",
            "Pemasangan alat Hermes berikutnya mengunduh ulang.",
            ["pnpm", "npm"],
        ),
        E("hermes-uv", "Cache uv milik Hermes", "safe", [h / ".hermes/cache/uv"], "Cache paket Python untuk alat Hermes.", "Pemasangan berikutnya mengunduh ulang.", ["uv"]),
        E(
            "docker-prune",
            "Image Docker yatim dan cache build lama",
            "safe",
            [],
            "Image tanpa nama (sisa build) dan cache build yang tidak dipakai lebih dari 7 hari. Image yang dipakai atau disimpan aplikasi, volume, dan data tidak disentuh.",
            "Build berikutnya yang butuh lapisan lama mengunduh ulang. Hanya bisa dijalankan saat Docker hidup.",
            [],
            kind="docker",
        ),
        E(
            "docker-build-all",
            "Semua cache build Docker",
            "careful",
            [],
            "Seluruh cache build (lapisan hasil build), termasuk yang baru dipakai. Image, container, volume, dan data tidak disentuh; cache yang sedang dipakai build berjalan dilewati oleh Docker.",
            "Build image berikutnya mengulang dari awal dan mengunduh lapisan lagi (bisa beberapa menit). Hanya bisa dijalankan saat Docker hidup.",
            [],
            kind="docker-all",
        ),
        E(
            "homebrew-old",
            "Versi lama paket Homebrew",
            "safe",
            [],
            "Versi paket yang sudah digantikan versi baru, dan unduhan lama. Versi yang sedang dipakai tidak dihapus; ini sama dengan yang dilakukan brew cleanup.",
            "Tidak bisa kembali ke versi lama tanpa memasang ulang.",
            ["brew"],
            kind="brew",
        ),
        E("trash", "Tempat Sampah", "safe", [h / ".Trash"], "Berkas yang sudah Anda buang.", "Tidak bisa dikembalikan setelah dikosongkan.", []),
        E("logs-rotated", f"Log lama (>{LOG_AGE_DAYS} hari)", "safe", [h / "Library/Logs"], "Log berputar (.gz atau .log.N) di ~/Library/Logs.", "Riwayat log lama hilang.", [], kind="logs"),
    ]
    bk = r / "backup"
    if bk.is_dir():
        for d in sorted(bk.iterdir()):
            if d.is_dir() and not d.is_symlink() and CAREFUL_BK.match(d.name):
                cat.append(
                    E(
                        f"bk:{d.name}",
                        f"Folder backup {d.name}",
                        "careful",
                        [d],
                        "Dibuat saat migrasi atau unduhan; bukan backup rutin.",
                        "Tidak bisa dikembalikan; mungkin satu-satunya salinan migrasi. Pastikan agen terkait sudah selesai.",
                        [],
                        kind="tree",
                        items=True,
                    )
                )
    hb = h / ".hermes/backups"
    if hb.is_dir() and not hb.is_symlink():
        cat.append(
            E(
                "cx:hermes-backups",
                "Backup Hermes",
                "careful",
                [hb],
                "Salinan konfigurasi dan database Kanban Hermes sebelum perubahan.",
                "Tidak bisa dikembalikan; bisa jadi satu-satunya salinan konfigurasi lama.",
                [],
                kind="contents",
                items=True,
            )
        )
    show = [
        ("hermes", "Data Hermes (~/.hermes)", [h / ".hermes"], "Profil, sesi, dan cache Hermes serta agen lain. Kelola lewat Hermes."),
        ("documents", "Dokumen (~/Documents)", [h / "Documents"], "File pribadi Anda."),
        ("wwwroot", "Situs (MacPanel/wwwroot)", [r / "wwwroot"], "Kode situs dan aplikasi."),
        (
            "database-data",
            "Data database (Homebrew/var)",
            db_data_dirs(),
            "Isi database; hapus lewat halaman Database.",
        ),
        ("backup-routine", "Backup rutin (MacPanel/backup/staging dll.)", [bk / "staging", bk / "db", bk / "config-bak"], "Atur retensi dan jadwal di halaman Backup."),
        ("colima-data", "Data VM Docker (~/.colima)", [h / ".colima"], "Image dan volume Docker; kelola lewat halaman Docker."),
        ("applications", "Aplikasi (/Applications)", [Path("/Applications")], "Hapus lewat Finder."),
        ("app-support", "Application Support", [h / "Library/Application Support"], "Data aplikasi; jangan dihapus manual."),
    ]
    for id_, label, paths, why in show:
        cat.append(E(id_, label, "show", paths, why, "", [], kind="show"))
    return cat


# ------------------------------------------------------------------ sizes


def du_bytes(path, timeout=180):
    """(bytes, readable). Does not follow symlinks; a permission error = not fully readable."""
    p = str(path)
    if not os.path.lexists(p):
        return 0, True
    if os.path.islink(p):
        return 0, True
    try:
        r = subprocess.run(["/usr/bin/du", "-sk", p], capture_output=True, text=True, timeout=timeout)
    except (subprocess.TimeoutExpired, OSError):
        return 0, False
    m = re.match(r"^(\d+)", r.stdout or "")
    if not m:
        return 0, False
    return int(m.group(1)) * 1024, r.returncode == 0 and "Operation not permitted" not in (r.stderr or "")


def old_logs(directory=LOG_DIR, days=LOG_AGE_DAYS, now=None):
    """Rotated logs that are older than `days`. An active log (.log) is never included."""
    now = now or time.time()
    out = []
    d = Path(directory)
    if not d.is_dir():
        return out
    for f in d.iterdir():
        if not f.is_file() or f.is_symlink():
            continue
        n = f.name
        rotated = n.endswith(".gz") or re.search(r"\.log\.[0-9A-Za-z-]+$", n) is not None
        try:
            if rotated and now - f.stat().st_mtime > days * 86400:
                out.append(f)
        except OSError:
            continue
    return out


def docker_ready():
    try:
        return sh(["docker", "info", "--format", "{{.ServerVersion}}"]).returncode == 0
    except FileNotFoundError:  # Docker is not installed (minimal installation)
        return False


def docker_dangling_bytes():
    """(bytes, readable) of images without a name. A docker command that fails = size unknown, not 0."""
    ls = sh(["docker", "image", "ls", "-f", "dangling=true", "-q"])
    if ls.returncode:
        return 0, False
    ids = (ls.stdout or "").split()
    if not ids:
        return 0, True
    r = sh(["docker", "image", "inspect", "--format", "{{.Size}}", *ids[:200]])
    return sum(int(x) for x in (r.stdout or "").split() if x.isdigit()), r.returncode == 0


_UNITS = {"b": 1, "kb": 1000, "mb": 1000**2, "gb": 1000**3, "tb": 1000**4}


def parse_size(txt):
    """'5.224GB' / '306.6MB' -> bytes (int). None when it is not recognized (such as '12,345 bytes')."""
    m = re.search(r"([0-9][0-9.,]*)\s*([KMGT]?B)\b", txt or "", re.I)
    if not m:
        return None
    try:
        return int(float(m.group(1).replace(",", "")) * _UNITS[m.group(2).lower()])
    except (ValueError, KeyError):
        return None


def docker_build_cache_bytes():
    """Build cache that can be freed (the 'Build Cache' row of `docker system df`). Not recognized -> 0, marked as uncertain."""
    r = sh(["docker", "system", "df", "--format", "{{json .}}"])
    for ln in (r.stdout or "").splitlines():
        try:
            d = json.loads(ln)
        except ValueError:
            continue
        if d.get("Type") == "Build Cache":
            size = parse_size(str(d.get("Reclaimable", "")).split(" ")[0])
            return (size, True) if size is not None else (0, False)  # number not recognized: uncertain, not None (which crashes the sorting)
    return 0, False


def brew_cleanup_bytes():
    """`brew cleanup -n` only measures (deletes nothing). It prints the line 'free approximately X' when there is something to clean."""
    try:
        r = sh(["/opt/homebrew/bin/brew", "cleanup", "-n"])
    except FileNotFoundError:  # no Homebrew: one row without a size, not a failure of the whole analysis
        return 0, False
    if r.returncode:
        return 0, False
    m = re.search(r"free approximately ([0-9.,]+\s*[KMGT]?B)", r.stdout or "")
    return ((parse_size(m.group(1)) or 0), True) if m else (0, True)


def entry_size(e):
    if e["kind"] == "docker-all":
        return docker_build_cache_bytes() if docker_ready() else (0, False)
    if e["kind"] == "brew":
        return brew_cleanup_bytes()
    if e["kind"] == "docker":
        return docker_dangling_bytes() if docker_ready() else (0, False)
    if e["kind"] == "logs":
        fs = old_logs(e["paths"][0])
        total, ok = 0, True
        for f in fs:
            try:
                total += f.stat().st_size
            except OSError:
                ok = False
        return total, ok
    total, ok = 0, True
    for p in e["paths"]:
        b, k = du_bytes(p)
        total += b
        ok = ok and k
    return total, ok


def entry_items(e, limit=MAX_ITEMS):
    out = []
    for p in e["paths"]:
        d = Path(p)
        if d.is_dir() and not d.is_symlink():
            for f in sorted(d.iterdir())[:limit]:
                out.append(f.name + ("/" if f.is_dir() else ""))
    return out[:limit]


def entry_age_days(e, now=None):
    now = now or time.time()
    try:
        return int((now - os.lstat(e["paths"][0]).st_mtime) // 86400)
    except OSError:
        return None


def running(names):
    if not names:
        return []
    r = subprocess.run(["/bin/ps", "-Ao", "comm="], capture_output=True, text=True)
    comms = {Path(x.strip()).name for x in r.stdout.splitlines()}
    return [n for n in names if n in comms]


# ------------------------------------------------------------------ scan


def detected_entry(id_, home=None, apps=None, comms=None):
    """The entry for an id "lc:name"/"xc:name" (a detected app cache), with its class worked out again now. None when it is not valid."""
    h = Path(home or HOME)
    d = cleandetect.parse_id(id_, h)
    if d is None:
        return None
    apps = cleandetect.installed_apps(h) if apps is None else apps
    comms = cleandetect.running_comms() if comms is None else comms
    cls, src, orphan, on, why = cleandetect.classify(d.name, apps, comms)
    if cls != "terkunci" and not du_bytes(d, timeout=60)[1]:
        cls, why = "terkunci", "tidak terbaca penuh (izin macOS)"
    return E(id_, d.name, "detected", [d], why, "", [], kind="contents", cls=cls, src=src, orphan=orphan)


def present(e):
    """An entry that never existed on this Mac (the Hermes cache without Hermes, Docker that is not installed) is not reported: "already empty" or
    "Docker is not answering" is misleading for something that is simply not installed."""
    if e["kind"] in ("docker", "docker-all"):
        return shutil.which("docker") is not None
    return e["kind"] == "brew" or any(os.path.lexists(p) for p in e["paths"])


def scan(cat=None, out=None):
    detect = cat is None
    cat = cat or catalog()
    rows = []
    wl_err = ""
    try:
        wl = set(load_whitelist())
    except CleanError as x:
        wl, wl_err = set(), str(x)
    for e in filter(present, cat):
        size, ok = entry_size(e)
        row = dict(id=e["id"], label=e["label"], tier=e["tier"], bytes=size, complete=ok, why=e["why"], cost=e["cost"], paths=[p.replace(str(HOME), "~") for p in e["paths"]])
        if e["tier"] != "show":
            row["busy"] = running(e["busy"])
        if e["items"]:
            row["items"] = entry_items(e)
            row["age_days"] = entry_age_days(e)
        rows.append(row)
    if detect:
        covered = cleandetect.covered(p for e in cat for p in e["paths"])
        rows.extend(cleandetect.scan_rows(HOME, covered, lambda p: du_bytes(p, timeout=60)))
    for r in rows:
        r["protected"] = r["id"] in wl
    rows.sort(key=lambda r: ({"safe": 0, "careful": 1, "show": 2, "detected": 3}[r["tier"]], -r["bytes"]))
    safe = sum(r["bytes"] for r in rows if r["tier"] == "safe" and not r["protected"])
    careful = sum(r["bytes"] for r in rows if r["tier"] == "careful" and not r["protected"])
    detected = sum(r["bytes"] for r in rows if r["tier"] == "detected" and r["cls"] != "terkunci" and not r["protected"])
    free = shutil.disk_usage("/System/Volumes/Data" if os.path.exists("/System/Volumes/Data") else "/").free
    return dict(at=int(time.time()), rows=rows, safe_bytes=safe, careful_bytes=careful, detected_bytes=detected, disk_free=free, whitelist_error=wl_err)


def save_scan(data, path=None):
    p = Path(path or SCAN_FILE)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data))
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)


def load_scan(path=None):
    try:
        return json.loads(Path(path or SCAN_FILE).read_text())
    except (OSError, ValueError):
        return None


# ------------------------------------------------------------------ protection list (whitelist)


def load_whitelist(path=None):
    """Ids of entries that the cleanup must not touch. FAIL-CLOSED: a file that exists but is unreadable, damaged or invalid makes the cleanup stop
    instead of running without protection. No file = an empty list."""
    p = Path(path or WHITELIST_FILE)
    try:
        raw = p.read_text()
    except FileNotFoundError:
        return []
    except OSError as x:
        raise CleanError(f"daftar perlindungan tidak terbaca ({x.strerror or x}); pembersihan dihentikan") from None
    try:
        data = json.loads(raw)
    except ValueError:
        raise CleanError(f"daftar perlindungan rusak ({p.name}); pembersihan dihentikan. Perbaiki atau hapus berkas itu") from None
    ids = data.get("ids") if isinstance(data, dict) else None
    if not isinstance(ids, list) or len(ids) > WL_MAX or any(not isinstance(i, str) or not WL_ID.match(i) or ".." in i for i in ids):
        raise CleanError(f"daftar perlindungan tidak sah ({p.name}); pembersihan dihentikan. Perbaiki atau hapus berkas itu")
    return sorted(set(ids))


def save_whitelist(ids, path=None):
    p = Path(path or WHITELIST_FILE)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(dict(ids=sorted(set(ids)))))
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)


def whitelist_add(id_, cat=None, path=None):
    """Protect one entry. The id must be a catalog entry that can be deleted, or a detected cache (lc:/xc:) in a valid form."""
    if not WL_ID.match(id_ or "") or ".." in id_:
        raise CleanError("id tidak sah")
    by = {e["id"]: e for e in (cat or catalog())}
    if id_ in by:
        if by[id_]["tier"] == "show":
            raise CleanError("entri ini hanya ditampilkan dan memang tidak pernah dihapus; tidak perlu dilindungi")
    elif not re.match(r"^(lc|xc):", id_):
        raise CleanError("id tidak ada di katalog")
    ids = load_whitelist(path)
    if id_ not in ids:
        if len(ids) >= WL_MAX:
            raise CleanError(f"daftar perlindungan penuh (maksimal {WL_MAX})")
        ids.append(id_)
        save_whitelist(ids, path)
    return sorted(ids)


def whitelist_remove(id_, path=None):
    ids = load_whitelist(path)
    if id_ not in ids:
        raise CleanError("id tidak ada di daftar perlindungan")
    ids.remove(id_)
    save_whitelist(ids, path)
    return sorted(ids)


# ------------------------------------------------------------------ cleanup history


def _hid(i):
    """The id that is recorded in the history: only valid forms of an id. Nonsense input (a path, `..`) is never stored."""
    ok = isinstance(i, str) and re.fullmatch(r"(?:(?:bk|cx|lc|xc|in|pg|la|op|ap):)?[A-Za-z0-9][A-Za-z0-9._-]{0,89}", i) and ".." not in i
    return i if ok else "(id tidak sah)"


def record_history(res, ids, now=None, path=None):
    """Record one real run (not a preview). Only ids, bytes and errors; no paths. A failed write does not make the cleanup fail."""
    p = Path(path or HISTORY_FILE)
    entry = dict(
        at=int(now if now is not None else time.time()),
        ids=[_hid(i) for i in ids],
        bytes=sum(i["bytes"] for i in res["items"] if not i.get("error")),
        items=[dict(id=_hid(i["id"]), bytes=i["bytes"], error=(i.get("error") or "")[:160]) for i in res["items"]],
        skipped=[dict(id=_hid(s["id"]), reason=s["reason"][:160], code=s.get("code", "")) for s in res["skipped"]],
    )
    try:
        lines = p.read_text().splitlines() if p.exists() else []
        lines = (lines + [json.dumps(entry)])[-HISTORY_KEEP:]
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text("\n".join(lines) + "\n")
        os.chmod(tmp, 0o600)
        os.replace(tmp, p)
    except OSError:
        return False
    return True


def load_history(limit=50, path=None):
    """The history, newest first, + the total space ever freed. Damaged lines are skipped and do not cause a failure."""
    limit = max(1, min(int(limit), HISTORY_KEEP))
    p = Path(path or HISTORY_FILE)
    rows = []
    try:
        for ln in p.read_text().splitlines():
            try:
                d = json.loads(ln)
            except ValueError:
                continue
            if isinstance(d, dict) and isinstance(d.get("at"), int) and isinstance(d.get("bytes"), int):
                rows.append(d)
    except OSError:
        pass
    return dict(runs=len(rows), total_freed=sum(r["bytes"] for r in rows), entries=list(reversed(rows))[:limit])


# ------------------------------------------------------------------ hapus


def _forbidden_root(d):
    """Entry folders that must not be emptied even when the catalog is wrong: the root of a disk, the home folder, or a path that is too shallow."""
    r = Path(os.path.realpath(d))
    return r == Path("/") or r == Path(os.path.realpath(HOME)) or len(r.parts) <= 3


def _safe_child(d, child):
    """Checked again right before deleting: a child must really be directly below the entry folder (after symlinks are resolved).
    A child that is itself a symlink may be deleted (the link is deleted, not its target)."""
    if child.is_symlink():
        return child.parent.resolve() == d.resolve()
    return os.path.realpath(child.parent) == os.path.realpath(d) and os.path.dirname(os.path.realpath(child)) == os.path.realpath(d)


def _rm_child(child):
    if child.is_symlink() or child.is_file():
        child.unlink()
    elif child.is_dir():
        shutil.rmtree(child)


def clean_entry(e, apply):
    """Returns (bytes_deleted_or_to_delete, error). Only the entry's paths; the content of a directory, not the directory itself, except for type tree."""
    if e["tier"] == "show":
        raise CleanError("entri ini hanya ditampilkan, tidak pernah dihapus", "show_only")
    busy = running(e["busy"])
    if busy:
        raise CleanError(f"proses terkait sedang berjalan: {', '.join(busy)}", "busy", procs=", ".join(busy))
    if e["kind"] not in ("docker", "docker-all", "brew"):
        for p in e["paths"]:
            if _forbidden_root(Path(p)):  # before touching anything, also before measuring the size and before the preview
                raise CleanError("folder entri terlalu dekat ke akar; ditolak demi keamanan", "too_close")
    size, _ = entry_size(e)
    if not apply:
        return size, None
    errs = []
    if e["kind"] == "docker":
        if not docker_ready():
            raise CleanError("Docker tidak berjalan; nyalakan dulu dari halaman Docker", "docker_down")
        for cmd in (["docker", "image", "prune", "-f"], ["docker", "builder", "prune", "-f", "--filter", "until=168h"]):
            r = sh(cmd)
            if r.returncode:
                errs.append((r.stderr or r.stdout).strip()[-120:])
        return size, ("; ".join(errs[:2]) if errs else None)
    if e["kind"] == "docker-all":
        if not docker_ready():
            raise CleanError("Docker tidak berjalan; nyalakan dulu dari halaman Docker", "docker_down")
        r = sh(["docker", "builder", "prune", "-a", "-f"])
        return size, ((r.stderr or r.stdout).strip()[-120:] if r.returncode else None)
    if e["kind"] == "brew":
        r = sh(["/opt/homebrew/bin/brew", "cleanup"])
        return size, ((r.stderr or r.stdout).strip()[-120:] if r.returncode else None)
    if e["kind"] == "logs":
        for f in old_logs(e["paths"][0]):
            try:
                f.unlink()
            except OSError as x:
                errs.append(str(x))
    elif e["kind"] == "tree":
        p = Path(e["paths"][0])
        if p.is_symlink() or not p.is_dir():
            raise CleanError("bukan folder biasa", "not_folder")
        try:
            shutil.rmtree(p)
        except OSError as x:  # some of it may already be deleted: report it as an error of the item (recorded in the history), not as a traceback
            errs.append(f"{p.name}: {x.strerror or x}")
    else:
        for p in e["paths"]:
            d = Path(p)
            if d.is_symlink() or not d.is_dir():
                continue
            try:
                kids = list(d.iterdir())
            except OSError as x:  # the entry folder cannot be listed (macOS permission)
                errs.append(f"{d.name}: {x.strerror or x}")
                continue
            for child in kids:
                try:
                    if not _safe_child(d, child):
                        errs.append(f"{child.name}: dilewati (bukan langsung di bawah folder entri)")
                        continue
                    _rm_child(child)
                except OSError as x:
                    errs.append(f"{child.name}: {x.strerror or x}")
    after, _ = entry_size(e) if (e["kind"] != "tree" or errs) else (0, True)
    return max(size - after, 0), ("; ".join(errs[:3]) if errs else None)


def run(ids, apply, confirm_careful, cat=None, confirm_review=False, wl_path=None, history_path=None):
    cat = cat or catalog()
    by = {e["id"]: e for e in cat}
    apps = comms = None
    items, skipped, total = [], [], 0
    if not ids:
        raise CleanError("sebutkan id entri (lihat: macpanel clean scan)")
    wl = set(load_whitelist(wl_path))  # fail-closed: a damaged file stops the cleanup
    for i in ids:
        if i in wl:
            skipped.append(skip(i, "dilindungi daftar perlindungan", "protected"))
            continue
        e = by.get(i)
        if e is None and re.match(r"^(lc|xc):", i or ""):
            if apps is None:
                apps, comms = cleandetect.installed_apps(HOME), cleandetect.running_comms()
            e = detected_entry(i, apps=apps, comms=comms)
            if e is None:
                skipped.append(skip(i, "folder tidak ada atau bukan subfolder langsung yang sah", "bad_folder"))
                continue
            if e["cls"] == "terkunci":
                skipped.append(skip(i, f"terkunci: {e['why']}", "locked"))
                continue
            if e["cls"] == "tinjau" and apply and not confirm_review:
                skipped.append(skip(i, "cache yang perlu ditinjau butuh --confirm-review", "need_review"))
                continue
        if e is None:
            skipped.append(skip(i, "id tidak ada di katalog", "not_in_catalog"))
            continue
        if e["tier"] == "show":
            skipped.append(skip(i, "hanya ditampilkan, tidak pernah dihapus", "show_only"))
            continue
        if e["tier"] == "careful" and apply and not confirm_careful:
            skipped.append(skip(i, "tingkat Hati-hati butuh --confirm-careful", "need_careful"))
            continue
        try:
            b, err = clean_entry(e, apply)
        except CleanError as x:
            skipped.append(skip(i, str(x), x.code or "refused", **x.args_))
            continue
        total += b
        items.append(dict(id=i, label=e["label"], tier=e["tier"], bytes=b, error=err))
    res = dict(dry_run=not apply, items=items, skipped=skipped, bytes=total)
    if apply:
        record_history(res, ids, path=history_path)
    return res


# ------------------------------------------------------------------ memori


LABELS = [
    (re.compile(r"php-fpm: (master|pool)|/php@?([0-9.]+)?/sbin/php-fpm|php-fpm"), "PHP-FPM"),
    (re.compile(r"mysqld"), "MySQL"),
    (re.compile(r"mariadbd"), "MariaDB"),
    (re.compile(r"/postgres( |$)|postgres:"), "PostgreSQL"),
    (re.compile(r"redis-server"), "Redis"),
    (re.compile(r"nginx: (master|worker)|/nginx( |$)"), "nginx"),
    (re.compile(r"netdata|go\.d\.plugin|apps\.plugin"), "Netdata"),
    (re.compile(r"limactl|Virtualization\.framework|colima"), "Docker (Colima VM)"),
    (re.compile(r"Uptime|uptime-kuma|kuma"), "Uptime Kuma"),
    (re.compile(r"9router"), "9router"),
    (re.compile(r"mailpit"), "Mailpit"),
    (re.compile(r"macpanel|/panel( |$)|cmd/panel"), "Panel"),
    (re.compile(r"hermes"), "Hermes"),
    (re.compile(r"phpunit|artisan"), "PHP (CLI/tes)"),
    (re.compile(r"Google Chrome|Brave|Safari|firefox", re.I), "Peramban"),
]


def label_of(cmd):
    for rx, name in LABELS:
        if rx.search(cmd):
            return name
    base = Path(cmd.split(" ")[0]).name
    return base or "?"


def parse_ps(text):
    out = []
    for ln in text.splitlines():
        m = re.match(r"\s*(\d+)\s+(\d+)\s+(.*)$", ln)
        if m:
            out.append((int(m.group(1)), int(m.group(2)), m.group(3)))
    return out


def group_procs(rows, top=10):
    g = {}
    for rss_kb, pid, cmd in rows:
        k = label_of(cmd)
        e = g.setdefault(k, dict(label=k, mb=0, procs=0, pids=[]))
        e["mb"] += rss_kb / 1024
        e["procs"] += 1
        if len(e["pids"]) < 5:
            e["pids"].append(pid)
    out = sorted(g.values(), key=lambda x: -x["mb"])[:top]
    for e in out:
        e["mb"] = round(e["mb"])
    return out


PHP_ETC = Path("/opt/homebrew/etc/php")


def used_php_versions(nginx_dir, php_etc=None):
    """The PHP-FPM versions that nginx uses. Every socket in a fastcgi_pass (sites AND snippets, e.g. Adminer) is mapped to the version that defines it:
    the pattern php-fpm-dev-X.sock directly, otherwise by searching for `listen = <socket>` in the php-fpm.d of every version."""
    etc = Path(php_etc or PHP_ETC)
    socks = set()
    d = Path(nginx_dir)
    if d.is_dir():
        for f in d.rglob("*.conf"):
            try:
                socks.update(re.findall(r"fastcgi_pass\s+unix:([^\s;]+)", f.read_text()))
            except OSError:
                pass
    used = set()
    for sock in socks:
        m = re.search(r"php-fpm-dev-([0-9]+\.[0-9]+)\.sock$", sock)
        if m:
            used.add(m.group(1))
            continue
        found = False
        if etc.is_dir():
            for vdir in etc.iterdir():
                for pool in (vdir / "php-fpm.d").glob("*.conf") if (vdir / "php-fpm.d").is_dir() else []:
                    try:
                        if re.search(r"^\s*listen\s*=\s*" + re.escape(sock) + r"\s*$", pool.read_text(), re.M):
                            used.add(vdir.name)
                            found = True
                    except OSError:
                        pass
        if not found:
            used.add("?" + sock)  # unknown socket: mark it, do not conclude that the other versions are unused
    return used


def suggestions(services, groups, used_php):
    """Savings suggestions from optional services that are running and from PHP-FPM that no site uses."""
    mb = {g["label"]: g["mb"] for g in groups}
    out = []
    for s in services:
        if not s.get("installed") or s.get("state") != "running":
            continue
        sid, label = s["id"], s.get("label", s["id"])
        m = re.fullmatch(r"php-([0-9]+\.[0-9]+)", sid)
        if m and m.group(1) not in used_php and not any(u.startswith("?") for u in used_php):
            out.append(dict(id=sid, label=label, action="stop", mb=None, code="php_unused", text=f"{label} berjalan tetapi tidak dipakai situs mana pun."))
        elif s.get("optional"):
            guess = {"docker": mb.get("Docker (Colima VM)"), "netdata": mb.get("Netdata"), "mailpit": mb.get("Mailpit"), "kuma": mb.get("Uptime Kuma"), "9router": mb.get("9router")}.get(sid)
            out.append(dict(id=sid, label=label, action="stop", mb=guess, code="optional", text=f"{label} opsional dan sedang berjalan. Hentikan bila tidak dipakai."))
    return sorted(out, key=lambda x: -(x["mb"] or 0))


def vm_numbers():
    out = {}
    try:
        t = subprocess.run(["/usr/bin/vm_stat"], capture_output=True, text=True).stdout
        ps = int(re.search(r"page size of (\d+)", t).group(1))
        for k, rx in (
            ("wired", r"Pages wired down:\s+(\d+)"),
            ("active", r"Pages active:\s+(\d+)"),
            ("inactive", r"Pages inactive:\s+(\d+)"),
            ("compressed", r"Pages occupied by compressor:\s+(\d+)"),
            ("free", r"Pages free:\s+(\d+)"),
        ):
            m = re.search(rx, t)
            if m:
                out[k + "_mb"] = round(int(m.group(1)) * ps / 1048576)
        mp = subprocess.run(["/usr/bin/memory_pressure"], capture_output=True, text=True).stdout
        m = re.search(r"free percentage: (\d+)%", mp)
        if m:
            out["pressure_free_pct"] = int(m.group(1))
        sw = subprocess.run(["/usr/sbin/sysctl", "-n", "vm.swapusage"], capture_output=True, text=True).stdout
        m = re.search(r"used = ([0-9.]+)M", sw)
        if m:
            out["swap_used_mb"] = float(m.group(1))
        out["total_mb"] = round(int(subprocess.run(["/usr/sbin/sysctl", "-n", "hw.memsize"], capture_output=True, text=True).stdout) / 1048576)
    except (OSError, AttributeError, ValueError):
        pass
    return out


def mem_top():
    ps = subprocess.run(["/bin/ps", "-Ao", "rss=,pid=,command="], capture_output=True, text=True).stdout
    groups = group_procs(parse_ps(ps))
    try:
        r = subprocess.run([LABBIN, "service", "list", "--json"], capture_output=True, text=True, timeout=30)
        services = json.loads(r.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        services = []
    if isinstance(services, dict):
        services = services.get("services", [])
    used = used_php_versions(ROOT / "server/nginx")
    from labcli import memswap

    return dict(
        mem=vm_numbers(),
        groups=groups,
        suggestions=suggestions(services, groups, used),
        swap=memswap.swap_report(),
    )


# ------------------------------------------------------------------ CLI

EXIT_PARTIAL = 3  # some items failed; same as update.EXIT_PARTIAL and core.ExitPartial in the panel


def exit_code(res, apply):
    """Exit code for a result in the items/skipped form: an item that fails with --apply must not end in 0 (scripts and jobs of the panel read it).
    All items failed = 1, some = EXIT_PARTIAL. A preview deletes nothing, so it is always None (0)."""
    items = res.get("items") if apply and isinstance(res, dict) else None
    bad = sum(1 for i in items or [] if i.get("error"))
    if not bad:
        return None
    return EXIT_PARTIAL if bad < len(items) else 1


def clean_cmd(a):
    if a.cact == "scan":
        d = scan()
        save_scan(d)
        print(json.dumps(d))
        return None
    if a.cact == "last":
        print(json.dumps(load_scan()))
        return None
    if a.cact == "history":
        print(json.dumps(load_history(a.limit)))
        return None
    if a.cact == "large":
        from labcli import cleanlarge

        if a.lact == "scan":
            d = cleanlarge.scan_bounded()
            cleanlarge.save(d)
        else:
            d = cleanlarge.load()
        print(json.dumps(d))
        if d and d.get("stuck"):  # the scanner thread is stuck in a syscall: force the exit after the partial result was saved
            sys.stdout.flush()
            os._exit(0)
        return None
    if a.cact == "optimize":
        from labcli import cleanopt

        try:
            res = cleanopt.scan() if a.oact == "scan" else cleanopt.run(a.ids, a.apply)
        except CleanError as x:
            print(f"{PROG}:", x, file=sys.stderr)
            return 1
        print(json.dumps(res))
        return exit_code(res, getattr(a, "apply", False))
    if a.cact == "apps":
        from labcli import cleanapps

        try:
            if a.aact == "scan":
                res = cleanapps.scan()
                cleanapps.save(res)
            elif a.aact == "last":
                res = cleanapps.load()
            else:
                res = cleanapps.remove(a.ids, a.apply)
        except CleanError as x:
            print(f"{PROG}:", x, file=sys.stderr)
            return 1
        print(json.dumps(res))
        return exit_code(res, getattr(a, "apply", False))
    if a.cact == "agents":
        from labcli import cleanagents

        try:
            res = cleanagents.scan() if a.gact == "scan" else cleanagents.act(a.gact, a.ids, a.apply)
        except CleanError as x:
            print(f"{PROG}:", x, file=sys.stderr)
            return 1
        print(json.dumps(res))
        return exit_code(res, getattr(a, "apply", False))
    if a.cact == "purge":
        from labcli import cleanpurge

        try:
            if a.pact == "scan":
                res = cleanpurge.scan()
                cleanpurge.save(res)
            elif a.pact == "last":
                res = cleanpurge.load()
            else:
                res = cleanpurge.purge(a.ids, a.apply)
        except CleanError as x:
            print(f"{PROG}:", x, file=sys.stderr)
            return 1
        print(json.dumps(res))
        return exit_code(res, getattr(a, "apply", False))
    if a.cact == "installers":
        from labcli import cleaninst

        try:
            res = cleaninst.scan() if a.iact == "scan" else cleaninst.trash(a.ids, a.apply)
        except CleanError as x:
            print(f"{PROG}:", x, file=sys.stderr)
            return 1
        print(json.dumps(res))
        return exit_code(res, getattr(a, "apply", False))
    if a.cact == "whitelist":
        try:
            if a.wact == "add":
                ids = whitelist_add(a.id)
            elif a.wact == "remove":
                ids = whitelist_remove(a.id)
            else:
                ids = load_whitelist()
        except CleanError as x:
            print(f"{PROG}:", x, file=sys.stderr)
            return 1
        print(json.dumps(dict(ids=ids)))
        return None
    try:
        res = run(a.ids, a.apply, a.confirm_careful, confirm_review=a.confirm_review)
    except CleanError as x:
        print(f"{PROG}:", x, file=sys.stderr)
        return 1
    print(json.dumps(res))
    return exit_code(res, a.apply)


def mem_cmd(a):
    if a.mact == "top":
        print(json.dumps(mem_top()))
        return None
    if a.mact == "swap":
        from labcli import memswap

        print(json.dumps(memswap.swap_report()))
        return None
    die("perintah mem tidak dikenal")
