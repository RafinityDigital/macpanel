"""Databases of Docker apps in a backup: which ones are missing although they may hold something new.

backup.sh dumps every running container of a Compose service called `postgres`. Docker is often off on purpose, and a stopped database does not change, so a
missing dump is only reported when the data may be newer than the last backup that settled it."""

import calendar
import json
import math
import re
import subprocess
import time

from labcli import backuploc as loc
from labcli import docker, dockerloc

CONTAINER = re.compile(r"^([a-z0-9][a-z0-9_-]{0,60})-postgres-[0-9]+\Z")  # the same names backup.sh looks for
GRACE = 3600  # start Docker, run a backup, stop Docker: what the shutdown itself writes is not new data
PREFIX = "docker:"  # an app in the `skipped` list of a manifest, next to the database engines


def dumps(folder):
    """The projects whose database is in this backup folder."""
    try:
        names = [f.name for f in folder.iterdir()]
    except OSError:
        return set()
    return {m[1] for n in names if n.startswith("docker-") and n.endswith(".sql.gz") and (m := CONTAINER.match(n[7:-7]))}


def label(app):
    return f"{app.removeprefix(PREFIX)} (Docker)"


def has_postgres(text):
    """True when a compose file has a service called postgres. Read without a YAML parser: only the first level under `services:` counts."""
    block = re.search(r"(?m)^services:[^\n]*\n((?:[ \t#][^\n]*\n|\n)*)", text + "\n")
    names = re.findall(r"(?m)^([ \t]+)([A-Za-z0-9._-]+):", block[1]) if block else []
    return any(n == "postgres" and indent == names[0][0] for indent, n in names)


def projects():
    out = []
    for p in docker.projects():
        try:
            if has_postgres((docker.WWW / p["name"] / p["file"]).read_text(errors="replace")):
                out.append(p["name"].lower())
        except OSError:
            continue
    return out


def disk_time():
    """When Docker last wrote its data, read while it is off. 0 = Docker was never set up here; infinity = its disk cannot be read now."""
    d = dockerloc.DISKS / "colima"
    if not d.exists() and not d.is_symlink():
        return 0
    try:
        return (d / "datadisk").stat().st_mtime
    except OSError:
        return math.inf


def containers():
    """{project: time of its last change} for the database containers of a running Docker. A running one may change at any moment, one that never ran has no data."""
    out = {}
    try:
        for ln in docker._run(["ps", "-a", "--no-trunc", "--format", "{{.ID}}\t{{.Names}}\t{{.State}}"], 30).stdout.splitlines():
            cid, name, state = (ln.split("\t") + ["", ""])[:3]
            m = CONTAINER.match(name)
            if not m or state == "created":
                continue
            at = math.inf
            if state == "exited":
                end = docker._run(["inspect", "-f", "{{.State.FinishedAt}}", cid], 30).stdout.strip()
                try:
                    at = calendar.timegm(time.strptime(end[:19], "%Y-%m-%dT%H:%M:%S"))
                except ValueError:
                    pass
            out[m[1]] = max(at, out.get(m[1], 0))
    except (OSError, subprocess.TimeoutExpired):
        return {p: math.inf for p in projects()}
    return out


def settled(app, whole):
    """Time of the newest backup that had everything of this app: it holds the dump, or Docker was running and the app had no data yet. 0 = none."""
    for name, folder in whole:
        if app in dumps(folder):
            return loc.made_at(name)
        try:
            m = json.loads((folder / "manifest.json").read_text())
            state, skipped = m.get("docker") or {}, m.get("skipped") or []
            if state.get("running") and PREFIX + app not in skipped and not any(v.startswith(app + "_") for v in state.get("volumes", [])):
                return loc.made_at(name)
        except (OSError, ValueError, AttributeError, TypeError):
            continue
    return 0


def missing(folder):
    """Apps whose database is not in the backup that is being written to `folder`, and that may hold something no other backup has."""
    if docker.running():
        apps = containers()
    else:
        at = disk_time()
        apps = {p: at for p in projects()} if at else {}
    have = dumps(folder)
    apps = {a: at for a, at in apps.items() if a not in have}
    if not apps:
        return []
    rows = sorted(((i["name"], loc.root_of(i["loc"]) / i["name"]) for i in loc.listing() if i["available"]), reverse=True)
    whole = [(n, p) for n, p in rows if p != folder and not loc.incomplete(p)]
    return sorted(a for a, at in apps.items() if settled(a, whole) + GRACE < at)
