"""macpanel mem swap: a summary of swap and the processes that hold the most compressed/swapped memory (no sudo).

macOS gives no per-process swap numbers without root. The CMPRS column of `top` is process memory that is compressed OR already moved to swap, so the UI calls
it "compressed/swap", not "swap". Swap cannot be emptied by force; its contents are freed when the process that owns them is closed or restarted.

How rows are classified (decided here, the UI only displays it):
- service: the process (or an ancestor) is the main PID of a panel service in launchd, or the Docker VM (Colima).
- app: an app or process of the user; the advice is to close the app, without a button.
- system: a macOS process (path /System/Library, /usr, a system account such as _windowserver, or kernel_task); leave it alone.
- daemon: a background process of root that is not part of macOS (e.g. a third-party VPN); leave it alone, control it from its own app.
"""

import re
import subprocess
from pathlib import Path

# Rows with CMPRS below this are not shown (noise), and there are at most HOLDERS_MAX rows.
HOLDERS_MIN_MB = 20
HOLDERS_MAX = 8
TOP_N = 40  # processes requested from top before filtering

# Services that are not controlled from the panel (the same ones that Go refuses: services.ServiceAction).
NO_RESTART = {"panel", "dnsmasq"}

SYSTEM_NAMES = {"kernel_task", "launchd", "WindowServer", "loginwindow", "mds", "mds_stores", "coreaudiod", "opendirectoryd", "logd", "syslogd"}
SYSTEM_PREFIXES = ("/System/Library/", "/usr/libexec/", "/usr/sbin/", "/usr/bin/", "/sbin/", "/bin/", "/Library/Apple/", "/System/iOSSupport/")
VM_RX = re.compile(r"com\.apple\.Virtualization\.VirtualMachine")
COLIMA_RX = re.compile(r"(^|/)(colima|limactl)(\s|$)")
APP_RX = re.compile(r"/([^/]+)\.app/Contents/")


def _run(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def size_mb(s):
    """Size in the style of top (\"401M\", \"1.2G\", \"512K\", \"0B\", \"12M+\") to MB. None when it cannot be read."""
    m = re.fullmatch(r"([0-9.]+)([BKMGT])[+-]?", (s or "").strip())
    if not m:
        return None
    try:
        v = float(m.group(1))
    except ValueError:
        return None
    return v * {"B": 1 / 1048576, "K": 1 / 1024, "M": 1, "G": 1024, "T": 1048576}[m.group(2)]


def parse_top(text):
    """Rows of `top -l 1 -stats pid,cmprs,mem,command`: [(pid, cmprs_mb, mem_mb, command)]. COMMAND comes last (it may contain spaces)."""
    out, seen = [], False
    for ln in text.splitlines():
        if not seen:
            seen = bool(re.match(r"\s*PID\s+CMPRS\s+MEM\s+COMMAND", ln))
            continue
        m = re.match(r"\s*(\d+)\s+(\S+)\s+(\S+)\s+(.+?)\s*$", ln)
        if not m:
            continue
        c, mem = size_mb(m.group(2)), size_mb(m.group(3))
        if c is None:
            continue
        out.append((int(m.group(1)), c, mem, m.group(4)))
    return out


def parse_procs(text):
    """`ps -Ao pid=,ppid=,uid=,comm=` -> {pid: (ppid, uid, comm)}. On macOS comm is the full path of the program (it may contain spaces)."""
    out = {}
    for ln in text.splitlines():
        m = re.match(r"\s*(\d+)\s+(\d+)\s+(-?\d+)\s+(.*?)\s*$", ln)
        if m:
            out[int(m.group(1))] = (int(m.group(2)), int(m.group(3)), m.group(4))
    return out


def parse_launchctl(text):
    """`launchctl list` -> {label: pid} for the jobs that are running."""
    out = {}
    for ln in text.splitlines():
        p = ln.split("\t")
        if len(p) == 3 and p[0].isdigit():
            out[p[2].strip()] = int(p[0])
    return out


def service_labels(catalog):
    """The launchd labels of every catalog service: brew = sh.brew.<formula> (new brew) or homebrew.mxcl.<formula> (old)."""
    out = {}
    for c in catalog:
        if c.get("kind") == "brew":
            for pre in ("sh.brew.", "homebrew.mxcl."):
                out[pre + c["name"]] = c
        else:
            out[c["name"]] = c
    return out


def owner_service(pid, procs, svc_pids, depth=12):
    """Owning service: the pid itself or an ancestor is the main PID of a launchd service (PHP-FPM worker, PostgreSQL backend, mysqld under mysqld_safe)."""
    p = pid
    for _ in range(depth):
        if p in svc_pids:
            return svc_pids[p]
        nxt = procs.get(p, (0,))[0]
        if nxt <= 1 or nxt == p:
            return None
        p = nxt
    return None


def display_name(comm, fallback):
    m = APP_RX.search(comm or "")
    if m:
        return m.group(1)
    if comm and comm.startswith("/"):
        return Path(comm).name
    return comm or fallback


def classify(pid, top_cmd, procs, svc_pids, catalog_by_id, colima_up):
    """One holder row: kind + service (if any). Order: panel service, Docker VM, macOS, root, user app."""
    ppid, uid, comm = procs.get(pid, (0, -1, ""))
    name = display_name(comm, top_cmd)
    c = owner_service(pid, procs, svc_pids)
    if c is None and colima_up and (VM_RX.search(comm) or VM_RX.search(top_cmd) or COLIMA_RX.search(comm)):
        c = catalog_by_id.get("docker")
    if c is not None:
        return dict(kind="service", name=name, service=c["id"], label=c.get("label", c["id"]), restart=bool(c.get("ctl", True)) and c["id"] not in NO_RESTART)
    base = Path(comm).name if comm else top_cmd
    if pid == 0 or base in SYSTEM_NAMES or top_cmd in SYSTEM_NAMES:
        return dict(kind="system", name=name)
    if comm.startswith(SYSTEM_PREFIXES) or (0 < uid < 500):
        return dict(kind="system", name=name)
    if uid == 0:
        return dict(kind="system" if not comm.startswith("/") else "daemon", name=name)
    return dict(kind="app", name=name)


def swap_usage(text):
    """`sysctl -n vm.swapusage` -> (used_mb, total_mb) atau (None, None)."""
    t = re.search(r"total = ([0-9.]+)M", text or "")
    u = re.search(r"used = ([0-9.]+)M", text or "")
    return (round(float(u.group(1)), 1) if u else None, round(float(t.group(1)), 1) if t else None)


PRESSURE_LEVELS = {"1": "normal", "2": "warn", "4": "critical"}


def holders(run=None, catalog=None):
    """The top holders of compressed/swap memory, already classified. ok=False when top cannot be read (not a false empty list)."""
    run = run or _run
    if catalog is None:
        from labcli.services import CATALOG

        catalog = CATALOG
    top = parse_top(run(["/usr/bin/top", "-l", "1", "-o", "cmprs", "-n", str(TOP_N), "-stats", "pid,cmprs,mem,command"]))
    if not top:
        return dict(ok=False, rows=[])
    procs = parse_procs(run(["/bin/ps", "-Ao", "pid=,ppid=,uid=,comm="]))
    labels = service_labels(catalog)
    svc_pids = {pid: labels[lb] for lb, pid in parse_launchctl(run(["/bin/launchctl", "list"])).items() if lb in labels}
    by_id = {c["id"]: c for c in catalog}
    colima_up = any(COLIMA_RX.search(v[2]) for v in procs.values())
    rows, by_svc = [], {}
    for pid, cm, mem, cmd in top:
        r = classify(pid, cmd, procs, svc_pids, by_id, colima_up)
        r.update(pid=pid, pids=[pid], cmprs_mb=cm, mem_mb=mem)
        sid = r.get("service")
        if sid and sid in by_svc:  # one row per service: PHP-FPM workers, PostgreSQL backends, and 9router children are added up
            g = by_svc[sid]
            g["cmprs_mb"] += cm
            g["mem_mb"] = None if g["mem_mb"] is None or mem is None else g["mem_mb"] + mem
            g["pids"].append(pid)
            continue
        if sid:
            by_svc[sid] = r
        rows.append(r)
    out = []
    for r in sorted(rows, key=lambda r: -r["cmprs_mb"]):
        if r["cmprs_mb"] < HOLDERS_MIN_MB:
            continue
        r["cmprs_mb"] = round(r["cmprs_mb"])
        r["mem_mb"] = round(r["mem_mb"]) if r["mem_mb"] is not None else None
        r["procs"] = len(r["pids"])
        r["pids"] = r["pids"][:5]
        out.append(r)
    return dict(ok=True, rows=out[:HOLDERS_MAX])


def swap_report(run=None, catalog=None):
    """The contents of `macpanel mem swap` (and of the \"swap\" key in `macpanel mem top`)."""
    run = run or _run
    used, total = swap_usage(run(["/usr/sbin/sysctl", "-n", "vm.swapusage"]))
    lvl = PRESSURE_LEVELS.get(run(["/usr/sbin/sysctl", "-n", "kern.memorystatus_vm_pressure_level"]).strip())
    m = re.search(r"free percentage: (\d+)%", run(["/usr/bin/memory_pressure", "-Q"]))
    h = holders(run, catalog)
    return dict(used_mb=used, total_mb=total, level=lvl, free_pct=int(m.group(1)) if m else None, holders=h["rows"], holders_ok=h["ok"], min_mb=HOLDERS_MIN_MB)
