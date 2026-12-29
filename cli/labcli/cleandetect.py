"""Dynamic detection of app caches for `macpanel clean`: direct subfolders of ~/Library/Caches and ~/.cache.

Safety principles (stricter than the fixed catalog, because the content is unknown):
- Only DIRECT SUBFOLDERS of those two roots, no symlinks, with a name that passes a strict pattern. No paths from input.
- Ids have the form "lc:<name>" (Library/Caches) and "xc:<name>" (.cache); the path is built again from the name on use.
- The class is worked out again on every use and never trusted from an old analysis:
    `terkunci` : a cache of the Apple system (com.apple.*), the app is running, not readable (permission), or an unsupported name.
                 Never deleted.
    `aman`     : the cache of an orphaned app (the app is no longer installed). May be deleted.
    `tinjau`   : the cache of an installed app or tool whose content cannot be proven safe. Deleted only with explicit consent.
- What is already in the fixed catalog is skipped (no duplicates).
"""

import plistlib
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from xml.parsers.expat import ExpatError

NAME_OK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,89}\Z")
ROOTS = {"lc": "Library/Caches", "xc": ".cache"}
APP_DIRS = ("/Applications", "~/Applications", "/System/Applications", "/Applications/Utilities")


def installed_apps(home, dirs=None):
    """{lower_case_bundle_id: app_name} from the Info.plist of the installed apps (one level, including subfolders such as Utilities)."""
    out = {}
    roots = [Path(str(d).replace("~", str(home))) for d in (dirs or APP_DIRS)]
    for root in roots:
        if not root.is_dir():
            continue
        try:
            apps = list(root.glob("*.app")) + list(root.glob("*/*.app"))
        except OSError:
            continue
        for app in apps:
            try:
                info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
            except (OSError, ValueError, plistlib.InvalidFileException, ExpatError):
                continue  # damaged Info.plist (e.g. an iOS game port): skip it, do not fail the whole scan
            bid = str(info.get("CFBundleIdentifier") or "").lower()
            if bid:
                out[bid] = str(info.get("CFBundleName") or app.stem)
    return out


def running_comms():
    r = subprocess.run(["/bin/ps", "-Ao", "comm="], capture_output=True, text=True)
    return {Path(x.strip()).name.lower() for x in r.stdout.splitlines() if x.strip()}


def bundle_like(name):
    return name.count(".") >= 2 and bool(re.match(r"^[A-Za-z0-9-]+\.[A-Za-z0-9-]+\.", name))


def _related(folder, bid):
    f = folder.lower()
    return f == bid or f.startswith(bid + ".") or bid.startswith(f + ".")


def classify(name, apps, comms):
    """(class, source, orphaned, running, reason). Pure: does not touch the disk, so that it is easy to test."""
    n = name.lower()
    if not NAME_OK.match(name):
        return "terkunci", "lainnya", False, False, "nama tidak didukung"
    if n.startswith("com.apple."):
        return "terkunci", "apple", False, False, "cache sistem Apple"
    src = "app" if bundle_like(name) else "lainnya"
    match = [(b, label) for b, label in apps.items() if _related(name, b)]
    names = {name.lower(), *(label.lower() for _, label in match)}
    on = sorted(x for x in names if x in comms)
    if on:
        return "terkunci", src, False, True, "aplikasinya sedang berjalan: " + ", ".join(on)
    orphan = src == "app" and not match
    if orphan:
        return "aman", src, True, False, "tidak ada aplikasi terpasang dengan bundle id ini"
    return "tinjau", src, False, False, "isinya tidak bisa dibuktikan aman; hapus hanya bila Anda yakin"


def covered(catalog_paths):
    return {str(Path(p)) for p in catalog_paths}


def candidates(home, covered_paths):
    """[(id, name, displayed_root, path)] of the direct subfolders that are worth scanning."""
    out = []
    for key, rel in ROOTS.items():
        root = Path(home) / rel
        if not root.is_dir() or root.is_symlink():
            continue
        try:
            kids = sorted(root.iterdir())
        except OSError:
            continue
        for d in kids:
            if d.name.startswith(".") or d.is_symlink() or not d.is_dir():
                continue
            if str(d) in covered_paths:
                continue
            out.append((f"{key}:{d.name}", d.name, "~/" + rel, d))
    return out


def parse_id(id_, home):
    """The path for an id "lc:name"/"xc:name", or None when its form is invalid or it does not exist."""
    m = re.fullmatch(r"(lc|xc):(.+)", id_ or "")
    if not m or not NAME_OK.match(m.group(2)) or ".." in m.group(2):
        return None
    d = Path(home) / ROOTS[m.group(1)] / m.group(2)
    if d.is_symlink() or not d.is_dir():
        return None
    if d.parent != Path(home) / ROOTS[m.group(1)]:
        return None
    return d


def scan_rows(home, covered_paths, size_fn, apps=None, comms=None, workers=8):
    """All detected rows, sorted by size (the UI filters by size). size_fn(path) -> (bytes, readable)."""
    apps = installed_apps(home) if apps is None else apps
    comms = running_comms() if comms is None else comms
    cands = candidates(home, covered_paths)
    with ThreadPoolExecutor(max_workers=workers) as ex:
        sizes = list(ex.map(lambda c: size_fn(c[3]), cands))
    rows = []
    for (id_, name, loc, path), (b, ok) in zip(cands, sizes):
        cls, src, orphan, on, why = classify(name, apps, comms)
        if not ok and cls != "terkunci":
            cls, why = "terkunci", "tidak terbaca penuh (izin macOS)"
        if b <= 0:
            continue
        rows.append(dict(id=id_, label=name, tier="detected", cls=cls, src=src, orphan=orphan, running=on, loc=loc, bytes=b, complete=ok, why=why, cost="", paths=[str(path).replace(str(home), "~")]))
    rows.sort(key=lambda r: -r["bytes"])
    return rows
