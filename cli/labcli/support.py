"""macpanel support: until when the versions on this Mac get security fixes, and what uses them.

The dates come from eol.json, which is made by scripts/eol.py for every release, so nothing is asked over the network. A version that is not in the table is left
out instead of guessed."""

import datetime
import json
import os
import re
from pathlib import Path

from labcli import dbver, php, pkgaudit, repos, runtime
from labcli.core import HOME, MISE, PHPS, sh
from labcli.phpenv import php_home

TABLE = Path(__file__).with_name("eol.json")
STATE = HOME / ".config/macminiops/support.json"
SOON = 90  # days
NAMES = {"php": "PHP", "node": "Node", "python": "Python", "go": "Go", "pgsql": "PostgreSQL", "mysql": "MySQL", "mariadb": "MariaDB", "redis": "Redis", "laravel": "Laravel"}
REDIS = Path("/opt/homebrew/opt/redis")


def table():
    return json.loads(TABLE.read_text())


def cycle(version, known):
    """The row of the table for this version: 8.4.29 -> 8.4, 24.1.0 -> 24. None when the table does not know it."""
    n = re.findall(r"\d+", version)
    return next((c for c in (".".join(n[:2]), n[0] if n else "") if c and c in known), None)


def state(eol, support, today):
    """(ended | soon | security | ok, days until the end; None = no date yet)."""
    if not eol:
        return "ok", None
    left = (datetime.date.fromisoformat(eol) - today).days
    if left < 0:
        return "ended", left
    if left <= SOON:
        return "soon", left
    return ("security" if support and support < today.isoformat() else "ok"), left


def cellar(link):
    """8.4.2_1 -> 8.4.2: the version of a Homebrew formula, from where its link in opt leads."""
    return os.path.basename(os.path.realpath(link)).split("_")[0] if os.path.islink(link) else ""


def tools():
    try:
        d = json.loads(sh([MISE, "ls", "--json"]).stdout or "{}") if Path(MISE).exists() else {}
    except (ValueError, OSError):
        d = {}
    return d if isinstance(d, dict) else {}


def installed():
    """[(kind, version, what uses it)] on this Mac. ":default" = what a command without a version runs, ":server" = the running database; no site can have such a name."""
    out = []
    for v in PHPS:
        if php_home(v).exists():
            used, tasks = php.users(v)
            out.append(("php", cellar(php_home(v)) or v, used + tasks))
    have = tools()
    for kind in ("node", "python", "go"):
        for x in have.get(kind) or []:
            if isinstance(x, dict) and x.get("installed") and x.get("version"):
                v = str(x["version"])
                out.append((kind, v, runtime.users(kind, v) + ([":default"] if x.get("active") else [])))
    for eng, v in dbver.load().items():
        home = Path(dbver.bindir(eng, v)).parent
        if home.exists():
            out.append((eng, cellar(home) or v, [":server"]))
    if cellar(REDIS):
        out.append(("redis", cellar(REDIS), [":server"]))
    laravel = {}
    for d, locks in pkgaudit.find(repos.roots()).items():
        v = framework(d / "composer.lock") if "composer.lock" in locks else ""
        if v:
            laravel.setdefault(v, []).append(repos.tilde(d))
    return out + [("laravel", v, sorted(where)) for v, where in sorted(laravel.items())]


def framework(lock):
    """The version of Laravel in a composer.lock, or ""."""
    try:
        d = json.loads(lock.read_text(errors="replace")) if lock.stat().st_size < pkgaudit.MAX_LOCK else {}
        return next((str(p["version"]).lstrip("v") for p in d.get("packages") or [] if p.get("name") == "laravel/framework"), "")
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        return ""


def rows(today=None):
    today, t = today or datetime.date.today(), table()
    out = []
    for kind, version, used in installed():
        known = t["kinds"].get(kind) or {}
        c = cycle(version, known)
        if c is None:
            continue
        st, days = state(known[c]["eol"], known[c]["support"], today)
        out.append({"kind": kind, "name": NAMES[kind], "version": version, "cycle": c, "eol": known[c]["eol"], "support": known[c]["support"], "state": st, "days": days, "used": used})
    order = {"ended": 0, "soon": 1, "security": 2, "ok": 3}
    out.sort(key=lambda r: (order[r["state"]], not r["used"], r["eol"] or "9999", r["name"]))
    return {"made": t["made"], "rows": out}


def cmd(_):
    got = rows()
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_name(STATE.name + ".tmp")
    tmp.write_text(json.dumps(got, indent=1))
    os.chmod(tmp, 0o600)
    os.replace(tmp, STATE)
    print(json.dumps(got))
