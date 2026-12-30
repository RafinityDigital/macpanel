"""The work on the folder and the database of a test copy: the clone of the parent, its branch, the deploy steps, and the way back when a step fails.

Nothing here writes to the parent. Its folder is cloned and its database is dumped; every other path is one of the copy, and is checked before something in it is
deleted. Code of the project runs in the closed box. Only what has to download packages can reach the internet, after the keys are gone, and it can write to
nothing but the copy either.
"""

import contextlib
import ctypes
import json
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path

from labcli import db, dbcore, deploy, deployhist, deployrun, gitrepo, install, previewbox, previewenv, projects, restoredb, worker
from labcli import previewrec as rec
from labcli.core import ENV, die, run_child, sh, stream
from labcli.setup import SetupError

UPLOADS = {"laravel": "storage/app", "wordpress": "wp-content/uploads"}
CACHED = ("bootstrap/cache/*.php", "public/hot")  # hold the settings and the paths of the parent; while they are there Laravel does not read .env
# Not wanted in a copy: old settings, logs, and what visitors of the parent left in its sessions and its cache.
NOT_COPIED = (".env.bak.*", ".env*.php", "*.log", "storage/logs/*", "storage/framework/sessions/*", "storage/framework/cache/data/*", "storage/framework/views/*", *CACHED)
GIT_LOCKS = ("index.lock", "HEAD.lock", "config.lock", "shallow.lock", "packed-refs.lock")

DOWNLOADS = ("composer_install", "composer_install_nodev", "dump_autoload", "node_install", "node_build", "go_build", "pip_install")
IN_BOX = ("artisan_migrate", "artisan_storage_link", "artisan_optimize_clear", "artisan_optimize")
STEPS = (*DOWNLOADS, *IN_BOX)
WHENEVER = ("git_pull", "fpm_restart", "app_restart", "artisan_queue_restart", "workers_restart")  # part of every update of a copy, or there is nothing for it to do
FIRST = ("composer_install", "pip_install", "node_install", "node_build", "go_build", "artisan_migrate")


class Stop(Exception):
    """A step did not work. The text is what the owner reads."""


# ---------------------------------------------------------------- the folder


def repo_problem(d):
    """Why this folder cannot be followed by a copy, or "". A .git that is shared with another folder is refused: what the copy does would happen there too."""
    g = d / ".git"
    if g.is_symlink() or not g.is_dir() or any(p.is_symlink() for p in g.iterdir()):
        return "folder situs ini bukan repositori Git yang berdiri sendiri"
    if not gitrepo.config(d, "--get", "remote.origin.url").stdout.strip():
        return "repositori situs ini tidak punya alamat asal (remote origin)"
    return ""


def git(d, *args):
    """Git on exactly this folder: core.worktree in a copied config could point to the one of the parent."""
    e = {k: v for k, v in ENV.items() if not k.startswith("GIT_")} | {"LC_ALL": "C"}
    return sh(gitrepo.argv(f"--git-dir={d}/.git", f"--work-tree={d}", *args), cwd=str(d), env=e)


def must(r, what):
    if r.returncode:
        raise Stop(f"{what}: {((r.stderr or r.stdout).strip().splitlines() or ['tanpa pesan'])[-1][:200]}")
    return r.stdout


def wipe(d, pattern):
    """Delete what matches in this folder. Never through a link: a project can keep its uploads outside its folder, and those belong to the parent too."""
    base = d.resolve()
    for p in list(d.glob(pattern)):
        if p.parent.resolve() == base / p.parent.relative_to(d):
            deployhist.remove(p)


def clone(src, dst):
    """Clone a whole folder. On APFS it takes no space until one of the two changes; on another disk it is copied in full."""
    if deployhist.clone(src, dst):
        return
    deployhist.remove(dst)
    must(sh(["/usr/bin/rsync", "-a", f"{src}/", f"{dst}/"]), "folder gagal disalin")


def make_folder(name, c):
    """The folder of the copy: complete under a name that nothing else can have, then in its place with its mark."""
    src, new, d = Path(c["src"]), rec.aside(name, c["token"], "new"), rec.folder(name)
    clone(src, new)
    for x in NOT_COPIED:
        wipe(new, x)
    if c["kind"] in UPLOADS and not c["uploads"]:
        wipe(new, UPLOADS[c["kind"]] + "/*")
    for x in GIT_LOCKS:
        (new / ".git" / x).unlink(missing_ok=True)
    rec.own(new, c["token"])
    if os.path.lexists(d):
        raise Stop(f"folder {name} sudah ada")
    os.rename(new, d)
    install.relink(src, d)
    previewenv.venv_moved(src, d)


def checkout(name, c, commit):
    """Put the folder at this commit and its settings back to those of the copy. In between it can hold the settings of the parent, so nothing may run then:
    `dirty` is on the disk before git starts, and serve() refuses a copy that has it."""
    d = rec.folder(name)
    why = rec.not_ours(name, c)
    if why:
        raise Stop(why)
    rec.update(name, dirty=True)
    must(git(d, "symbolic-ref", "HEAD", f"refs/heads/{c['branch']}"), "cabang tidak bisa dipasang")
    must(git(d, "reset", "-q", "--hard", commit), "cabang tidak bisa dipasang")
    settle(name, c)


def settle(name, c):
    d, src = rec.folder(name), Path(c["src"])
    for x in CACHED:
        wipe(d, x)
    kv = previewenv.cred(c["db"], c["engine"]) if c.get("db") else None
    blank = rec.read()["sites"].get(c["parent"], {}).get("blank") or []
    about = dict(src=src, out=d, parent=c["parent"], name=name, was=c.get("was", ""), kv=kv, sqlite=c.get("engine") == "sqlite", blank=blank)
    gone = previewenv.apply(about)
    if c["kind"] in previewbox.APPS:
        gone += app(name, c, about)
    held = previewenv.still_holds(d, previewenv.find(src))
    if held:
        raise Stop(f"kata sandi database situs induk masih tertulis di {held}. Pindahkan ke .env dulu, lalu coba lagi")
    rec.update(name, dirty=False, blank=sorted({x for x in gone if re.fullmatch(r"[A-Z][A-Z0-9_]{1,80}", x)}))


def app(name, c, about):
    """How the app of the parent is started, with the folder and the port of the copy. Returns the names of the settings that are empty now."""
    d, parent = rec.folder(name), c["parent"]
    meta = projects.app_of(parent)
    if not meta or meta["dir"] != c["src"]:
        raise Stop("cara menjalankan aplikasi situs induk tidak diketahui")
    f = next(x for x in (worker.plist_path("worker", parent), worker.disabled_path("worker", parent)) if x.exists())
    p, argv, old = worker.read_plist(f), shlex.split(meta["run"]), str(meta["port"] or "")
    moved = [str(d) + x[len(c["src"]) :] if x == c["src"] or x.startswith(c["src"] + "/") else x for x in argv]
    moved = [re.sub(rf"(^|[:=]){re.escape(old)}$", lambda m: m.group(1) + str(c["port"]), x) if old else x for x in moved]
    env = {str(k): str(v) for k, v in (p.get("EnvironmentVariables") or {}).items()}
    kept = previewenv.worker_env(env, about)
    previewbox.folders(name)
    previewbox.write_app(name, moved, kept, meta["dotenv"])
    shown = {k: meta[k] for k in ("kind", "runtime", "build", "target", "start")}
    install.write_secret(d / projects.META, json.dumps({**shown, "port": c["port"], "run": shlex.join(moved)}, indent=1) + "\n")
    if "PORT" in previewenv.values(install.read_env(d / ".env") if (d / ".env").is_file() else ""):  # read by an app that lets its .env win
        install.write_secret(d / ".env", install.set_env_kv(install.read_env(d / ".env"), {"PORT": str(c["port"])}))
    return [k for k, v in env.items() if v and k in kept and not kept[k]]


# ---------------------------------------------------------------- how much it takes


def own_size(d):
    """Bytes that only this folder uses. A clone shares its blocks with the parent, which `du` counts in full for both."""

    class Ask(ctypes.Structure):
        _fields_ = [("count", ctypes.c_ushort), ("zero", ctypes.c_uint16), *[(x, ctypes.c_uint32) for x in ("common", "volume", "folder", "file", "fork")]]

    class Got(ctypes.Structure):
        _pack_, _layout_ = 1, "ms"
        _fields_ = [("length", ctypes.c_uint32), ("size", ctypes.c_int64)]

    libc = ctypes.CDLL(None, use_errno=True)
    ask, got, total = Ask(5, 0, 0, 0, 0, 0, 0x8), Got(), 0  # ATTR_CMNEXT_PRIVATESIZE
    for base, _, files in os.walk(d):
        for f in files:
            p = os.path.join(base, f)
            if libc.getattrlist(os.fsencode(p), ctypes.byref(ask), ctypes.byref(got), ctypes.sizeof(got), ctypes.c_ulong(0x21)) == 0:  # NOFOLLOW, ATTR_CMN_EXTENDED
                total += max(0, got.size)
            else:
                with contextlib.suppress(OSError):
                    total += os.lstat(p).st_blocks * 512
    return total


# ---------------------------------------------------------------- the database


def dumps(c):
    """Every dump of the database of this copy, also one that is half written."""
    if not c.get("db") or not previewenv.safe(c["db"]):
        return []
    return [p for pat in (f"{c['db']}-{c['engine']}-[0-9]*.sql.gz", f".{c['db']}-{c['engine']}-[0-9]*.sql.gz.part") for p in db.BK.glob(pat)]


def fill(name, c):
    """Empty the database of the copy and load the one of the parent into it, with its schedules off. The parent is only read."""
    if c["engine"] == "sqlite":
        src, dst = Path(c["src"]) / c["was"], rec.folder(name) / c["was"]
        if src.is_file():
            dst.unlink(missing_ok=True)
            deployrun.copy_sqlite(src, dst)
        return
    eng, n = c["engine"], c["db"]
    cred = dbcore.project_cred(n, eng)
    f = db.dump(c["was"], eng, named=n)
    try:
        db.scan_dump(f, eng)
        want = restoredb.count_tables(eng, c["was"])
        lines = db.clean_lines(f, eng)
        why = db.refill(eng, n, cred, map(restoredb.event_off, lines) if dbcore.is_my(eng) else lines)
        if why:
            raise Stop(f"isi database gagal disalin: {why[:240]}")
        if restoredb.count_tables(eng, n) < want:
            raise Stop("isi database gagal disalin: tidak semua tabel masuk")
        restoredb.disable_events(eng, n)
        if c["kind"] == "laravel":
            no_queue(eng, n, cred, previewenv.values(install.read_env(rec.folder(name) / ".env")).get("DB_PREFIX", ""))
    except SetupError as e:
        raise Stop(f"isi database gagal disalin: {e}") from e
    finally:
        f.unlink(missing_ok=True)


def no_queue(eng, n, cred, prefix):
    """Jobs that wait in the queue of the parent (emails, invoices) must not run a second time from the copy."""
    if not re.fullmatch(r"\w{0,40}", prefix):
        return
    names = [f"{prefix}jobs", f"{prefix}job_batches"]
    ask = "SELECT table_name FROM information_schema.tables WHERE table_schema={} AND table_name IN ({})"
    q = ask.format(f"'{n}'" if dbcore.is_my(eng) else "current_schema()", ", ".join(f"'{x}'" for x in names))
    r = dbcore.my_run(q, ["-N"], eng=eng) if dbcore.is_my(eng) else dbcore.pg_run(q, ["-At"], db=n)
    have = [x for x in r.stdout.split() if x in names]
    mark = "`" if dbcore.is_my(eng) else '"'
    rc, err = db.load_lines(eng, n, cred, [f"DELETE FROM {mark}{x}{mark};\n".encode() for x in have]) if have else (0, "")
    if r.returncode or rc:
        raise Stop(f"antrean lama di database salinan gagal dikosongkan: {(err or r.stderr).strip()[:200]}")


# ---------------------------------------------------------------- steps


def available(d, v):
    return [s for s, _ in deploy.available(d, v) if s in STEPS]


def chosen(site, d, v):
    """The steps for the copies of a site: the ones that were set, or what its kind needs. Only those that this folder has."""
    there = available(d, v)
    own = rec.read()["sites"].get(site, {}).get("steps")
    return [s for s in (own if isinstance(own, list) else FIRST) if s in there]


def run_boxed(name, c, argv, capture=False):
    kw = previewbox.boxed(name, c, argv)
    if capture:
        return subprocess.run(kw.pop("args"), **kw, text=True, capture_output=True, timeout=120)
    return run_child(kw.pop("args"), **kw)


def step(name, c, what):
    """One deploy step of the copy. deploy.run_step knows the commands; here is where each of them runs."""
    d, v = rec.folder(name), c.get("php") or None
    previewbox.folders(name)

    def runner(cmd, cwd=None, env=None, stdin=None):
        if what in IN_BOX:
            return run_boxed(name, c, [cmd[0], *previewbox.php_flags(name), *cmd[1:]]).returncode
        composer = what in ("composer_install", "composer_install_nodev", "dump_autoload")
        argv, e = previewbox.downloading(name, c, [*cmd, "--no-scripts"] if composer else cmd, env if composer else projects.proxy_env(env))
        rc = stream(argv, cwd=cwd, env=e, stdin=stdin)
        return rc or (scripts(name, c, cmd[0]) if composer else 0)  # its scripts need no internet, so they run in the closed box

    if what not in STEPS or not deploy.run_step(what, d, v, run=runner):
        raise Stop(f"berhenti di langkah '{what}'")


def scripts(name, c, php):
    """What Composer runs after an install, in the box."""
    have = json.loads((rec.folder(name) / "composer.json").read_text() or "{}").get("scripts") or {}
    for event in ("post-autoload-dump", "post-install-cmd"):
        if event in have and (rc := run_boxed(name, c, [php, *previewbox.php_flags(name), deploy.COMPOSER, "run-script", "--no-interaction", event]).returncode):
            return rc
    return 0


def pending(name, c):
    """Whether there are migrations that have not run. Anything that cannot be told counts as yes: then the database is saved first."""
    try:
        r = run_boxed(name, c, [deploy.php_binary(c["php"]), *previewbox.php_flags(name), "artisan", "migrate:status", "--no-interaction", "--no-ansi"], capture=True)
    except subprocess.TimeoutExpired:
        return True
    return bool(r.returncode or re.search(r"\bPending\b|^\|\s*No\b", r.stdout, re.M))


# ---------------------------------------------------------------- the way back


class Undo:
    """What an update changes, saved before it does. On the disk, in a folder with the token of the copy in its name: an update that was killed is taken back
    by the next one."""

    def __init__(self, name, c):
        self.name, self.c, self.box = name, c, rec.aside(name, c["token"], "undo")

    @property
    def info(self):
        return self.box / "info.json"

    def there(self):
        return self.info.is_file()

    def begin(self, commit):
        self.drop()
        self.box.mkdir(mode=0o700)
        self.have = {"commit": commit, "saved": {}, "db": "", "tables": 0}
        self.write()

    def write(self):
        tmp = self.box / ".info.tmp"
        tmp.write_text(json.dumps(self.have))
        tmp.replace(self.info)

    def save(self, paths):
        d = rec.folder(self.name)
        for p in paths:
            src, n = d / p, str(len(self.have["saved"]))
            if p in self.have["saved"] or src.is_symlink():
                continue
            if src.exists():
                clone(src, self.box / n) if src.is_dir() else shutil.copy2(src, self.box / n)
            self.have["saved"][p] = n if src.exists() else None
            self.write()

    def save_database(self):
        """The dump has the name of the database of the copy, so `remove` finds it as well."""
        c = self.c
        if self.have["db"] or not c.get("engine"):
            return
        if c["engine"] == "sqlite":
            f = rec.folder(self.name) / c["was"]
            if not f.is_file():
                return
            deployrun.copy_sqlite(f, self.box / "db.sqlite")
            self.have["db"] = str(self.box / "db.sqlite")
        elif c.get("db"):
            self.have["tables"] = restoredb.count_tables(c["engine"], c["db"])
            self.have["db"] = str(db.dump(c["db"], c["engine"]))
        self.write()

    def back(self):
        """Code, packages and database as they were. The app must be stopped. Raises Stop when the copy cannot be brought back."""
        name, c = self.name, self.c
        self.have = json.loads(self.info.read_text())
        d = rec.folder(name)
        checkout(name, c, self.have["commit"])
        bad = [p for p, n in self.have["saved"].items() if not deployhist.swap_in(self.box / n if n else None, d / p)]
        settle(name, c)  # what came back can hold settings as well
        f = Path(self.have["db"]) if self.have["db"] else None
        if f and c["engine"] == "sqlite":
            (d / c["was"]).unlink(missing_ok=True)
            deployrun.copy_sqlite(f, d / c["was"])
        elif f:
            if not f.is_file() or f not in dumps(c):
                raise Stop("simpanan database salinan ini tidak ada lagi")
            try:
                db.scan_dump(f, c["engine"])
                restoredb.replace_one(c["engine"], c["db"], lambda: db.clean_lines(f, c["engine"]), self.have["tables"])["dump"].unlink(missing_ok=True)
            except (SetupError, SystemExit) as e:
                raise Stop("database salinan tidak bisa dikembalikan. Pakai Salin ulang isi, atau hapus salinannya") from e
        if bad:
            raise Stop(f"{', '.join(bad)} tidak bisa dikembalikan")
        self.drop()

    def drop(self):
        """Only the dump that this update made: others may have been made by the owner, and go when the copy goes."""
        with contextlib.suppress(OSError, ValueError, KeyError):
            f = Path(json.loads(self.info.read_text())["db"] or "/")
            if f in dumps(self.c):
                f.unlink(missing_ok=True)
        if self.box.exists():
            shutil.rmtree(self.box)


def tip(d, branch):
    return must(git(d, "rev-parse", "--verify", f"refs/remotes/origin/{branch}^{{commit}}"), "cabang tidak terbaca").strip()


def head(d):
    """(commit, subject) of the folder."""
    r = git(d, "log", "-1", "--format=%H%x09%s")
    commit, _, subject = r.stdout.strip().partition("\t")
    return commit, subject[:120]


def fetch(d, branch):
    why = gitrepo.fetch(d, branch)
    if why:
        raise Stop(why)
    return tip(d, branch)


def refuse_branch(branch):
    if not rec.branch_ok(branch):
        die("nama branch tidak valid")
