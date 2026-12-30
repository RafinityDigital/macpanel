"""The record of the test copies: one Git branch of a site at an address of its own, made by `macpanel preview` (preview.py).

server/preview/preview.json holds the limits, the settings per site and every copy; only this module writes it, and the panel reads it. What belongs to one copy
apart from its folder (the rules of its closed box, the config of its PHP, its temporary files) is in server/preview/<copy>/. Knows no other module but core,
because everything that must refuse a copy asks here.
"""

import contextlib
import copy
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from labcli import core
from labcli.core import die

DIR = core.OPS / "preview"
VERSION = 1
LIMITS = {"site": 5, "mac": 10, "free_gb": 10, "remind_days": 14}
NAME = re.compile(r"[a-z0-9]([a-z0-9-]{0,28}[a-z0-9])?")  # the same as newSiteRE in internal/sites/install.go
MAX_NAME = 30
BUSY = ("creating", "updating", "removing")  # states that only last as long as the command that set them
KINDS = {"go": "go", "python": "python", "nextjs": "next", "node": "node"}  # of an app in projects.py -> in the record
DAMAGED = "catatan salinan uji rusak (server/preview/preview.json), jadi tidak ada yang diubah. Pulihkan berkas itu dulu"


class Damaged(Exception):
    """The record is there but cannot be read. Nobody may conclude from it that a site is no copy."""


def file():
    return DIR / "preview.json"


def fresh():
    return {"version": VERSION, "limits": dict(LIMITS), "sites": {}, "copies": {}}


def load():
    try:
        text = file().read_text()
    except FileNotFoundError:
        return fresh()
    except (OSError, ValueError) as e:
        raise Damaged(str(e)) from e
    try:
        d = json.loads(text)
        if d["version"] != VERSION or not all(isinstance(d[k], dict) for k in ("limits", "sites", "copies")):
            raise ValueError("bentuk")
        if not all(NAME.fullmatch(n) and isinstance(c, dict) and isinstance(c.get("parent"), str) and isinstance(c.get("branch"), str) for n, c in d["copies"].items()):
            raise ValueError("salinan")
    except (ValueError, KeyError, TypeError, RecursionError) as e:
        raise Damaged(str(e)) from e
    good = {k: v for k, v in d["limits"].items() if k in LIMITS and isinstance(v, int) and not isinstance(v, bool) and v >= 0}
    return {**d, "limits": {**LIMITS, **good}}


def read():
    """load() for a command: a damaged record ends it."""
    try:
        return load()
    except Damaged:
        die(DAMAGED)


@contextlib.contextmanager
def locked():
    DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(DIR, 0o700)
    with (DIR / ".lock").open("w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def store(d):
    """In one step, and on the disk before anything that depends on it happens: this is also what `remove` goes by after a power cut."""
    tmp = DIR / f".preview.{os.getpid()}.tmp"
    try:
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
            json.dump(d, f, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, file())
    finally:
        tmp.unlink(missing_ok=True)


@contextlib.contextmanager
def change():
    """The record to change, stored when the block ends without an error."""
    with locked():
        d = read()
        yield d
        store(d)


def update(name, **kw):
    """Change what is recorded of one copy. {} when it is gone: a late write must not bring it back."""
    with change() as d:
        c = d["copies"].get(name)
        if c is None:
            return {}
        c.update(kw)
        return copy.deepcopy(c)


def get(name):
    return copy.deepcopy(read()["copies"].get(name))


def need(name):
    c = get(name) if NAME.fullmatch(name or "") else None
    if c is None:
        die("salinan uji itu tidak ada")
    return c


def of(parent):
    """The names of the copies of a site."""
    return sorted(n for n, c in read()["copies"].items() if c["parent"] == parent)


def is_copy(name):
    """Also true for a name of which only the rules of its box are left, or when the record is damaged: what is asked then must not treat it as a site."""
    try:
        if name in load()["copies"]:
            return True
    except Damaged:
        pass
    return bool(NAME.fullmatch(name or "")) and (DIR / name).is_dir()


def folder(name):
    return core.APPS_DIR / name


def owner(path):
    """The copy whose folder holds this path, or ""."""
    p, www = Path(path).resolve(), core.APPS_DIR.resolve()
    if www not in p.parents:
        return ""
    top = p.relative_to(www).parts[0]
    return top if is_copy(top) else ""


def refuse(name):
    if is_copy(name):
        die(f"{name} salinan uji. Perintah ini membuka sambungan keluarnya, jadi tidak tersedia. Pakai macpanel preview")


# ---------------------------------------------------------------- the box folder, and what the backup leaves out


def state(name):
    """server/preview/<copy>. Only for a name that can be a copy: this path is also deleted."""
    if not NAME.fullmatch(name or ""):
        raise ValueError(name)
    return DIR / name


def drop_state(name):
    shutil.rmtree(state(name), ignore_errors=True)


MARK = ".git/macpanel-copy"  # in the folder of a copy, with the token of its record. Not in what git tracks, and out of reach of the app


def own(d, token):
    """Write the mark that makes this folder the one of a copy."""
    (Path(d) / MARK).write_text(token + "\n")


def not_ours(name, c):
    """Why the folder with this name may not be touched as a copy, or "". It must be a real folder right under wwwroot that carries the token of the record: not
    a link, and not something else that was put there under the same name."""
    d, token = folder(name), c.get("token") or ""
    if d.is_symlink() or not d.is_dir():
        return "folder salinan ini tidak ada"
    try:
        there = "" if (d / ".git").is_symlink() or (d / MARK).is_symlink() else (d / MARK).read_text().strip()
    except (OSError, ValueError):
        there = ""
    return "" if re.fullmatch(r"[0-9a-f]{12}", token) and there == token else f"folder {name} bukan folder salinan ini"


def leftovers(name, token):
    """Half-made and set-aside folders of this copy. The token is in their names, so nothing else in wwwroot can be meant."""
    if not NAME.fullmatch(name) or not re.fullmatch(r"[0-9a-f]{12}", token or ""):
        return []
    return sorted(core.APPS_DIR.glob(f".{name}.{token}.*"))


def aside(name, token, what):
    return core.APPS_DIR / f".{name}.{token}.{what}"


def skipped_paths():
    """What the backup leaves out, as real paths: everything here can be made again, and the data of customers must not be in more places than needed."""
    d = load()
    out = [DIR]
    for n, c in d["copies"].items():
        out += [folder(n), *leftovers(n, c.get("token", "")), core.SITES / f"{n}.conf", core.SITES / f"{n}.conf.disabled"]
        out += [core.OPS / f"nginx/public/public-{n}.conf", core.OPS / f"nginx/auth/{n}.htpasswd"]
    return out


def databases(engine=None):
    """[(engine, name)] of the databases that belong to copies."""
    rows = [(c.get("engine"), c.get("db")) for c in load()["copies"].values()]
    return sorted((e, n) for e, n in rows if n and e in ("mariadb", "mysql", "pgsql") and engine in (None, e) and re.fullmatch(r"[a-z][a-z0-9_]{0,31}", n))


# ---------------------------------------------------------------- names


def branch_ok(b):
    """What Git accepts, without what a command could read as an option or a person cannot see."""
    if not b or len(b.encode("utf-8", "surrogateescape")) > 200 or b.startswith("-") or b == "@" or not b.isprintable():
        return False
    return subprocess.run(["/usr/bin/git", "check-ref-format", f"refs/heads/{b}"], capture_output=True).returncode == 0


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def address(site, branch, taken):
    """The name of a new copy: <site>-<branch>, shortened with a piece of the hash of both when that is too long, empty or taken. The panel shows it beforehand
    with the same rule (copyAddress in internal/sites/preview.go)."""
    s = slug(branch)
    n = f"{site}-{s}"
    if s and len(n) <= MAX_NAME and not taken(n):
        return n
    digest = hashlib.sha256(f"{site}\0{branch}".encode("utf-8", "surrogateescape")).hexdigest()
    head = site[:14].strip("-")
    for size in (4, 6, 8):
        n = "-".join(x for x in (head, s[: MAX_NAME - len(head) - size - 2].strip("-"), digest[:size]) if x)
        if not taken(n):
            return n
    die("tidak ada alamat yang bebas untuk cabang ini")


# ---------------------------------------------------------------- outgoing connections


def net_left(c, now=None):
    """Seconds that the outgoing connections of a copy may stay open: 0 = closed, -1 = until somebody closes them. Anything that is not certain counts as
    closed: a value of another kind, a clock that was put back, a period longer than can be chosen."""
    until, since = c.get("net_until"), c.get("net_from")
    if any(isinstance(x, bool) or not isinstance(x, int) for x in (until, since)):
        return 0
    if until == -1:
        return -1
    now = time.time() if now is None else now
    if not since - 5 <= now < until or until - since > max(NET.values()):
        return 0
    return max(1, int(until - now))


NET = {"1h": 3600, "8h": 8 * 3600, "always": -1, "off": 0}
