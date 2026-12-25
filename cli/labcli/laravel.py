"""lab laravel detect: Laravel projects served by nginx, plus suggestions for the scheduler cron and the queue worker.

Read-only. It creates nothing; use the existing `lab job add` / `lab worker add` for that.
Only one value is read from .env (QUEUE_CONNECTION); the rest is never touched or printed.
"""

import json
import plistlib
import re
from pathlib import Path

from labcli.core import ROOT, SITES
from labcli.worker import AGENTS, TASK_NAME_RE

WWW = ROOT / "wwwroot"
MAX_FILE = 300_000
MAX_SCAN = 4000
SKIP_DIRS = {"vendor", "node_modules", ".git", "storage", "public", "bootstrap", "database", "tests", "resources"}

SCHED_RE = re.compile(r"(?:\$schedule\s*->|Schedule\s*::)\s*(?:command|call|job|exec)\s*\(")
QUEUE_USE_RE = re.compile(r"ShouldQueue|::dispatch(?:Sync|AfterResponse)?\s*\(|\bdispatch\s*\(\s*new\b|Bus\s*::\s*dispatch|->onQueue\s*\(")
CONN_RE = re.compile(r"^QUEUE_CONNECTION\s*=\s*[\"']?([A-Za-z0-9_-]{1,20})[\"']?\s*(?:#.*)?$", re.M)
VERSION_RE = re.compile(r"^[\^~<>=!|, 0-9.*xX-]{1,30}\Z")
SOCK_RE = re.compile(r"php-fpm-dev-([0-9]+\.[0-9]+)\.sock")
ROOT_RE = re.compile(r"^\s*root\s+([^;\s]+)\s*;", re.M)

SCHEDULER_CMD = "php artisan schedule:run"
WORKER_CMD = "php artisan queue:work --tries=3 --sleep=3 --max-time=3600"
HORIZON_CMD = "php artisan horizon"


def _read(p, limit=MAX_FILE):
    try:
        if p.is_symlink() or not p.is_file():
            return ""
        with p.open("rb") as f:
            return f.read(limit).decode("utf-8", "replace")
    except OSError:
        return ""


def _strip_comments(src):
    out = []
    for line in src.splitlines():
        s = line.strip()
        if s.startswith(("//", "#", "*", "/*")):
            continue
        out.append(line)
    return "\n".join(out)


def _count_schedule(project):
    n = 0
    for rel in ("app/Console/Kernel.php", "routes/console.php"):
        n += len(SCHED_RE.findall(_strip_comments(_read(project / rel))))
    return n


def _queue_users(project):
    """Number of PHP files in app/ and Modules/ that use the queue (dispatch, ShouldQueue). Limited to keep it fast."""
    seen = hits = 0
    for top in ("app", "Modules"):
        base = project / top
        if not base.is_dir() or base.is_symlink():
            continue
        stack = [base]
        while stack and seen < MAX_SCAN:
            d = stack.pop()
            try:
                entries = sorted(d.iterdir())
            except OSError:
                continue
            for e in entries:
                if e.is_symlink():
                    continue
                if e.is_dir():
                    if e.name not in SKIP_DIRS:
                        stack.append(e)
                elif e.suffix == ".php":
                    seen += 1
                    if seen > MAX_SCAN:
                        break
                    if QUEUE_USE_RE.search(_read(e, 120_000)):
                        hits += 1
    return hits


def _connection(project):
    m = CONN_RE.search(_read(project / ".env", 60_000))
    return m.group(1).lower() if m else ""


def _composer(project):
    try:
        d = json.loads(_read(project / "composer.json", 200_000) or "{}")
    except ValueError:
        return "", False
    req = d.get("require") or {}
    ver = req.get("laravel/framework", "") if isinstance(req, dict) else ""
    horizon = isinstance(req, dict) and "laravel/horizon" in req
    return (ver if isinstance(ver, str) and VERSION_RE.fullmatch(ver) else ""), horizon


def _tasks():
    """The jobs and workers that already exist: (kind, name, working directory, arguments)."""
    out = []
    for kind in ("job", "worker"):
        for p in sorted(AGENTS.glob(f"com.lab.{kind}.*.plist")):
            try:
                d = plistlib.loads(p.read_bytes())
            except Exception:  # plistlib raises ExpatError for truncated XML, and that is not a ValueError
                continue
            name = p.name[len(f"com.lab.{kind}.") : -len(".plist")]
            out.append((kind, name, str(d.get("WorkingDirectory", "")), " ".join(str(x) for x in d.get("ProgramArguments", []))))
    return out


def projects():
    tasks = _tasks()
    res = []
    www = WWW.resolve()
    for conf in sorted(SITES.glob("*.conf")):
        text = _read(conf, 60_000)
        m = ROOT_RE.search(text)
        if not m:
            continue
        pub = Path(m.group(1))
        if pub.name != "public":
            continue
        try:
            proj = pub.parent.resolve()
        except OSError:
            continue
        if www not in proj.parents or not (proj / "artisan").is_file():
            continue
        site = conf.stem
        sock = SOCK_RE.search(text)
        ver, horizon = _composer(proj)
        n_sched = _count_schedule(proj)
        conn = _connection(proj)
        users = _queue_users(proj)
        sched_task = next((n for k, n, wd, args in tasks if k == "job" and wd == str(proj) and "schedule:run" in args), "")
        workers = [n for k, n, wd, args in tasks if k == "worker" and wd == str(proj) and ("queue:work" in args or "horizon" in args)]
        if sched_task:
            sstate = "present"
        else:
            sstate = "recommended" if n_sched > 0 else "unused"
        if workers:
            wstate = "present"
        elif conn in ("sync", "null"):
            wstate = "sync"
        elif users == 0:
            wstate = "unused"
        elif conn == "":
            wstate = "check"
        else:
            wstate = "recommended"
        base = site[:29].rstrip("-")
        res.append(
            dict(
                site=site,
                root=str(proj),
                php=sock.group(1) if sock else "",
                laravel=ver,
                schedule=dict(count=n_sched, task=sched_task, state=sstate, name=f"{base}-scheduler", cmd=SCHEDULER_CMD, every="1m"),
                queue=dict(connection=conn, users=users, horizon=horizon, workers=workers, state=wstate, name=f"{base}-queue", cmd=HORIZON_CMD if horizon else WORKER_CMD),
            )
        )
    for r in res:
        # the task name must pass the rules of lab worker/job; otherwise it is empty (the UI does not offer to create it)
        for part in (r["schedule"], r["queue"]):
            if not TASK_NAME_RE.match(part["name"]):
                part["name"] = ""
    return res


def run(a):
    if a.act == "detect":
        print(json.dumps(dict(projects=projects())))
