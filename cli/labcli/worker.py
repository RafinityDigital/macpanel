"""macpanel worker / job: background processes and cron through launchd."""

import json
import os
import plistlib
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

from labcli import cronspec, launchd, oldname, previewrec, siteroots, taskhist, undo
from labcli.core import HOME, PHPS, ROOT, UID, die, formula, tail_file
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


def missing_program(name):
    if name in ("node", "npm", "pnpm", "go"):  # install.sh does not bring them
        die(f"{name} belum terpasang; pasang di halaman Runtime")
    die(f"program tidak ditemukan: {name}")


def build(kind, n, a, idx=None):
    if not TASK_NAME_RE.match(n):
        die("nama: huruf kecil/angka/-, diawali huruf, maks 40")
    d = Path(a.dir or DEV_ROOT).expanduser().resolve()
    if not d.is_dir():
        die(f"folder tidak ada: {d}")
    if not under_dev(d):
        die("folder harus di bawah ~/MacPanel/wwwroot")
    if owner := previewrec.owner(d):  # it would run outside the box, with the data of customers
        previewrec.refuse(owner)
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
            missing_program(argv[0])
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
    elif getattr(a, "timing", None):
        p.update(a.timing)  # an edit that leaves the schedule alone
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


def _script_shared(sf, *own):
    """OTHER workers/cron jobs that run the same script file (other processes of --procs, or a worker and a cron job with the same name)."""
    for f in [*AGENTS.glob("com.lab.*.plist"), *DISABLED.glob("com.lab.*.plist")]:
        p = read_plist(f)
        if p.get("LabScript") == str(sf) and p.get("Label") not in own:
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
        die(f"'{nm}' sudah ada (macpanel {kind} remove {nm})")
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
        plistlib.dump(taskhist.wrapped(kind, nm, p), fh)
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
    if nm not in disabled_names(kind) and (saved := [x for x in disabled_names(kind) if read_plist(disabled_path(kind, x)).get("LabGroup") == nm]):
        for x in saved:
            enable(kind, x)
        return
    f = disabled_path(kind, nm)
    if nm in names(kind) or not f.exists():
        die(f"{kind} '{nm}' " + ("sudah aktif" if nm in names(kind) else "tidak ada di daftar nonaktif"))
    p = read_plist(f)
    if not p.get("ProgramArguments"):
        unreadable(kind, nm)
    d = Path(p.get("WorkingDirectory", "")).resolve()
    if not d.is_dir() or not under_dev(d):
        die(f"folder kerjanya belum ada: {p.get('WorkingDirectory')}. Pulihkan situsnya dulu")
    if owner := previewrec.owner(d):
        previewrec.refuse(owner)
    exe = p["ProgramArguments"][0]
    if not os.access(exe, os.X_OK):
        die(f"programnya belum terpasang di Mac ini: {exe}")
    LOGS.mkdir(parents=True, exist_ok=True)
    install(kind, nm, p)
    f.unlink()


def whole(kind, nm, on=True):
    """The definition with the text of its script inside, the way a switched-off task is stored."""
    p = read_plist(plist_path(kind, nm) if on else disabled_path(kind, nm))
    if p.get("LabScript") and not isinstance(p.get("_script_text"), str):
        try:
            p["_script_text"] = Path(p["LabScript"]).read_text(errors="replace")
        except OSError:
            p["_script_text"] = ""
    return p


def unreadable(kind, nm):
    die(f"plist '{nm}' tidak terbaca; hapus lalu buat ulang (macpanel {kind} remove {nm})")


def disable(kind, n):
    """Pause: stop the task and keep its definition switched off, exactly like a restored one. Only `enable` starts it again, not a login or a restart of the Mac."""
    if n not in names(kind) and n in disabled_names(kind):
        die(f"{kind} '{n}' sudah dimatikan")
    for nm in targets(kind, n):
        p = whole(kind, nm)
        if not p.get("ProgramArguments"):
            unreadable(kind, nm)
        try:
            save_disabled(kind, nm, p)
        except FileExistsError:
            die(f"'{nm}' masih punya versi lama yang tersimpan mati di {DISABLED}; hapus berkas itu dulu")
        why = remove_one(kind, nm)
        if why:
            disabled_path(kind, nm).unlink(missing_ok=True)
            die(f"{nm} masih berjalan, belum dijeda: {why}")
        print(f"OK: {kind} '{nm}' dijeda")


TIMING = ("StartInterval", "StartCalendarInterval", "LabSchedule")
# Everything build() decides. Any other key in a plist was put there by hand and survives an edit.
BUILT = {"Label", "ProgramArguments", "WorkingDirectory", "EnvironmentVariables", "StandardOutPath", "StandardErrorPath", "ProcessType", "Nice", "LabType"}
BUILT |= {"LabGroup", "LabScript", "_script_text", "RunAtLoad", "KeepAlive", "ThrottleInterval", *TIMING}


def family(kind, n):
    """(base name, {name: (definition, on)}): what one edit covers. The task itself, or all processes of its --procs group, the switched-off ones included."""
    have = {x: (whole(kind, x, on), on) for on, found in ((False, disabled_names(kind)), (True, names(kind))) for x in found}
    base = have[n][0].get("LabGroup") if n in have else n
    old = []  # a group made before the LabGroup mark existed
    if n in have and not base and (m := re.fullmatch(r"(.+)-\d+", n)) and n in (old := group(kind, m[1], names(kind))):
        base = m[1]
    elif n not in have:
        old = group(kind, n, names(kind))
    if n in have and not base:
        base, rows = n, {n: have[n]}
    else:
        rows = {x: v for x, v in sorted(have.items()) if re.fullmatch(re.escape(base) + r"-\d+", x) and (v[0].get("LabGroup") == base or x in old)}
    if not rows:
        die(f"{kind} '{n}' tidak ada")
    for x, (p, _) in rows.items():
        if not p.get("ProgramArguments"):
            unreadable(kind, x)
    return base, rows


def typed(argv, path):
    """The command as it was written: build() turned the program into its full path."""
    short = Path(argv[0]).name
    return shlex.join([short if shutil.which(short, path=path) == argv[0] else argv[0], *argv[1:]])


def definition(kind, n):
    """The fields of the Add form for an existing task. Of the environment only the names: a value can be a secret."""
    base, rows = family(kind, n)
    p = next(iter(rows.values()))[0]
    env = p.get("EnvironmentVariables") or {}
    path, typ = env.get("PATH", ""), p.get("LabType") if p.get("LabType") in TYPES else "cmd"
    d = {
        "name": base,
        "members": [{"name": x, "on": on} for x, (_, on) in rows.items()],
        "type": typ,
        "dir": p.get("WorkingDirectory", ""),
        "cmd": typed(p["ProgramArguments"], path) if typ not in ("shell", "url") else "",
        "script": p.get("_script_text", "") if typ == "shell" else "",
        "url": p["ProgramArguments"][-1] if typ == "url" else "",
        "php": next((v for v in PHPS if php_bin(v) == path.split(":")[0]), ""),
        "env": sorted(k for k in env if k not in ("PATH", "HOME")),
    }
    if kind == "worker":
        return d | {"procs": len(rows)}
    return d | {"schedule": p.get("LabSchedule") or (f"every {p['StartInterval']}s" if "StartInterval" in p else "")}


def edited(kind, n, a):
    """(base name, old {name: (definition, on)}, new [(name, definition)]): the task with the given options changed. Checks everything and touches nothing."""
    base, rows = family(kind, n)
    d, was = definition(kind, n), next(iter(rows.values()))[0]
    keep = lambda k: getattr(a, k, None) if getattr(a, k, None) is not None else d[k]
    env = {k: v for k, v in (was.get("EnvironmentVariables") or {}).items() if k not in ("PATH", "HOME")}
    ns = SimpleNamespace(dir=keep("dir"), type=keep("type"), cmd=keep("cmd"), url=keep("url"), php=keep("php") or None, script_text=d["script"], every=None, at=None, cron=None)
    ns.env = getattr(a, "env", None) or []
    if getattr(a, "script_stdin", False):
        ns.script_text = sys.stdin.read(MAX_SCRIPT + 1)
    if ns.php == "auto":
        ns.php = None
        adopt_php(ns)
    procs = 1
    if kind == "worker":
        procs = getattr(a, "procs", None) or len(rows)
        if not 1 <= procs <= 8:
            die("--procs maks 8")
    elif any(getattr(a, k, None) for k in ("every", "at", "cron")):
        ns.every, ns.at, ns.cron = a.every, a.at, a.cron
    else:
        ns.timing = {k: was[k] for k in (*TIMING, "RunAtLoad") if k in was}
    extra = {k: v for k, v in was.items() if k not in BUILT}
    new = [(nm, extra | p) for nm, p in (build(kind, base, ns, i) for i in (range(1, procs + 1) if procs > 1 else [None]))]
    if not ns.env:  # not asked for: the values stay, also the ones `add` would refuse
        for _, p in new:
            p["EnvironmentVariables"] |= env
    own = [label(kind, x) for x in rows]
    for nm, p in new:
        if nm not in rows and (plist_path(kind, nm).exists() or disabled_path(kind, nm).exists()):
            die(f"nama '{nm}' sudah dipakai {kind} lain")
        if p.get("LabScript") and p["_script_text"].strip() != d["script"].strip() and _script_shared(p["LabScript"], *own):
            die(f"skrip {Path(p['LabScript']).name} juga dipakai worker atau cron lain dengan nama yang sama, jadi isinya tidak bisa diubah di sini")
    return base, rows, new


def edit(kind, a):
    """Replace the definition of a task. The old one comes back, running as before, when the new one cannot be loaded or this process is stopped halfway."""
    base, rows, new = edited(kind, a.name, a)
    text = lambda p: (p.get("_script_text") or "").strip()
    bare = lambda p: {k: v for k, v in p.items() if k != "_script_text"}
    if len(new) == len(rows) and all(nm in rows and bare(rows[nm][0]) == bare(p) and text(rows[nm][0]) == text(p) for nm, p in new):
        print(f"OK: {kind} '{base}' tidak berubah")
        return
    some_on = any(on for _, on in rows.values())
    placed = []

    def put(nm, p, on):
        if on:
            install(kind, nm, dict(p))
        else:
            save_disabled(kind, nm, p)

    def back():
        for nm in placed:
            disabled_path(kind, nm).unlink(missing_ok=True)
            if plist_path(kind, nm).exists():
                remove_one(kind, nm)
        for nm, (p, on) in rows.items():
            if plist_path(kind, nm).exists() or disabled_path(kind, nm).exists():
                continue  # was not taken away yet
            try:
                put(nm, p, on)
            except SystemExit:  # the message is already printed; the others must still come back
                save_disabled(kind, nm, p)
                print(f"PERINGATAN: '{nm}' tidak bisa dimuat lagi dan disimpan mati")

    with undo.on_failure(back, "perubahan dibatalkan; versi sebelumnya dikembalikan"):
        for nm, (_, on) in rows.items():
            if not on:
                disabled_path(kind, nm).unlink()
            elif why := remove_one(kind, nm):
                die(f"{nm} masih berjalan, belum diubah: {why}")
        for nm, p in new:
            placed.append(nm)
            put(nm, p, rows[nm][1] if nm in rows else some_on)
    print(f"OK: {kind} '{base}' diubah")


def recorded(kind, nm):
    """True when the runs of this task are written down (taskrun.sh is in front of its command)."""
    try:
        d = plistlib.loads(plist_path(kind, nm).read_bytes())
    except Exception:  # noqa: BLE001 - see read_plist
        return False
    return launchd.unwrapped(d) is not d


def start_recording(kind, nm):
    """Load the task again with taskrun.sh in front of its command. "" when done (or when there is nothing to do), otherwise why not; the old version is back then."""
    p = read_plist(plist_path(kind, nm))
    if recorded(kind, nm) or not p.get("ProgramArguments"):
        return ""
    new = taskhist.wrapped(kind, nm, p)
    return "" if launchd.unwrapped(new) is new else _replace(kind, nm, new)


def load_again(kind, nm):
    """Load the task the way it is written now: in the box of its site, or out of it again. "" when done, otherwise why not; the old version is back then."""
    p = read_plist(plist_path(kind, nm))
    return _replace(kind, nm, taskhist.wrapped(kind, nm, p)) if p.get("ProgramArguments") else "plist tidak terbaca"


def _replace(kind, nm, new):
    f = plist_path(kind, nm)
    old, domain = f.read_bytes(), f"gui/{UID}"

    def put(data):
        tmp = f.with_name(f".{f.name}.tmp")
        tmp.write_bytes(data)
        tmp.chmod(0o644)
        tmp.replace(f)
        return launchd.reload_job(lc, domain, label(kind, nm), f)

    r = put(plistlib.dumps(new))
    if not r.returncode:
        return ""
    put(old)
    return (r.stderr or r.stdout).strip()[:200] or "tanpa pesan"


def record_all():
    """`macpanel setup upgrade`: cron jobs from before the history existed. Reloading one does not run it, except a job that runs at login. That one, a job that is
    running now, and workers (a reload restarts them) get their history at the next restart, edit or resume."""
    done = []
    for nm in names("job"):
        if recorded("job", nm) or read_plist(plist_path("job", nm)).get("RunAtLoad") or info("job", nm)[0] != "terjadwal":
            continue
        why = start_recording("job", nm)
        if why:
            print(f"PERINGATAN: riwayat cron '{nm}' belum bisa dicatat: {why}")
        elif recorded("job", nm):
            done.append(nm)
    return done


def info(kind, nm):
    r = lc("print", f"gui/{UID}/{label(kind, nm)}")
    g = lambda k: launchd.field(r.stdout, k)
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


def old_name(kind):
    """{name: lines} of the tasks that still call `lab` (oldname.in_task), also the ones that are switched off."""
    have = {n: read_plist(plist_path(kind, n)) for n in names(kind)} | {n: read_plist(disabled_path(kind, n)) for n in disabled_names(kind)}
    return {n: at for n, p in have.items() if (at := oldname.in_task(p))}


LIST = "{:24} {:14}{:8}{:6}"  # a space after the name: a name of 24-40 letters must not run into its status (the panel reads by column)


def row(n, p, state, pid, ex):
    if not p.get("ProgramArguments"):
        print(LIST.format(n, state, pid, ex) + "-\tplist tidak terbaca")
        return
    sch = p.get("LabSchedule") or (f"tiap {p['StartInterval']}s" if "StartInterval" in p else ("KeepAlive" if p.get("KeepAlive") else "-"))
    shown = p.get("LabScript") and f"[shell] {Path(p['LabScript']).name}" or " ".join(shlex.quote(x) for x in p["ProgramArguments"][:4])
    if p.get("LabType") == "url":
        shown = "[url] " + p["ProgramArguments"][-1]
    at = oldname.in_task(p)
    note = f"\tGAGAL, masih memanggil lab: {'perintahnya' if at == [0] else 'baris ' + ', '.join(map(str, at))}" if at else ""  # read by ParseTasks in internal/tasks
    print(LIST.format(n, state, pid, ex) + f"{sch}\t{shown}{note}")


def run(kind, a):
    if a.act == "list":
        print(LIST.format("NAMA", "STATUS", "PID", "EXIT") + "JADWAL/CMD")
        for n in names(kind):
            s, pid, ex, _ = info(kind, n)
            row(n, read_plist(plist_path(kind, n)), s, pid, ex)
        for n in disabled_names(kind):
            row(n, read_plist(disabled_path(kind, n)), "nonaktif", "-", "-")
    elif a.act == "show":
        print(json.dumps(definition(kind, a.name)))
    elif a.act == "enable":
        enable(kind, a.name)
    elif a.act == "disable":
        disable(kind, a.name)
    elif a.act == "edit":
        edit(kind, a)
    elif a.act == "add":
        cmd_add(kind, a)
    elif a.act == "status":
        for n in targets(kind, a.name):
            print(n, *info(kind, n))
    elif a.act == "logs":
        for n in [a.name] if a.name in disabled_names(kind) else targets(kind, a.name):
            f = LOGS / f"{n}.log"
            print(f"== {f}")
            if f.exists():
                print(tail_file(f, min(a.n, 500)))
    elif a.act == "runs":
        on = names(kind)
        known = [a.name] if a.name in disabled_names(kind) else targets(kind, a.name)
        taskhist.show(kind, known, lambda n: n in on and info(kind, n)[0] == "jalan", lambda n: n in on and recorded(kind, n), a.json)
    elif a.act == "restart":
        bad = []
        for n in targets(kind, a.name):
            if not recorded(kind, n) and not start_recording(kind, n) and recorded(kind, n):
                started = read_plist(plist_path(kind, n)).get("RunAtLoad")  # then loading it has already started it
                r = lc("print" if started else "kickstart", f"gui/{UID}/{label(kind, n)}")
            elif info(kind, n)[0] == "tidak dimuat":  # kickstart only knows loaded tasks, and the unloaded one is exactly the one to bring back
                r = lc("bootstrap", f"gui/{UID}", str(plist_path(kind, n)))
            else:
                r = lc("kickstart", "-k", f"gui/{UID}/{label(kind, n)}")
            print(n, "restart" if not r.returncode else r.stderr.strip())
            if r.returncode:
                bad.append(n)
        if bad:
            die(f"gagal dimulai ulang: {', '.join(bad)}")
    elif a.act == "remove":
        saved = {x: read_plist(disabled_path(kind, x)) for x in disabled_names(kind)}
        saved = {x: p for x, p in saved.items() if a.name in (x, p.get("LabGroup"))} if a.name not in names(kind) else {}
        for n, p in saved.items():
            disabled_path(kind, n).unlink()
            _drop_script(p)
            taskhist.forget(kind, n)
            print("dihapus:", n, "(sedang dimatikan)")
        if saved and not group(kind, a.name, names(kind)):
            return
        bad = []
        for n in targets(kind, a.name):
            why = remove_one(kind, n)
            if why:
                bad.append(f"{n} masih berjalan, belum dihapus: {why}")
            else:
                taskhist.forget(kind, n)
                print("dihapus:", n, "(log dipertahankan)")
        if bad:
            die("; ".join(bad))


def often(p):
    """True when a cron job runs more than once an hour. Then one failure can be a passing one; for a rarer job every failure counts."""
    if "StartInterval" in p:
        return p["StartInterval"] < 3600
    rows = p.get("StartCalendarInterval") or []
    rows = [rows] if isinstance(rows, dict) else rows
    hours = [tuple(sorted((k, v) for k, v in r.items() if k != "Minute")) for r in rows]
    return len(set(hours)) < len(hours)


def health():
    """`macpanel sys tasks`: what the panel needs to notice a worker that keeps stopping, a cron job that failed, and a task that still calls `lab` (old).
    Switched-off tasks are left out."""
    out = []
    for kind in ("worker", "job"):
        for n in names(kind):
            (state, _, code, runs), p = info(kind, n), read_plist(plist_path(kind, n))
            out.append({"kind": kind, "name": n, "state": state, "exit": code, "runs": int(runs) if runs.isdigit() else 0, "often": often(p), "old": bool(oldname.in_task(p))})
    print(json.dumps({"tasks": out}))
