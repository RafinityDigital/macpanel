"""What the closed box of a site refused, out of the log of macOS: where the site wanted to go, which program asked, and what the owner could allow.

macOS writes a line for every refusal, with the mark that isolatebox.py gave the rule. It keeps those for about half a day, so collect() adds them up in
server/isolate/<site>/denied.json. The names of files in there are chosen by whoever runs code in the site: they are cleaned before anything shows them.
"""

import contextlib
import json
import os
import re
import subprocess
import time
from pathlib import Path

from labcli import core, isolatebox
from labcli import isolaterec as rec

LOG = "/usr/bin/log"
WANTED = f'process == "kernel" AND sender == "Sandbox" AND (eventMessage CONTAINS "{isolatebox.SOFT}:" OR eventMessage CONTAINS "{isolatebox.HARD}:")'
LINE = re.compile(r"Sandbox: (?P<program>.{1,64}?)\(\d+\) (?P<how>deny(?:\(\d+\))?|allow) (?P<op>[a-z][a-z0-9*-]*)(?: (?P<what>.*))?", re.S)
AGAIN = re.compile(r"^(\d+) duplicate reports? for ")
FIRST, OVERLAP, MOST = 900, 5, 6 * 3600  # seconds to look back: the first time, more than since the last time, and at most (an hour takes about two seconds)
MAX_ROWS, MAX_TEXT = 200, 400
TIMEOUT = 120


def clean(s):
    return "".join(c if c.isprintable() else "?" for c in s)[:MAX_TEXT]


def parse(message):
    """(site, row) of one line of the log, or None. The mark is the last line: a name of a file can hold line breaks, and a mark of another site."""
    body, _, last = message.rstrip("\n").rpartition("\n")
    m = re.fullmatch(rf"({isolatebox.SOFT}|{isolatebox.HARD}):({rec.NAME.pattern})", last)
    if not m:
        return None
    times = 1
    if d := AGAIN.match(body):
        times, body = int(d[1]), body[d.end() :]
    x = LINE.match(body)
    if not x:
        return None
    op, what = x["op"], x["what"] or ""
    if op == "file-read-metadata" and Path(what).is_dir():
        return None  # on its way to a file, a program asks about every folder above it
    return m[2], {
        "program": clean(x["program"]),
        "op": op,
        "what": clean(what),
        "times": times,
        "trial": x["how"] == "allow",
        "never": m[1] == isolatebox.HARD,
        "offer": offer(op, what) if m[1] == isolatebox.SOFT else None,
    }


def words(op):
    return (
        "menulis"
        if op.startswith("file-write")
        else "membaca"
        if op.startswith("file-")
        else "menghubungi"
        if op.startswith("network-out")
        else "membuka port"
        if op.startswith("network-")
        else "menjalankan"
        if op == "process-exec"
        else op
    )


def offer(op, what):
    """What the owner could allow for this: ["read", folder], ["write", folder], ["port", number]; None when there is nothing to allow."""
    if op.startswith("network-") and (m := re.fullmatch(r"(?:remote|local):(?:\*|localhost|127\.0\.0\.1):(\d{1,5})", what)):
        return ["port", m[1]]
    if op.startswith("file-") and what.startswith("/") and what.isprintable():
        p = Path(what)
        return ["write" if op.startswith("file-write") else "read", str(p if p.is_dir() else p.parent)]
    return None


def fetch(seconds):
    """[(time, message)] of the last seconds; None when macOS does not give them (only an administrator may read the log)."""
    try:
        r = subprocess.run([LOG, "show", "--last", f"{int(seconds)}s", "--style", "ndjson", "--predicate", WANTED], capture_output=True, text=True, timeout=TIMEOUT, errors="replace")
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode:
        return None
    out = []
    for x in r.stdout.splitlines():
        with contextlib.suppress(ValueError, KeyError, TypeError):
            d = json.loads(x)
            out.append((time.mktime(time.strptime(d["timestamp"][:19], "%Y-%m-%d %H:%M:%S")), d["eventMessage"]))
    return out


# ---------------------------------------------------------------- what is kept


def file(name):
    return rec.state(name) / "denied.json"


def read(name):
    try:
        d = json.loads(file(name).read_text())
        return {"at": int(d["at"]), "rows": [r for r in d["rows"] if isinstance(r, dict)]}
    except (OSError, ValueError, KeyError, TypeError):
        return {"at": 0, "rows": []}


def write(name, d):
    tmp = file(name).with_name(".denied.json.tmp")
    tmp.unlink(missing_ok=True)
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        json.dump(d, f)
    tmp.replace(file(name))


def merged(rows, new):
    """The rows with the new ones added up: one row for each program, action and place. The newest stay when there are too many."""
    by = {(r["program"], r["op"], r["what"], r["never"]): dict(r) for r in rows}
    for at, r in new:
        k = (r["program"], r["op"], r["what"], r["never"])
        was = by.get(k)
        by[k] = {**r, "times": r["times"] + (was["times"] if was else 0), "first": was["first"] if was else int(at), "last": max(int(at), was["last"] if was else 0)}
    return sorted(by.values(), key=lambda r: (-r["last"], r["what"]))[:MAX_ROWS]


def collect(now=None):
    """Read what was refused since the last time, for every isolated site. False when the log cannot be read."""
    now = int(now or time.time())
    sites = {n: read(n) for n in rec.names()}
    if not sites:
        return True
    since = min((d["at"] or now - FIRST) for d in sites.values())
    found = fetch(min(max(now - since, 0) + OVERLAP, MOST))
    if found is None:
        return False
    new = {n: [] for n in sites}
    for at, message in found:
        got = parse(message)
        if got and got[0] in new and at > sites[got[0]]["at"]:
            new[got[0]].append((at, got[1]))
    for n, d in sites.items():
        last = max([int(at) for at, _ in new[n]], default=d["at"] or since)
        with contextlib.suppress(OSError):
            write(n, {"at": last, "rows": merged(d["rows"], new[n])})
    return True


def rows(name, allowed=()):
    """What is shown: without what the owner has allowed in the meantime, and one row for what is one sentence to the reader."""
    ok = {(a["kind"], a["what"]) for a in allowed}

    def covered(r):
        if not r.get("offer"):
            return False
        kind, what = r["offer"]
        if kind == "port":
            return ("port", what) in ok
        kinds = ("read", "write") if kind == "read" else ("write",)
        return any(k in kinds and (Path(w) == Path(what) or Path(w) in Path(what).parents) for k, w in ok if k != "port")

    out = {}
    for r in read(name)["rows"]:  # the newest first
        k = (r["program"], words(r["op"]), r["what"], r["never"])
        if covered(r):
            continue
        if was := out.get(k):  # opening one file asks for its data and for its size
            was |= {"times": max(was["times"], r["times"]), "first": min(was["first"], r["first"])}
        else:
            out[k] = dict(r)
    return list(out.values())


def too_wide(p):
    """Folders that nobody can allow as a whole: with them the box would hold nothing back."""
    home = core.HOME.resolve()
    return (
        p == home
        or p in home.parents
        or p in (home / "Library", home / "Library/Caches", isolatebox.bait_folder().resolve(), Path("/Users"), Path("/Volumes"), core.ROOT.resolve(), core.APPS_DIR.resolve())
    )
