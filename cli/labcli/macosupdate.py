"""Updates of macOS itself, as macOS already found them. It looks for them on its own; this only reads the result (no network, no sudo) and never installs."""

import calendar
import platform
import plistlib
import re
from pathlib import Path

PLIST = Path("/Library/Preferences/com.apple.SoftwareUpdate.plist")
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 .()+-]{0,59}\Z")
VERSION = re.compile(r"\d{1,3}(\.\d{1,3}){0,3}\Z")
MAX = 8


def _key(v):
    return tuple(int(x) for x in v.split("."))


def read(have=None):
    """{version, updates: [{name, version}], checked}, or None when macOS has not written its result or it cannot be read. After an update the old result stays
    until macOS looks again, so a macOS version that is already installed is left out."""
    have = have or platform.mac_ver()[0]
    try:
        d = plistlib.loads(PLIST.read_bytes())
    except (OSError, ValueError, plistlib.InvalidFileException):
        return None
    if not isinstance(d, dict) or not VERSION.match(have):
        return None
    out = []
    rows = d.get("RecommendedUpdates")
    for r in rows if isinstance(rows, list) else []:
        name, ver = (str(r.get(k, "")).strip() for k in ("Display Name", "Display Version")) if isinstance(r, dict) else ("", "")
        if not NAME.match(name) or not VERSION.match(ver):
            continue
        if name.startswith("macOS") and _key(ver) <= _key(have):
            continue
        out.append({"name": name, "version": ver})
    at = d.get("LastSuccessfulDate")  # plistlib gives UTC without a time zone
    return {"version": have, "updates": out[:MAX], "checked": calendar.timegm(at.timetuple()) if hasattr(at, "timetuple") else 0}
