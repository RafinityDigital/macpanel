"""macpanel sys: proses, disk, keamanan, statistik, DNS."""

import json
import os
import pwd
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from labcli import diskfolder
from labcli.core import ENV, HOME, ROOT, die, du_kb, sh

DEV_COMM = {"node", "php", "python", "python3", "go", "npm", "pnpm", "bun", "deno", "ruby", "vite", "esbuild", "tsx", "next-server", "composer", "java", "cargo"}


PROTECTED_COMM = {
    "panel",
    "launchd",
    "nginx",
    "mysqld",
    "postgres",
    "redis-server",
    "php-fpm",
    "dnsmasq",
    "sshd",
    "tailscaled",
    "Tailscale",
    "WindowServer",
    "loginwindow",
    "Finder",
    "netdata",
    "kernel_task",
}


def ps_rows():
    r = sh(["/bin/ps", "-axo", "pid=,ppid=,user=,pcpu=,pmem=,rss=,etime=,comm="])
    me = os.environ.get("USER") or pwd.getpwuid(os.getuid()).pw_name
    out = []
    for l in r.stdout.splitlines():
        f = l.split(None, 7)
        if len(f) < 8:
            continue
        pid, ppid, user, cpu, mem, rss, et, comm = f
        out.append(
            dict(
                pid=int(pid),
                ppid=int(ppid),
                user=user,
                cpu=float(cpu),
                mem=float(mem),
                rss_mb=round(int(rss) / 1024, 1),
                etime=et,
                name=os.path.basename(comm),
                path=comm,
                mine=(user == me),
            )
        )
    return out


PROTECT_ARGS = re.compile(r"hermes|macpanel|/panel( |$)|launchd|netdata|uptime-kuma|tailscale|dnsmasq|nginx|mysqld|postgres|redis-server|php-fpm|browser_harness|chrome", re.IGNORECASE)


def cmd_map():
    r = sh(["/bin/ps", "-axo", "pid=,command="])
    out = {}
    for l in r.stdout.splitlines():
        f = l.strip().split(None, 1)
        if len(f) == 2 and f[0].isdigit():
            out[int(f[0])] = f[1]
    return out


def dev_name(name):
    """Program name without the version: Python (the Homebrew/Xcode framework), python3.14, and php8.4 are the same python and php."""
    return re.sub(r"[\d.]+$", "", name.lower())


SERVICE_LABEL = re.compile(r"^(com\.macminiops\.|sh\.brew\.|homebrew\.mxcl\.)")


def service_pids():
    """({pid: label} of every launchd job of this user, {pid: ppid}), or None when it cannot be read.
    A job "application.*" is an app opened from Finder (e.g. Terminal), not a service."""
    from labcli.memswap import parse_launchctl

    jobs = {pid: lb for lb, pid in parse_launchctl(sh(["/bin/launchctl", "list"]).stdout).items() if not lb.startswith("application.")}
    if not jobs:
        return None
    parents = {}
    for l in sh(["/bin/ps", "-axo", "pid=,ppid="]).stdout.splitlines():
        f = l.split()
        if len(f) == 2:
            parents[int(f[0])] = int(f[1])
    return jobs, parents


def managed(pid, services):
    """Kept alive by launchd: this process is a job itself, or a descendant of a panel/Homebrew service. launchd would start it again; it is managed in Apps or
    in Workers and cron. Cannot be read = treated as kept alive."""
    if services is None:
        return True
    jobs, parents = services
    if pid in jobs:
        return True
    for _ in range(20):
        pid = parents.get(pid, 0)
        if pid <= 1:
            return False
        if SERVICE_LABEL.match(jobs.get(pid, "")):
            return True
    return True


def bundled(path):
    """A program inside the bundle of another app (e.g. the python of some app). Python.app is the wrapper of Python itself."""
    apps = re.findall(r"/([^/]+)\.app/Contents/", path)
    return bool(apps) and apps[-1] != "Python"


def killable(row, cmds, services):
    return (
        dev_name(row["name"]) in DEV_COMM
        and row["name"] not in PROTECTED_COMM
        and row["pid"] in cmds
        and not PROTECT_ARGS.search(cmds[row["pid"]])
        and not bundled(row["path"])
        and not managed(row["pid"], services)
    )


PROCS_MAX = 1000


def own_probes(rows, cmds):
    """This reading itself: this `lab` process with its descendants, and other `lab` processes that just started (the panel reads several things at once)."""
    out = {os.getpid()}
    script = os.path.realpath(sys.argv[0])
    out |= {r["pid"] for r in rows if r["etime"] in ("00:00", "00:01", "00:02") and script in cmds.get(r["pid"], "")}
    while True:
        more = {r["pid"] for r in rows if r["ppid"] in out} - out
        if not more:
            return out
        out |= more


def parse_lsof_n(text):
    """Output of `lsof -Fpn` -> [(pid, name)]."""
    out, pid = [], None
    for l in text.splitlines():
        if l[:1] == "p" and l[1:].isdigit():
            pid = int(l[1:])
        elif l[:1] == "n" and pid is not None:
            out.append((pid, l[1:]))
    return out


def project_name(cwd):
    """Only the NAME of the working directory. The home folder and folders outside it are not projects, so they are not mentioned."""
    p = Path(cwd)
    return p.name[:60] if HOME in p.parents else None


def whereabouts(pids):
    """{pid: {project, ports}} so that several "node" processes can be told apart. Arguments and full paths are not read here: they can contain secrets."""
    if not pids:
        return {}
    out = {p: dict(project=None, ports=[]) for p in pids}
    ids = ",".join(map(str, pids))

    def lsof(*args):
        try:
            return parse_lsof_n(sh(["/usr/sbin/lsof", "-nP", "-a", "-p", ids, *args, "-Fpn"], timeout=5).stdout)
        except (OSError, subprocess.TimeoutExpired):
            return []

    for pid, n in lsof("-d", "cwd"):
        if pid in out:
            out[pid]["project"] = project_name(n)
    for pid, n in lsof("-iTCP", "-sTCP:LISTEN"):
        port = n.rpartition(":")[2]
        if pid in out and port.isdigit() and int(port) not in out[pid]["ports"]:
            out[pid]["ports"].append(int(port))
    for v in out.values():
        v["ports"] = sorted(v["ports"])[:3]
    return out


def sys_procs(everything=False):
    """The processes of this user, highest CPU use first. By default the top 40; `--all` (used by the panel) gives all of them."""
    rows = [r for r in ps_rows() if r["mine"]]
    cmds = cmd_map()
    skip = own_probes(rows, cmds)
    rows = [r for r in rows if r["pid"] not in skip]
    services = service_pids()
    for r in rows:
        r["killable"] = killable(r, cmds, services)
    rows.sort(key=lambda r: (-r["cpu"], -r["rss_mb"]))
    total = len(rows)
    rows = rows[: PROCS_MAX if everything else 40]
    where = whereabouts([r["pid"] for r in rows if dev_name(r["name"]) in DEV_COMM])
    for r in rows:
        r.update(where.get(r["pid"], dict(project=None, ports=[])))
        del r["path"], r["ppid"]  # the program path does not leave this function
    print(json.dumps(dict(procs=rows, total=total)))


def sys_kill(pid):
    if pid <= 1:
        die("pid tidak valid")
    row = next((r for r in ps_rows() if r["pid"] == pid), None)
    if not row:
        die("proses tidak ada")
    if not row["mine"]:
        die("proses milik user lain")
    if not killable(row, cmd_map(), service_pids()):
        die(f"'{row['name']}' dilindungi atau bukan proses pengembangan; hentikan lewat halaman Aplikasi atau terminal")
    try:
        os.kill(pid, 15)
    except OSError as e:
        die(f"gagal: {e}")
    for _ in range(20):
        time.sleep(0.25)
        if not any(r["pid"] == pid for r in ps_rows()):
            print(f"OK: {row['name']} ({pid}) dihentikan (SIGTERM)")
            return
    print(f"SIGTERM terkirim ke {row['name']} ({pid}) tetapi proses belum berhenti; coba lagi nanti")


def disk_places():
    """[(label, folder)] of the usage list."""
    base = ROOT / "wwwroot"
    out = [(f"wwwroot/{p.name}", p) for p in (sorted(base.iterdir()) if base.exists() else []) if p.is_dir() and not p.is_symlink()]
    more = (
        ("backup", ROOT / "backup"),
        ("Homebrew (Cellar)", Path("/opt/homebrew/Cellar")),
        ("mise (runtime)", HOME / ".local/share/mise"),
        (".hermes", HOME / ".hermes"),
        (".colima (Docker)", HOME / ".colima"),
    )
    return out + [(lab, p) for lab, p in more if p.exists()]


def with_paths(rows):
    """The rows with their folder, so that the panel can open it. Not stored: an older result gets it too."""
    where = {lab: diskfolder.tilde(p) for lab, p in disk_places()}
    return [dict(r, path=where.get(r["name"], "")) for r in rows]


def sys_disk():
    items = disk_places()
    from concurrent.futures import ThreadPoolExecutor

    # one du per folder, in parallel: total time = the slowest folder (usually ~/.hermes with hundreds of thousands of files), not their sum
    items = items[:60]
    with ThreadPoolExecutor(max_workers=6) as ex:
        sizes = list(ex.map(lambda it: du_kb(it[1]), items))
    rows = [dict(name=n, kb=kb) for (n, _p), kb in zip(items, sizes)]
    rows = sorted([r for r in rows if r["kb"] is not None], key=lambda r: -r["kb"])[:30]
    st = shutil.disk_usage("/System/Volumes/Data")
    out = dict(rows=rows, total=st.total, free=st.free, at=int(time.time()))
    save_disk_cache(out)
    print(json.dumps(dict(out, rows=with_paths(rows))))


DISK_CACHE = HOME / ".config/macminiops/sys-disk.json"


def save_disk_cache(d, p=None):
    p = Path(p or DISK_CACHE)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d))
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)


def load_disk_cache(p=None):
    """The last computed result, or None when there is none yet or it is broken. The free space is always read again (cheap)."""
    try:
        d = json.loads(Path(p or DISK_CACHE).read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or not isinstance(d.get("rows"), list) or not isinstance(d.get("at"), int):
        return None
    if not all(isinstance(r, dict) and isinstance(r.get("name"), str) and isinstance(r.get("kb"), int) for r in d["rows"]):
        return None
    st = shutil.disk_usage("/System/Volumes/Data")
    return dict(d, total=st.total, free=st.free)


def sys_disk_cached():
    """For the panel: show the stored result at once; compute on the spot only when there has never been one."""
    d = load_disk_cache()
    if d is None:
        return sys_disk()
    print(json.dumps(dict(d, rows=with_paths(d["rows"]))))


SSHD_CONFIG = Path("/etc/ssh/sshd_config")


# The OpenSSH defaults on macOS when no line sets them.
SSH_DEFAULTS = {"password_auth": ("passwordauthentication", "yes"), "root_login": ("permitrootlogin", "prohibit-password"), "kbd_interactive": ("kbdinteractiveauthentication", "yes")}


def _sshd_lines(path, skipped, depth=0):
    """The config lines in the order that sshd reads them: an `Include` is opened in place. Stops at `Match` (it applies to only some connections)."""
    try:
        text = path.read_text(errors="replace")
    except OSError:
        skipped.append(str(path))
        return
    for raw in text.splitlines():
        m = re.match(r"\s*([A-Za-z]+)(?:\s*=\s*|\s+)(.+?)\s*$", raw)
        if not m:
            continue
        key, val = m[1].lower(), m[2]
        if key == "match":
            return
        if key == "include" and depth < 8:
            for pat in val.split():
                pat = pat.strip('"')
                full = Path(pat) if pat.startswith("/") else path.parent / pat if depth == 0 else SSHD_CONFIG.parent / pat
                for f in sorted(full.parent.glob(full.name)):
                    yield from _sshd_lines(f, skipped, depth + 1)
            continue
        yield key, val.split()[0].strip('"').lower()


def ssh_login(config=None):
    """The SSH sign-in methods in effect. sshd uses the FIRST value it meets, and macOS puts Include sshd_config.d/* in the top lines, so the files in that
    folder win over sshd_config."""
    first, skipped = {}, []
    for key, val in _sshd_lines(Path(config or SSHD_CONFIG), skipped):
        first.setdefault("kbdinteractiveauthentication" if key == "challengeresponseauthentication" else key, val)
    out = {name: dict(value=first.get(key, default), is_default=key not in first) for name, (key, default) in SSH_DEFAULTS.items()}
    # a file that cannot be read may contain the value that wins: the UI says so instead of showing a guess as a fact
    return dict(out, unreadable=skipped)


def sys_security():
    """The macOS application firewall and the SSH sign-in methods. The list of ports is in `macpanel sys exposure`, its only source."""
    fw = sh(["/usr/libexec/ApplicationFirewall/socketfilterfw", "--getglobalstate"]).stdout
    m = re.search(r"\b(enabled|disabled)\b", fw, re.IGNORECASE)
    print(json.dumps(dict(firewall=(m[1].lower() == "enabled") if m else None, ssh=ssh_login())))


def sys_docker():
    exe = shutil.which("docker", path=ENV["PATH"])
    if not exe:
        print(json.dumps(dict(installed=False)))
        return
    r = sh([exe, "ps", "--format", "{{.Names}}\t{{.Image}}\t{{.Status}}\t{{.Ports}}"], timeout=15)
    if r.returncode:
        print(json.dumps(dict(installed=True, running=False, error=(r.stderr or "").strip()[-200:])))
        return
    cs = [dict(zip(("name", "image", "status", "ports"), l.split("\t"))) for l in r.stdout.splitlines() if l.strip()]
    print(json.dumps(dict(installed=True, running=True, containers=cs)))


LOG_RE = re.compile(r'^(\S+) \S+ \S+ \[([^\]]+)\] "(\S+) (\S+)[^"]*" (\d{3}) (\d+|-)')


LOGD = Path("/opt/homebrew/var/log/nginx/sites")


def sys_stats(name):
    if not re.fullmatch(r"[a-z0-9]([a-z0-9-]{0,38}[a-z0-9])?", name or ""):
        die("nama situs tidak valid")
    f = LOGD / f"{name}.log"
    if not f.exists():
        print(json.dumps(dict(exists=False, requests=0, bytes=0, days=[], status={}, paths=[], ips=[], note="")))
        return
    size = f.stat().st_size
    with open(f, "rb") as fh:
        fh.seek(max(0, size - 8 * 1024 * 1024))
        data = fh.read().decode("utf-8", "replace")
    lines = data.splitlines()[1:] if size > 8 * 1024 * 1024 else data.splitlines()
    from collections import Counter

    days, status, paths, ips = Counter(), Counter(), Counter(), Counter()
    total_b = n = 0
    for l in lines[-300000:]:
        m = LOG_RE.match(l)
        if not m:
            continue
        ip, ts, _meth, path, code, b = m.groups()
        n += 1
        days[ts[:11]] += 1
        status[code[0] + "xx"] += 1
        paths[path.split("?")[0][:80]] += 1
        ips[ip] += 1
        total_b += int(b) if b.isdigit() else 0
    ds = sorted(days.items(), key=lambda kv: time.strptime(kv[0], "%d/%b/%Y"))[-14:]
    print(
        json.dumps(
            dict(
                exists=True,
                requests=n,
                bytes=total_b,
                days=[dict(day=k, n=v) for k, v in ds],
                status=dict(status),
                paths=[dict(path=k, n=v) for k, v in paths.most_common(10)],
                ips=[dict(ip=k, n=v) for k, v in ips.most_common(8)],
                note=f"dari {len(lines)} baris terakhir log",
            )
        )
    )


def sysx(a):
    if a.act == "net":
        from labcli.netcheck import sys_net

        return sys_net(a.dns_name)
    if a.act == "exposure":
        from labcli.exposure import sys_exposure

        return sys_exposure()
    if a.act == "tasks":
        from labcli.worker import health

        return health()
    if a.act == "vol":
        from labcli.volscan import sys_vol

        return sys_vol(a)
    if a.act == "drive":
        from labcli.drives import sys_drive

        return sys_drive(a)
    if a.act == "volumes":
        from labcli.volumes import sys_volumes

        return sys_volumes()
    if a.act == "hw":
        from labcli.hardware import sys_hw

        return sys_hw()
    if a.act == "ssd":
        from labcli.hardware import sys_ssd

        return sys_ssd()
    if a.act == "dns":
        from labcli.dnscheck import sys_dns

        return sys_dns()
    if a.act == "procs":
        return sys_procs(getattr(a, "all", False))
    if a.act == "kill":
        return sys_kill(a.pid)
    if a.act == "folder":
        return diskfolder.run(a.path)
    if a.act == "disk":
        return sys_disk_cached() if getattr(a, "cached", False) else sys_disk()
    if a.act == "security":
        return sys_security()
    if a.act == "docker":
        return sys_docker()
    if a.act == "stats":
        return sys_stats(a.name)
