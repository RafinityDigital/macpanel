"""History of the runs of a worker or cron job, as taskrun.sh writes it down."""

import json
import os
import re
import shutil
import time
from pathlib import Path

from labcli import core, isolaterec, launchd
from labcli.core import HOME, die

SOURCE = Path(__file__).with_name(launchd.RUNNER)
RUNNER = HOME / ".config/macminiops" / launchd.RUNNER
APP = "LabApp"  # in the definition of the worker of an app: what projects.py recorded of it. With `dotenv` it is started with the values of its .env
PYTHON = "/usr/bin/python3"  # stays where it is; the one that runs this command can go away with an update of Homebrew
HISTORY = HOME / "Library/Logs/lab/history"
DAY = 86400
MAX_ROWS = 200


def place(name=launchd.RUNNER):
    """Put the script where the tasks expect it. Replaced in one step: a task can start at this very moment."""
    text, target = SOURCE.with_name(name).read_bytes(), RUNNER.with_name(name)
    if target.exists() and target.read_bytes() == text:
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{name}.{os.getpid()}")
    tmp.write_bytes(text)
    tmp.chmod(0o755)
    tmp.replace(target)


def with_env(p):
    """The definition of an app that does not read .env itself, with the program in front that does."""
    app = p.get(APP)
    if not isinstance(app, dict) or not app.get("dotenv"):
        return p
    place(launchd.LOADER)
    return {**p, "ProgramArguments": [PYTHON, "-I", str(RUNNER.with_name(launchd.LOADER)), f"{p['WorkingDirectory']}/.env", *p["ProgramArguments"]]}


def wrapped(kind, name, p):
    """The definition that launchd gets. A project on an external disk stays as it is: macOS gives access to that disk per program, and the permission was
    given to php or node, not to bash."""
    p, d = with_env(p), str(p.get("WorkingDirectory", ""))
    if Path(d).resolve().parts[:2] == ("/", "Volumes"):
        return p
    place()
    return {**p, "ProgramArguments": ["/bin/bash", str(RUNNER), f"{kind}.{name}", str(p.get("StandardOutPath", "/dev/null")), *box(p), *p["ProgramArguments"]]}


def box(p):
    """What goes in front of a task that runs code of an isolated site. A task that only opens an address runs none."""
    try:
        site = isolaterec.owner(p.get("WorkingDirectory") or "/") if p.get("LabType") != "url" else None
    except isolaterec.Damaged:
        die(isolaterec.DAMAGED)
    # launchd does not know where MacPanel is, and in another folder than ~/MacPanel the command would not find the record
    return ["/usr/bin/env", f"MACPANEL_HOME={core.ROOT}", core.LABBIN, *launchd.BOX, site] if site else []


def read(kind, name):
    """[{start, end, code}] oldest first; end and code are None while it runs, or when it was cut off (power, kill -9)."""
    try:
        lines = (HISTORY / f"{kind}.{name}").read_text(errors="replace").splitlines()
    except OSError:
        return []
    runs = {}
    for x in lines:
        if m := re.fullmatch(r"S (\d{1,12})", x):
            runs.setdefault(int(m[1]), {"start": int(m[1]), "end": None, "code": None})
        elif m := re.fullmatch(r"E (\d{1,12}) (\d{1,12}) (\d{1,3})", x):
            runs[int(m[1])] = {"start": int(m[1]), "end": max(int(m[1]), int(m[2])), "code": int(m[3])}
    return [runs[k] for k in sorted(runs)]


def output(kind, name, start):
    try:
        return (HISTORY / f"{kind}.{name}.out" / str(start)).read_text(errors="replace")
    except OSError:
        return ""


def report(kind, name, running, recording, now=None):
    """What the panel shows: the newest runs, and the last 24 hours in numbers."""
    now = int(now or time.time())
    runs = read(kind, name)
    for i, r in enumerate(runs):
        r["state"] = "ok" if r["code"] == 0 else "failed" if r["end"] else "running" if running and i == len(runs) - 1 else "cut"
        if r["code"] in (129, 130, 131, 143):
            r["state"] = "stopped"  # told to stop: paused, edited, restarted, or the Mac was shut down
    day = [r for r in runs if (r["end"] or now) >= now - DAY]
    took = sorted(r["end"] - r["start"] for r in day if r["state"] == "ok")
    rows = runs[::-1][:MAX_ROWS]
    failed = [r for r in runs[::-1][MAX_ROWS:] if r["state"] == "failed"][:50]  # older failures are what one comes to look for
    rows += failed
    for r in rows:
        r["output"] = output(kind, name, r["start"]) if r["state"] == "failed" else ""
    return {
        "name": name,
        "recording": recording,
        "now": now,
        "day": {"runs": len(day), "failed": sum(r["state"] == "failed" for r in day), "median": took[len(took) // 2] if took else None, "longest": took[-1] if took else None},
        "runs": rows,
    }


def show(kind, names, running, recording, as_json):
    """running, recording: functions of the name."""
    out = [report(kind, n, running(n), recording(n)) for n in names]
    if as_json:
        print(json.dumps({"tasks": out}))
        return
    for r in out:
        print(f"== {r['name']}: {r['day']['runs']} kali dalam 24 jam, {r['day']['failed']} gagal")
        if not r["runs"]:
            print("belum ada riwayat")
        for x in r["runs"][:40]:
            took = f"{x['end'] - x['start']} dtk" if x["end"] else "-"
            word = {"ok": "berhasil", "failed": f"gagal (kode {x['code']})", "running": "berjalan", "cut": "terputus", "stopped": "dihentikan"}[x["state"]]
            print(f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(x['start']))}  {took:>9}  {word}")


def forget(kind, name):
    """A new task with an old name starts with an empty history."""
    (HISTORY / f"{kind}.{name}").unlink(missing_ok=True)
    shutil.rmtree(HISTORY / f"{kind}.{name}.out", ignore_errors=True)
