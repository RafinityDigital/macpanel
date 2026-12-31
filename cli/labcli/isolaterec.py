"""The record of the isolated sites: which sites run in a closed box of their own, what their owner allowed them on top of it, and until when they are on trial.

server/isolate/isolate.json is written by this module only, and the panel reads it. What the box of one site needs (the config of its PHP, its temporary files, its
logs) is in server/isolate/<site>/. Knows no other module but core, because everything that starts a program of a site asks here.

A record that is gone means that no site is isolated. One that is damaged means nothing: whoever starts a program must not take it for "not isolated".
"""

import contextlib
import fcntl
import json
import os
import re
import time
from pathlib import Path

from labcli import core
from labcli.core import die

DIR = core.OPS / "isolate"
VERSION = 1
NAME = re.compile(r"[a-z0-9]([a-z0-9-]{0,38}[a-z0-9])?")  # the same as LABEL in nginx.py
KINDS = ("read", "write", "port")  # what the owner can allow
TRIAL_DAYS = 7
MAX_ALLOWED = 50
DAMAGED = "catatan isolasi rusak (server/isolate/isolate.json), jadi tidak ada yang diubah. Pulihkan berkas itu dulu"


class Damaged(Exception):
    """The record is there but cannot be read. Nobody may conclude from it that a site is not isolated."""


def file():
    return DIR / "isolate.json"


def state(name):
    return DIR / name


def states():
    """The folders with the temporary files, logs and sessions of the isolated sites. The backup leaves them out."""
    return sorted(d for d in DIR.iterdir() if d.is_dir()) if DIR.is_dir() else []


def _good(name, s):
    allow = s.get("allow", [])
    return (
        NAME.fullmatch(name)
        and s.get("on") in (True, False)
        and all(isinstance(s.get(k, 0), int) for k in ("since", "trial_until", "rules"))
        and all(isinstance(x, int) for x in s.get("ports", []))
        and isinstance(allow, list)
        and all(isinstance(a, dict) and a.get("kind") in KINDS and isinstance(a.get("what"), str) for a in allow)
    )


def load():
    try:
        text = file().read_text()
    except FileNotFoundError:
        return {"version": VERSION, "sites": {}}
    except (OSError, ValueError) as e:
        raise Damaged(str(e)) from e
    try:
        d = json.loads(text)
        if d["version"] != VERSION or not isinstance(d["sites"], dict) or not all(isinstance(s, dict) and _good(n, s) for n, s in d["sites"].items()):
            raise ValueError("bentuk")
    except (ValueError, KeyError, TypeError, RecursionError) as e:
        raise Damaged(str(e)) from e
    return d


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
    tmp = file().with_name(".isolate.json.tmp")
    tmp.unlink(missing_ok=True)
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        json.dump(d, f, indent=1)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(file())


def update(name, **change):
    """Change what is recorded for a site; it is added when it is not there yet. Returns its new record."""
    with locked():
        d = load()
        s = {"on": False, "since": 0, "trial_until": 0, "rules": 0, "allow": [], "ports": [], "sockets": [], **d["sites"].get(name, {}), **change}
        d["sites"][name] = s
        store(d)
    return s


def forget(name):
    with locked():
        d = load()
        if d["sites"].pop(name, None) is not None:
            store(d)


def of(name):
    """What is recorded for a site that is isolated, or None. Raises Damaged."""
    s = load()["sites"].get(name)
    return s if s and s["on"] else None


def names():
    return sorted(n for n, s in load()["sites"].items() if s["on"])


def on_trial(s, now=None):
    """While it lasts, reading outside the box is allowed and written down. Never the keys, the panel or the backups."""
    return s.get("trial_until", 0) > (time.time() if now is None else now)


def allowed(s, kind):
    return [a["what"] for a in s.get("allow", []) if a["kind"] == kind]


def owner(d):
    """The isolated site that a folder belongs to, by the folder that was recorded when it was isolated; None when there is none. Raises Damaged."""
    d = Path(d).resolve()
    hit = [(Path(s["dir"]), n) for n, s in load()["sites"].items() if s["on"] and s.get("dir") and (d == Path(s["dir"]) or Path(s["dir"]) in d.parents)]
    return max(hit, key=lambda x: len(x[0].parts))[1] if hit else None
