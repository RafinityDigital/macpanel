"""Versi aktif tiap mesin database: satu sumber kebenaran.

Berkas ~/.config/macminiops/db-versions.json menyimpan {"mariadb": "11.8", "mysql": "8.4", "pgsql": "17"}. Bila tidak ada,
dipakai nilai bawaan (yang berjalan saat fitur ini dibuat). Semua kode yang butuh nama formula, folder bin, atau label
membaca dari sini, supaya `lab db switch` cukup mengubah satu nilai.
"""

import json
import os
import re
from pathlib import Path

BREW_OPT = "/opt/homebrew/opt"
VAR = "/opt/homebrew/var"

DEFAULTS = {"mariadb": "11.8", "mysql": "8.4", "pgsql": "17"}
FORMULA = {"mariadb": "mariadb", "mysql": "mysql", "pgsql": "postgresql"}
LABEL = {"mariadb": "MariaDB", "mysql": "MySQL", "pgsql": "PostgreSQL"}
DUMPS = {"pgsql": "postgres-all.sql.gz", "mysql": "mysql-all.sql.gz", "mariadb": "mariadb-all.sql.gz"}  # nama dump di folder backup (ditulis cli/backup.sh)
VER_RE = re.compile(r"^[0-9]{1,2}(\.[0-9]{1,2})?\Z")  # PG: 17, 18. MySQL/MariaDB: 8.4, 11.8, 10.11


def conf_path():
    return Path(os.environ.get("MACPANEL_DB_VERSIONS") or (Path.home() / ".config/macminiops/db-versions.json"))


def load(path=None):
    p = Path(path) if path else conf_path()
    try:
        d = json.loads(p.read_text())
    except (OSError, ValueError):
        d = {}
    out = dict(DEFAULTS)
    for k, v in (d if isinstance(d, dict) else {}).items():
        if k in DEFAULTS and isinstance(v, str) and VER_RE.match(v):
            out[k] = v
    return out


def save(eng, ver, path=None):
    if eng not in DEFAULTS or not VER_RE.match(ver):
        raise ValueError("mesin atau versi tidak valid")
    p = Path(path) if path else conf_path()
    cur = load(p)
    cur[eng] = ver
    try:
        extra = json.loads(p.read_text()).get("service")
    except (OSError, ValueError, AttributeError):
        extra = None
    if isinstance(extra, dict):
        cur["service"] = extra
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(cur, indent=2) + "\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)


SERVICE_DEFAULT = {"mariadb": "launchd", "mysql": "brew", "pgsql": "brew"}
SERVICE_ID = {"mariadb": "mariadb", "mysql": "mysql", "pgsql": "postgresql"}  # id di services.CATALOG (`lab service start <id>`)
LAUNCHD_LABEL = {"mariadb": "com.macminiops.mariadb", "mysql": "com.macminiops.mysql"}


def service_kind(eng, path=None):
    """Cara layanan dijalankan: 'brew' (brew services) atau 'launchd' (plist com.macminiops.*). MySQL berpindah ke launchd
    setelah `lab db switch`, karena brew services memaksa datadir tetap var/mysql."""
    p = Path(path) if path else conf_path()
    try:
        v = json.loads(p.read_text()).get("service", {}).get(eng)
    except (OSError, ValueError, AttributeError):
        v = None
    return v if v in ("brew", "launchd") and (v == "brew" or eng in LAUNCHD_LABEL) else SERVICE_DEFAULT[eng]


def save_service(eng, kind, path=None):
    if eng not in SERVICE_DEFAULT or kind not in ("brew", "launchd") or (kind == "launchd" and eng not in LAUNCHD_LABEL):
        raise ValueError("mesin atau jenis layanan tidak valid")
    p = Path(path) if path else conf_path()
    try:
        raw = json.loads(p.read_text())
        raw = raw if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        raw = {}
    raw.setdefault("service", {})[eng] = kind
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(raw, indent=2) + "\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)


def active(eng):
    return load()[eng]


def formula(eng, ver=None):
    return f"{FORMULA[eng]}@{ver or active(eng)}"


def bindir(eng, ver=None):
    return f"{BREW_OPT}/{formula(eng, ver)}/bin/"


def label(eng, ver=None):
    return f"{LABEL[eng]} {ver or active(eng)}"


def datadir(eng, ver=None):
    """Folder data versi itu. PostgreSQL selalu per versi. MySQL dan MariaDB: folder tetap bawaan Homebrew, atau folder berakhiran versi setelah `lab db switch`."""
    v = ver or active(eng)
    if eng == "pgsql":
        return f"{VAR}/{FORMULA[eng]}@{v}"
    own = f"{VAR}/{FORMULA[eng]}-{v}"
    return own if os.path.isdir(own) else f"{VAR}/{eng}"
