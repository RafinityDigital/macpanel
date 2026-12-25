"""lab worker / job: background processes and cron through launchd."""

import os
import plistlib
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from labcli import cronspec, launchd, siteroots
from labcli.core import HOME, ROOT, UID, die, formula, tail_file
from labcli.launchd import read_plist

AGENTS = HOME / "Library/LaunchAgents"


LOGS = HOME / "Library/Logs/lab"


# Restored workers/cron jobs that have not been turned on yet. Deliberately outside LaunchAgents (launchd cannot load them by itself, not even after the Mac
# restarts) and outside ~/MacPanel, because their env can hold secrets and ~/MacPanel goes into the plain backup archive.
DISABLED = HOME / ".config/macminiops/disabled-tasks"


TASK_NAME_RE = re.compile(r"^[a-z][a-z0-9-]{0,39}\Z")


BASE_PATH = [str(HOME / ".local/share/mise/shims"), "/opt/homebrew/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin"]


def php_bin(v):
    """The bin folder of PHP series v from the actual Homebrew formula (php@X.Y or php), not from a fixed map."""
    return f"/opt/homebrew/opt/{formula(v)}/bin"


DEV_ROOT = ROOT / "wwwroot"
SCRIPTS = ROOT / "server/tasks"
TYPES = ("cmd", "php", "node", "python", "shell", "url")
MAX_SCRIPT = 20000
URL_RE = re.compile(r"https?://[A-Za-z0-9._~:/?&=%+,@#-]{1,300}")


def under_dev(d):
    """True when the folder (real path) is in wwwroot. The root is turned into a real path too: ~/MacPanel can be a symlink to another disk."""
    root = DEV_ROOT.resolve()
    return d == root or root in d.parents


def label(kind, n):
    return f"com.lab.{kind}.{n}"


def plist_path(kind, n):
    return AGENTS / f"{label(kind, n)}.plist"


def lc(*a):
    return subprocess.run(["launchctl", *a], capture_output=True, text=True)


def build(kind, n, a, idx=None):
    if not TASK_NAME_RE.match(n):
        die("nama: huruf kecil/angka/-, diawali huruf, maks 40")
    d = Path(a.dir or DEV_ROOT).expanduser().resolve()
    if not d.is_dir():
        die(f"folder tidak ada: {d}")
    if not under_dev(d):
        die("folder harus di bawah ~/MacPanel/wwwroot")
    if a.php and not os.access(f"{php_bin(a.php)}/php", os.X_OK):
        die(f"PHP {a.php} belum terpasang")  # without this, PATH falls back to the default php and the task runs with another version
    typ = getattr(a, "type", "cmd") or "cmd"
    path = ([php_bin(a.php)] if a.php else []) + BASE_PATH
    script_file = None
    text = ""
    if typ == "shell":
        text = getattr(a, "script_text", "") or ""
        if not text.strip() or "\0" in text or len(text.encode()) > MAX_SCRIPT:
            die(f"skrip kosong, berisi NUL, atau lebih dari {MAX_SCRIPT} byte")
        script_file = SCRIPTS / f"{n}.sh"
        argv = ["/bin/zsh", str(script_file)]
    elif typ == "url":
        if not URL_RE.fullmatch(a.url or ""):
            die("--url harus http:// atau https:// tanpa spasi atau kutip")
        argv = ["/usr/bin/curl", "-fsS", "--max-time", "120", "-o", "/dev/null", "-w", "%{http_code} %{time_total}s\\n", a.url]
    else:
        argv = shlex.split(a.cmd or "")
        if not argv:
            die("--cmd kosong")
        runtime = {"php": ("php", "composer"), "node": ("node", "npm", "pnpm"), "python": ("python3", "python")}.get(typ)
        if runtime and argv[0] not in runtime:
            die(f"tipe {typ}: program pertama harus {' / '.join(runtime)}")
    extra = {}
    for kv in getattr(a, "env", None) or []:
        k, sep, v = kv.partition("=")
        if not sep or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,40}", k) or k in ("PATH", "HOME") or not re.fullmatch(r"[A-Za-z0-9_.:/@+-]{0,200}", v):
            die(f"--env tidak valid: {k!r} (KUNCI huruf besar, nilai sederhana)")
        extra[k] = v
    if typ not in ("shell", "url"):
        exe = argv[0] if "/" in argv[0] else shutil.which(argv[0], path=":".join(path))
        if not exe or not os.access(exe, os.X_OK):
            die(f"program tidak ditemukan: {argv[0]}")
        argv[0] = exe
    nm = f"{n}-{idx}" if idx else n
    LOGS.mkdir(parents=True, exist_ok=True)
    p = {
        "Label": label(kind, nm),
        "ProgramArguments": argv,
        "WorkingDirectory": str(d),
        "EnvironmentVariables": {"PATH": ":".join(path), "HOME": str(HOME), **extra},
        "StandardOutPath": str(LOGS / f"{nm}.log"),
        "StandardErrorPath": str(LOGS / f"{nm}.log"),
        "ProcessType": "Background",
        "Nice": 5,
        "LabType": typ,
    }
    if idx:
        p["LabGroup"] = n  # member of --procs; read by targets() so that a name that happens to look alike is not hit too
    if script_file is not None:
        p["LabScript"] = str(script_file)
        p["_script_text"] = text
    if kind == "worker":
        p.update(RunAtLoad=True, KeepAlive=True, ThrottleInterval=5)
    else:
        spec = None
        given = [x for x in (a.every, a.at, getattr(a, "cron", None)) if x]
        if len(given) != 1:
            die("pilih tepat satu: --every, --at, atau --cron")
        if a.every:
            m = re.fullmatch(r"(\d+)([mh])", a.every)
            if not m or int(m.group(1)) < 1:
                die("--every format: 1m, 5m, 1h")
            p["StartInterval"] = int(m.group(1)) * (60 if m.group(2) == "m" else 3600)
            spec = f"every {a.every}"
        elif a.at:
            m = re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)", a.at)
            if not m:
                die("--at format HH:MM")
            p["StartCalendarInterval"] = {"Hour": int(m.group(1)), "Minute": int(m.group(2))}
            spec = f"{m.group(2)} {m.group(1)} * * *"
        else:
            try:
                kind_, val = cronspec.parse(a.cron)
            except cronspec.CronError as e:
                die(f"--cron: {e}")
            if kind_ == "boot":
                p["RunAtLoad"] = True
            elif kind_ == "interval":
                p["StartInterval"] = val
            else:
                p["StartCalendarInterval"] = val[0] if len(val) == 1 else val
            spec = " ".join(a.cron.split())
        p["LabSchedule"] = spec
    return nm, p


def _script_shared(sf, own):
    """OTHER workers/cron jobs that run the same script file (other processes of --procs, or a worker and a cron job with the same name)."""
    for f in [*AGENTS.glob("com.lab.*.plist"), *DISABLED.glob("com.lab.*.plist")]:
        p = read_plist(f)
        if p.get("LabScript") == str(sf) and p.get("Label") != own:
            return True
    return False


def _drop_script(p):
    sf = p.get("LabScript")
    if sf and Path(sf).parent == SCRIPTS and not _script_shared(sf, p.get("Label")):
        Path(sf).unlink(missing_ok=True)


def lint_plist(f):
    r = subprocess.run(["plutil", "-lint", str(f)], capture_output=True, text=True)
    return r.stdout if r.returncode else ""


def install(kind, nm, p):
    f = plist_path(kind, nm)
    if f.exists():
        die(f"'{nm}' sudah ada (lab {kind} remove {nm})")
    AGENTS.mkdir(parents=True, exist_ok=True)
    text = p.pop("_script_text", None)
    if text is not None:
        SCRIPTS.mkdir(parents=True, exist_ok=True)
        os.chmod(SCRIPTS, 0o700)
        sf = Path(p["LabScript"])
        text = text if text.endswith("\n") else text + "\n"
        if sf.exists() and sf.read_text() != text and _script_shared(sf, p["Label"]):
            die(f"skrip {sf.name} sudah dipakai worker atau cron lain; pilih nama lain")
        sf.write_text(text)
        os.chmod(sf, 0o700)
    with open(f, "wb") as fh:
        plistlib.dump(p, fh)
    os.chmod(f, 0o644)
    lint = lint_plist(f)
    if lint:
        f.unlink()
        _drop_script(p)
        die("plist tidak valid: " + lint)
    # launchd may still be unloading a job of the same name that was just deleted ("Bootstrap failed: 5"): wait, then try a few times
    launchd.wait_gone(lc, f"gui/{UID}/{label(kind, nm)}")
    r = launchd.bootstrap(lc, f"gui/{UID}", f)
    if r.returncode:
        f.unlink()
        _drop_script(p)
        die("launchctl gagal: " + (r.stderr or r.stdout).strip()[:200])
    print(f"OK: {kind} '{nm}' aktif ({label(kind, nm)})")


def names(kind):
    return sorted(f.name[len(f"com.lab.{kind}.") : -6] for f in AGENTS.glob(f"com.lab.{kind}.*.plist"))


def disabled_path(kind, nm):
    return DISABLED / f"{label(kind, nm)}.plist"


def disabled_names(kind):
    return sorted(f.name[len(f"com.lab.{kind}.") : -6] for f in DISABLED.glob(f"com.lab.{kind}.*.plist"))


def folders(kind, stored=True):
    """[(name, working folder, command)] of every worker or cron job; stored=True includes the ones saved switched off."""
    files = [(n, plist_path(kind, n)) for n in names(kind)] + ([(n, disabled_path(kind, n)) for n in disabled_names(kind)] if stored else [])
    rows = [(n, read_plist(f)) for n, f in files]
    return [(n, Path(p["WorkingDirectory"]).resolve(), " ".join(map(str, p.get("ProgramArguments", [])))) for n, p in rows if p.get("WorkingDirectory")]


def save_disabled(kind, nm, p):
    """Save the definition without turning it on. FileExistsError when that name is already saved; never overwrites."""
    DISABLED.mkdir(parents=True, exist_ok=True)
    os.chmod(DISABLED, 0o700)
    fd = os.open(disabled_path(kind, nm), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as fh:
        plistlib.dump(p, fh)


def enable(kind, nm):
    """Turn on a worker/cron job that was saved in the off state. Failed = it stays saved, so it can be tried again."""
    f = disabled_path(kind, nm)
    if nm in names(kind) or not f.exists():
        die(f"{kind} '{nm}' " + ("sudah aktif" if nm in names(kind) else "tidak ada di daftar nonaktif"))
    p = read_plist(f)
    if not p.get("ProgramArguments"):
        die(f"plist '{nm}' tidak terbaca; hapus lalu buat ulang (lab {kind} remove {nm})")
    d = Path(p.get("WorkingDirectory", "")).resolve()
    if not d.is_dir() or not under_dev(d):
        die(f"folder kerjanya belum ada: {p.get('WorkingDirectory')}. Pulihkan situsnya dulu")
    exe = p["ProgramArguments"][0]
    if not os.access(exe, os.X_OK):
        die(f"programnya belum terpasang di Mac ini: {exe}")
    LOGS.mkdir(parents=True, exist_ok=True)
    install(kind, nm, p)
    f.unlink()


def info(kind, nm):
    r = lc("print", f"gui/{UID}/{label(kind, nm)}")
    out = r.stdout
    g = lambda k: (re.search(rf"\b{k} = ([^\n(]\S*|\(never exited\))", out) or [None, "-"])[1].replace("(never exited)", "-").rstrip(":")  # "78: EX_CONFIG"
    return ("jalan" if r.returncode == 0 and g("state") == "running" else ("terjadwal" if r.returncode == 0 else "tidak dimuat")), g("pid"), g("last exit code"), g("runs")


def adopt_php(a):
    """A new PHP task without --php uses the version of the site that owns its folder: another version may refuse the same vendor/. Outside a site's folder it stays the CLI default."""
    typ = getattr(a, "type", "cmd") or "cmd"
    if a.php or typ not in ("cmd", "php", "shell") or (typ == "cmd" and (a.cmd or "").split()[:1] not in (["php"], ["composer"])):
        return
    s = siteroots.owner(Path(a.dir or DEV_ROOT).expanduser())
    if s and s["php"]:
        a.php = s["php"]
        print(f"memakai PHP {a.php}, sama dengan situs {s['name']}")


def cmd_add(kind, a):
    adopt_php(a)
    if getattr(a, "script_stdin", False):
        a.script_text = sys.stdin.read(MAX_SCRIPT + 1)
    if kind == "worker" and a.procs > 1:
        if a.procs > 8:
            die("--procs maks 8")
        made = []
        try:
            for i in range(1, a.procs + 1):
                nm, p = build(kind, a.name, a, i)
                install(kind, nm, p)
                made.append(nm)
        except SystemExit:
            for nm in made:  # all or nothing: a partial leftover gets the next attempt refused with "already exists"
                remove_one(kind, nm)
            raise
    else:
        nm, p = build(kind, a.name, a)
        install(kind, nm, p)


def remove_one(kind, n):
    """Unload from launchd, then delete the plist and the script. "" when done; launchctl's message when the job is still loaded: the files are left in place
    so that it stays visible and can be tried again. A process that is slow to stop gets time (launchd sends SIGKILL after 20 seconds)."""
    tgt = f"gui/{UID}/{label(kind, n)}"
    r = lc("bootout", tgt)
    if r.returncode and not launchd.wait_gone(lc, tgt, tries=100):
        return (r.stderr or r.stdout).strip()[:200] or "tanpa pesan"
    _drop_script(read_plist(plist_path(kind, n)))
    plist_path(kind, n).unlink(missing_ok=True)
    return ""


def group(kind, n, have):
    """Members of the `--procs` group n. Recognized by the LabGroup mark; for those created before that mark existed: n-1 plus the neighbors that run exactly
    the same command in the same folder. A similar name alone is not enough."""
    rows = {x: read_plist(plist_path(kind, x)) for x in have if re.fullmatch(re.escape(n) + r"-\d+", x)}
    first = rows.get(f"{n}-1", {})

    marked = [x for x, p in rows.items() if p.get("LabGroup") == n]
    twins = [x for x, p in rows.items() if "LabGroup" not in p and p and all(p.get(k) == first.get(k) for k in ("ProgramArguments", "WorkingDirectory"))]
    return marked or (twins if len(twins) > 1 else [])


def targets(kind, n):
    """The exact name, or (when there is none) the --procs group. "api" and "api-2" can be two different workers: an action on one, even when repeated after it
    was deleted, must not hit the other."""
    have = names(kind)
    t = [n] if n in have else group(kind, n, have)
    if not t:
        die(f"{kind} '{n}' tidak ada")
    return t


LIST = "{:24} {:14}{:8}{:6}"  # a space after the name: a name of 24-40 letters must not run into its status (the panel reads by column)


def row(n, p, state, pid, ex):
    if not p.get("ProgramArguments"):
        print(LIST.format(n, state, pid, ex) + "-\tplist tidak terbaca")
        return
    sch = p.get("LabSchedule") or (f"tiap {p['StartInterval']}s" if "StartInterval" in p else ("KeepAlive" if p.get("KeepAlive") else "-"))
    shown = p.get("LabScript") and f"[shell] {Path(p['LabScript']).name}" or " ".join(shlex.quote(x) for x in p["ProgramArguments"][:4])
    if p.get("LabType") == "url":
        shown = "[url] " + p["ProgramArguments"][-1]
    print(LIST.format(n, state, pid, ex) + f"{sch}\t{shown}")


def run(kind, a):
    if a.act == "list":
        print(LIST.format("NAMA", "STATUS", "PID", "EXIT") + "JADWAL/CMD")
        for n in names(kind):
            s, pid, ex, _ = info(kind, n)
            row(n, read_plist(plist_path(kind, n)), s, pid, ex)
        for n in disabled_names(kind):
            row(n, read_plist(disabled_path(kind, n)), "nonaktif", "-", "-")
    elif a.act == "enable":
        enable(kind, a.name)
    elif a.act == "add":
        cmd_add(kind, a)
    elif a.act == "status":
        for n in targets(kind, a.name):
            print(n, *info(kind, n))
    elif a.act == "logs":
        for n in targets(kind, a.name):
            f = LOGS / f"{n}.log"
            print(f"== {f}")
            if f.exists():
                print(tail_file(f, min(a.n, 500)))
    elif a.act == "restart":
        bad = []
        for n in targets(kind, a.name):
            if info(kind, n)[0] == "tidak dimuat":  # kickstart only knows loaded tasks, and the unloaded one is exactly the one to bring back
                r = lc("bootstrap", f"gui/{UID}", str(plist_path(kind, n)))
            else:
                r = lc("kickstart", "-k", f"gui/{UID}/{label(kind, n)}")
            print(n, "restart" if not r.returncode else r.stderr.strip())
            if r.returncode:
                bad.append(n)
        if bad:
            die(f"gagal dimulai ulang: {', '.join(bad)}")
    elif a.act == "remove":
        if a.name in disabled_names(kind) and a.name not in names(kind):
            disabled_path(kind, a.name).unlink()
            print("dihapus:", a.name, "(belum pernah dinyalakan)")
            return
        bad = []
        for n in targets(kind, a.name):
            why = remove_one(kind, n)
            if why:
                bad.append(f"{n} masih berjalan, belum dihapus: {why}")
            else:
                print("dihapus:", n, "(log dipertahankan)")
        if bad:
            die("; ".join(bad))
