"""lab clean agents: LaunchAgent milik pengguna yang program tujuannya sudah tidak ada ("yatim").

Prinsip (fail-closed: tidak yakin = bukan yatim):
- Hanya ~/Library/LaunchAgents/*.plist milik pengguna. Tanpa sudo. LaunchDaemons dan folder sistem tidak disentuh.
- Yatim hanya bila program tujuan berupa jalur ABSOLUT yang tidak ada di disk. Plist tanpa Program/ProgramArguments, jalur relatif,
  program di disk eksternal yang sedang dilepas, atau plist tak terbaca = "unknown", tidak pernah ditawarkan.
- Label com.macminiops.* (infrastruktur sendiri) dan com.apple.* dilindungi walau tampak yatim.
- Klien hanya mengirim id (`la:<12 hex>`, hash label). Aksi memindai ulang dan mengecek ulang tepat sebelum bertindak.
- `disable`: launchctl bootout lalu ganti nama menjadi .plist.disabled (launchd mengabaikannya; kembalikan nama untuk mengaktifkan lagi).
  `trash`: bootout lalu pindah ke ~/.Trash (rename, tanpa hapus permanen).
"""

import hashlib
import os
import plistlib
import re
import subprocess
import time
from pathlib import Path

from labcli import clean
from labcli.core import HOME

PROTECTED_PREFIXES = ("com.macminiops.", "com.apple.")
# Kode alasan-dilewati untuk jadwal yang bukan yatim (dijaga tes terhadap SKIP_CODES di UI).
AGENT_SKIP = {"unknown": "agent_unknown", "protected": "agent_protected"}
ID_RE = re.compile(r"^la:[0-9a-f]{12}\Z")
SUFFIX = ".disabled"


def _id(label):
    return "la:" + hashlib.sha1(label.encode()).hexdigest()[:12]


def _dir(home):
    return Path(home or HOME) / "Library/LaunchAgents"


def _program(d):
    p = d.get("Program")
    if not p and isinstance(d.get("ProgramArguments"), list) and d["ProgramArguments"]:
        p = d["ProgramArguments"][0]
    return p if isinstance(p, str) and p else None


def _missing(prog):
    """True bila programnya pasti tidak ada. Disk eksternal yang sedang dilepas dan folder yang tidak boleh dilihat = tidak pasti (None)."""
    try:
        os.lstat(prog)
        return False
    except (FileNotFoundError, NotADirectoryError):
        parts = Path(prog).parts
        return None if parts[1:2] == ("Volumes",) and not os.path.ismount(os.path.join(*parts[:3])) else True
    except OSError:
        return None


def classify(path):
    """(label, program, state). state: ok | orphan | protected | unknown."""
    try:
        d = plistlib.loads(Path(path).read_bytes())
        label = d["Label"]
        if not isinstance(label, str) or not label:
            raise ValueError
    except Exception:
        return Path(path).stem, None, "unknown"
    prog = _program(d)
    if label.startswith(PROTECTED_PREFIXES):
        return label, prog, "protected"
    if prog is None or not prog.startswith("/"):
        return label, prog, "unknown"
    return label, prog, {False: "ok", True: "orphan", None: "unknown"}[_missing(prog)]


def scan(home=None, now=None):
    """Hanya membaca. Hasil: dict(at, rows, unreadable)."""
    base = _dir(home)
    rows, unreadable = [], False
    try:
        files = sorted(p for p in base.iterdir() if p.suffix == ".plist" and not p.is_symlink())
    except FileNotFoundError:
        files = []
    except OSError:
        files, unreadable = [], True
    for f in files:
        label, prog, state = classify(f)
        if state != "ok":
            rows.append(dict(id=_id(label), label=label[:120], file=f.name, program=(prog or "")[:200], state=state))
    return dict(at=int(now if now is not None else time.time()), rows=rows, total=len(files), unreadable=unreadable)


def _bootout(label, runner=None):
    run = runner or (lambda a: subprocess.run(a, capture_output=True, text=True, timeout=30))
    try:
        run(["/bin/launchctl", "bootout", f"gui/{os.getuid()}/{label}"])
    except (OSError, subprocess.TimeoutExpired):
        pass  # tidak termuat / tidak bisa dihentikan: berkasnya tetap ditangani


def act(action, ids, apply, home=None, now=None, runner=None, history_path=None):
    """action: disable | trash. Bentuk jawaban sama dengan `lab clean run`."""
    if action not in ("disable", "trash"):
        raise clean.CleanError("aksi tidak dikenal")
    if not ids:
        raise clean.CleanError("sebutkan id (lihat: lab clean agents scan)")
    home = Path(home or HOME)
    base = _dir(home)
    fresh = {r["id"]: r for r in scan(home, now)["rows"]}
    items, skipped = [], []
    for i in ids:
        if not ID_RE.match(i or ""):
            skipped.append(clean.skip(i, "id tidak sah", "bad_id"))
            continue
        r = fresh.get(i)
        if r is None:
            skipped.append(clean.skip(i, "jadwal sudah tidak ada atau berubah; cari ulang", "gone"))
            continue
        if r["state"] != "orphan":
            skipped.append(clean.skip(i, "bukan jadwal yatim (" + r["state"] + ")", AGENT_SKIP.get(r["state"], "changed")))
            continue
        p = base / r["file"]
        label, _, state = classify(p) if p.exists() and not p.is_symlink() else ("", None, "gone")
        if state != "orphan" or _id(label) != i or os.path.realpath(p.parent) != os.path.realpath(base):
            skipped.append(clean.skip(i, "jadwal berubah sejak dicari; cari ulang", "changed"))
            continue
        err = None
        if apply:
            _bootout(label, runner)
            try:
                if action == "disable":
                    os.rename(p, p.with_name(p.name + SUFFIX))
                else:
                    trash = home / ".Trash"
                    trash.mkdir(exist_ok=True)
                    dest = trash / p.name
                    if os.path.lexists(dest):
                        dest = trash / f"{p.stem} {int(time.time() * 1000)}{p.suffix}"
                    os.rename(p, dest)
            except OSError as x:
                err = (x.strerror or str(x))[:160]
        items.append(dict(id=i, label=label, tier="review", bytes=0, error=err))
    res = dict(dry_run=not apply, items=items, skipped=skipped, bytes=0)
    if apply:
        clean.record_history(res, ids, path=history_path)
    return res
