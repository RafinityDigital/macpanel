"""WebRTC in the browser: what can be closed from a normal account (without root), and what you have to set yourself in the browser.

WebRTC can use UDP directly, outside the system proxy, so that a site sees the IP without the proxy.

- Firefox reads policies from ~/Library/Preferences/org.mozilla.firefox without sudo (documented by Mozilla), so it can be turned off from here:
  Preferences > media.peerconnection.enabled = false, locked. An administrator policy always wins; DisableMacOSUserPolicies turns this path off.
- Chrome, Edge, and Brave: `defaults write` in a normal account only gives a policy of level "recommended", while WebRtcIPHandling (Chrome/Brave) and
  WebRtcLocalhostIpHandling (Edge) are documented only for the mandatory level, which needs a device profile. So there is no switch here, only manual steps.
- Safari has no documented user setting for this.
"""

import json
import os
import plistlib
import subprocess
import sys

from labcli import proxysrc as P
from labcli.core import PROG

STATE = P.HOME / ".config" / "macminiops" / "webrtc.json"
APPS = {
    "chrome": "Google Chrome",
    "edge": "Microsoft Edge",
    "brave": "Brave Browser",
    "firefox": "Firefox",
    "safari": "Safari",
}
APP_DIRS = ("/Applications", str(P.HOME / "Applications"))
DEFAULTS = "/usr/bin/defaults"
USER_DOMAIN = str(P.HOME / "Library" / "Preferences" / "org.mozilla.firefox")
ADMIN_DOMAIN = "/Library/Preferences/org.mozilla.firefox"
PREF = "media.peerconnection.enabled"
WANT = {"EnterprisePoliciesEnabled": True, f"Preferences__{PREF}__Value": False, f"Preferences__{PREF}__Status": "locked"}
NEED = {
    "missing": "Firefox tidak terpasang",
    "admin": "kebijakan administrator di Mac ini mengatur Firefox, jadi pengaturan dari akun biasa tidak dipakai",
    "custom": "Firefox sudah punya kebijakan Preferences sendiri; ubah di sana supaya tidak tertimpa",
}


def installed(name):
    return any(os.path.isdir(f"{d}/{name}.app") for d in APP_DIRS)


def read_domain(domain, run):
    r = run([DEFAULTS, "export", domain, "-"])
    try:
        d = plistlib.loads((r.stdout or "").encode()) if r.returncode == 0 else {}
        return d if isinstance(d, dict) else {}
    except (ValueError, plistlib.InvalidFileException):
        return {}


def firefox(run):
    """{"on", "why"}: why = a code in NEED when the switch cannot be used."""
    user, admin = read_domain(USER_DOMAIN, run), read_domain(ADMIN_DOMAIN, run)
    on = all(k in user and type(user[k]) in (type(v), int) and user[k] == v for k, v in WANT.items())
    why = ""
    if not installed(APPS["firefox"]):
        why = "missing"
    elif admin.get("DisableMacOSUserPolicies") or any(k == "Preferences" or k.startswith("Preferences__") for k in admin):
        why = "admin"
    elif "Preferences" in user:
        why = "custom"
    return {"on": on and not why, "why": why}


def status(run=None):
    run = run or P._run
    rows = []
    for bid, name in APPS.items():
        if installed(name):
            rows.append({"id": bid, "name": name, "can_set": False, "on": None, "why": ""})
            if bid == "firefox":
                f = firefox(run)
                rows[-1] |= {"can_set": not f["why"], "on": f["on"], "why": f["why"]}
    return {"browsers": rows}


def _set(key, v, run):
    kind = {bool: "-bool", int: "-int", float: "-float", str: "-string"}[type(v)]
    r = run([DEFAULTS, "write", USER_DOMAIN, key, kind, str(v).lower() if isinstance(v, bool) else str(v)])
    if r.returncode:
        raise P.SourceError("gagal menulis pengaturan Firefox")


def _restore(prev, run, now):
    """Put back only the values that still belong to the panel; those changed by someone else are left alone."""
    for key, want in WANT.items():
        if now.get(key) != want:
            continue
        if key in prev:
            _set(key, prev[key], run)
        elif run([DEFAULTS, "delete", USER_DOMAIN, key]).returncode:
            raise P.SourceError("gagal menulis pengaturan Firefox")


def _load_prev():
    try:
        d = json.loads(STATE.read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def turn_on(run=None):
    run = run or P._run
    f = firefox(run)
    if f["why"]:
        raise P.SourceError(NEED[f["why"]])
    if f["on"]:
        return
    user = read_domain(USER_DOMAIN, run)
    prev = {k: user[k] for k in WANT if k in user}
    if any(type(v) not in (bool, int, float, str) for v in prev.values()):
        raise P.SourceError(NEED["custom"])
    STATE.parent.mkdir(parents=True, exist_ok=True)
    if not STATE.exists():  # turning it on again must not overwrite the record of the very first value
        P.write_private(STATE, json.dumps(prev))
    try:
        for k, v in WANT.items():
            _set(k, v, run)
        if not firefox(run)["on"]:
            raise P.SourceError("gagal menulis pengaturan Firefox")
    except P.SourceError:
        turn_off(run)
        raise


def turn_off(run=None):
    run = run or P._run
    prev = _load_prev()
    if not STATE.exists():
        if not firefox(run)["on"]:
            return
        prev = {"EnterprisePoliciesEnabled": True}  # no record: only the WebRTC policy is released, others may still be in use
    _restore(prev, run, read_domain(USER_DOMAIN, run))
    STATE.unlink(missing_ok=True)


def webrtc_cmd(a):
    try:
        if a.act == "status":
            print(json.dumps(status(), ensure_ascii=False))
        elif a.act == "on":
            turn_on()
            print("OK: WebRTC di Firefox dimatikan; buka ulang Firefox")
        else:
            turn_off()
            print("OK: pengaturan WebRTC Firefox dikembalikan; buka ulang Firefox")
        return 0
    except P.SourceError as e:
        print(f"{PROG}:", e, file=sys.stderr)
        return 1
    except subprocess.TimeoutExpired:
        print(f"{PROG}: gagal membaca pengaturan browser", file=sys.stderr)
        return 1
