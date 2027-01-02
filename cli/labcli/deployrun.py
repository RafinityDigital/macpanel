"""macpanel deploy run | history | rollback | restore-db.

A deploy that fails is taken back: the code goes to the commit of before, and vendor, node_modules and the build output come back from a copy. A database is
copied before its migrations run, but only comes back when somebody asks for it, because that also throws away what was stored since.
"""

import contextlib
import fcntl
import re
import sqlite3
import time
from pathlib import Path

from labcli import db, dbaccess, deploy, deployhist, detect, laravelsetup, previewenv, previewrec, restoredb
from labcli.core import die, sh, tld
from labcli.dbcore import PROJ
from labcli.gitrepo import GIT
from labcli.public import dump
from labcli.setup import SetupError
from labcli.undo import hold_signals, stoppable

COMPOSER = ("vendor", "bootstrap/cache")
# What a step writes that git does not hold. Paths that git does hold are no problem: they are handled as well.
TOUCHES = {
    "composer_install": COMPOSER,
    "composer_install_nodev": COMPOSER,
    "composer_update": (*COMPOSER, "composer.lock"),
    "dump_autoload": COMPOSER,
    "artisan_optimize": ("bootstrap/cache",),
    "artisan_optimize_clear": ("bootstrap/cache",),
    "node_install": ("node_modules",),
    "node_build": ("public/build", "public/js", "public/css", "public/mix-manifest.json", "bootstrap/ssr", "build", "dist", "out", ".next", ".output"),
    "go_build": ("bin",),
    "pip_install": (".venv",),
}
MIGRATES = ("artisan_migrate", "app_migrate")
RESTARTS = ("fpm_restart", "artisan_queue_restart", "app_restart", "workers_restart")
FOREIGN = "-- database di .env tidak dikelola MacPanel, jadi TIDAK disalin"
TRIES, PAUSE = 8, 3  # a site may need a moment after a restart


def git(d, *args):
    return sh([GIT, "-C", str(d), *args])


def head(d):
    """(commit, "abc1234 subject", branch); empty without git."""
    if not (d / ".git").exists():
        return "", "", ""
    return git(d, "rev-parse", "HEAD").stdout.strip(), git(d, "log", "-1", "--format=%h %s").stdout.strip()[:120], git(d, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()


def answers(site):
    """HTTP code of the site on this Mac; 0 when it does not answer."""
    host = f"{site}.{tld()}"
    cmd = ["/usr/bin/curl", "-sk", "-o", "/dev/null", "-m", "15", "-A", "panel-probe", "-w", "%{http_code}", "--resolve", f"{host}:443:127.0.0.1", f"https://{host}/"]
    out = sh(cmd).stdout.strip()
    return int(out) if out.isdigit() else 0


def database_of(d, step):
    """(the database that the migrations of this project change, the user that .env has for it); NONE when MacPanel does not manage it, and then it is not copied."""
    if step == "app_migrate":
        try:
            s, user = previewenv.find(d), previewenv.user_of(d)
        except previewenv.Refused:
            s, user = previewenv.NONE, ""
    else:
        text = laravelsetup.read(d / ".env")
        get = lambda key: laravelsetup.value(text, key)
        eng = "" if laravelsetup.elsewhere(text) or get("DB_URL") or get("DATABASE_URL") else laravelsetup.engine(text)
        s, user = previewenv.Source(eng, get("DB_DATABASE") or ("database/database.sqlite" if eng == "sqlite" else ""), get("DB_PASSWORD")), get("DB_USERNAME")
    if s.engine != "sqlite" and (s.remote or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", s.name) or not (PROJ / f"{s.name}.{s.engine}.env").exists()):
        return previewenv.NONE, ""
    return s, user


def need_inside(only, d, f):
    """An SQLite file belongs to the site whose project it is in."""
    if only is not None and not detect.inside(d, f):
        die("berkas SQLite situs ini ada di luar folder proyeknya, jadi hanya admin yang bisa memakainya di sini. Minta admin menjalankannya, atau pindahkan berkas itu ke dalam folder proyek")


def need_access(only, d, s, user):
    """The copy before a migration is made with the main account of the engine. Who may not manage this database gets it only when the project can open it by itself."""
    if s.engine == "sqlite":
        need_inside(only, d, d / s.name)
    elif s.engine and not dbaccess.may(only, s.engine, s.name) and not dbaccess.opens(s.engine, s.name, user, s.password):
        die(
            f"database {s.name} ({s.engine}) belum dipilihkan untuk akun Anda, dan akun di .env situs ini tidak bisa membukanya, jadi migrasi ditolak. "
            "Betulkan nama pengguna dan kata sandi database di .env, atau minta admin memilihkan database itu di menu Pengguna"
        )


class Run:
    """One entry of the history while it is being made."""

    def __init__(self, site, d, v, steps, kind="deploy"):
        self.site, self.d, self.v, self.steps = site, d, v, steps
        self.runs = settled(deployhist.load(site, d))
        commit, title, branch = head(d)
        self.e = dict(id=deployhist.new_id(self.runs), kind=kind, at=int(time.time()), end=0, status="running", steps=steps, branch=branch, before=commit, before_title=title)
        self.e |= dict(after=commit, after_title=title, saved={}, redo=[], db=None, kept=True)
        self.box = deployhist.folder(site) / self.e["id"]
        self.runs.append(self.e)
        self.write()
        self.box.mkdir(mode=0o700)

    def write(self):
        deployhist.store(self.site, self.d, self.runs)

    def save(self, paths, step=""):
        """Copy these paths before they change; one that is already copied stays as it was at the start."""
        saved = self.e["saved"]
        for p in paths:
            src = self.d / p
            if p in saved or src.is_symlink():
                continue
            if not src.exists():
                saved[p] = None
                continue
            name = str(len(saved))
            if deployhist.clone(src, self.box / name):
                saved[p] = name
            elif step and step not in self.e["redo"]:  # another disk, or not APFS: this step runs again instead
                self.e["redo"].append(step)
        self.write()

    def save_database(self, step, only):
        """Before migrations. Stops the deploy when the copy fails: without it there would be no way back. Only Laravel can say beforehand whether there is something to
        do; for any other app the database is always copied."""
        if step == "artisan_migrate" and laravelsetup.migrations(self.d, self.v) == "done":
            print("-- tidak ada migrasi baru, jadi database tidak disalin", flush=True)
            return
        s, user = database_of(self.d, step)
        need_access(only, self.d, s, user)  # again: .env can be another one than when the deploy began
        if s.engine == "sqlite":
            f = self.d / s.name
            if f.is_file():
                copy_sqlite(f, self.box / "db.sqlite")
                self.e["db"] = dict(engine=s.engine, name=f.name, path=str(f), file=str(self.box / "db.sqlite"), tables=0, can=True)
        elif s.engine:
            out = db.dump(s.name, s.engine)
            self.e["db"] = dict(engine=s.engine, name=s.name, path="", file=str(out), tables=restoredb.count_tables(s.engine, s.name), can=True)
        if self.e["db"]:
            print(f"-- database {self.e['db']['name']} disalin sebelum migrasi", flush=True)
        elif not s.engine:  # made without the panel, so its password to read everything is not known here
            print(FOREIGN, flush=True)
        self.write()

    def finish(self, status):
        commit, title, _ = head(self.d)
        self.e |= dict(status=status, end=int(time.time()), after=commit, after_title=title)
        self.runs = deployhist.prune(self.site, self.runs)
        self.write()


def settled(runs):
    """With the lock in hand nothing is running: a run that still says so was killed."""
    for r in runs:
        if r["status"] == "running":
            r["status"] = "cut"
    return runs


def copy_sqlite(src, dst):
    with contextlib.closing(sqlite3.connect(src)) as a, contextlib.closing(sqlite3.connect(dst)) as b:
        a.backup(b)
    dst.chmod(0o600)


def go_back(site, d, v, runs, i):
    """Put code and folders in the state of before runs[i]. Returns the reason when that is refused; then nothing was changed."""
    todo = {}
    for r in runs[i:]:
        for p, name in r["saved"].items():
            todo.setdefault(p, deployhist.folder(site) / r["id"] / name if name else None)
    before = runs[i]["before"]
    if before and head(d)[0] != before:
        for p in todo:  # files of git inside a copied folder: a build changed them, and git would refuse to touch them
            if git(d, "ls-files", "--", p).stdout.strip():
                git(d, "checkout", "-q", "HEAD", "--", p)
        r = git(d, "reset", "-q", "--keep", before)  # keeps local changes, and stops when they are in the way
        if r.returncode:
            return (r.stderr.strip().splitlines() or ["git"])[-1][:200]
    bad = [p for p, copy in todo.items() if not deployhist.swap_in(copy, d / p)]
    if bad:
        print(f"PERINGATAN: {', '.join(bad)} tidak bisa dikembalikan; jalankan lagi langkah pemasangannya", flush=True)
    for s in dict.fromkeys(s for r in runs[i:] for s in r["redo"]):
        deploy.run_step(s, d, v)
    offered = {s for s, _ in deploy.available(d, v)}
    for s in RESTARTS:
        if s in offered and (s == "fpm_restart" or any(s in r["steps"] for r in runs[i:])):
            deploy.run_step(s, d, v)
    return ""


def undo_failed(run, was=0):
    """was: what the site answered before this deploy."""
    print("== kembali ke versi sebelumnya ==", flush=True)
    why = go_back(run.site, run.d, run.v, run.runs, len(run.runs) - 1)
    if why:
        run.finish("stuck")
        print(f"PERINGATAN: kode TIDAK dikembalikan: {why}", flush=True)
        return
    if (run.e["db"] or {}).get("engine") != "sqlite":  # that copy of the database lies in the same folder
        deployhist.drop(run.site, run.e)
    run.finish("undone")
    print("kode sudah kembali ke versi sebelum deploy ini", flush=True)
    if run.e["db"]:
        print("catatan: migrasinya mungkin sudah mengubah database. Database tidak ikut dikembalikan; kalau perlu, pakai Kembalikan database di riwayat deploy", flush=True)
    now = broken(run.site, was)  # the old code was started again as well, and needs its moment
    if now is not None:
        print(f"PERINGATAN: situs masih menjawab HTTP {now}, padahal sebelumnya {was}. Periksa log aplikasinya", flush=True)


def broken(site, was):
    """What a site that worked before answers now that it does not, None when it does. A site that already failed says nothing about this deploy."""
    if not 200 <= was < 500:
        return None
    for i in range(TRIES):
        if i:
            time.sleep(PAUSE)
        now = answers(site)
        if 200 <= now < 500:
            return None
    return now


def healthy(site, was):
    now = broken(site, was)
    if now is not None:
        print(f"situs menjawab HTTP {now} sesudah deploy, padahal sebelumnya {was}", flush=True)
    return now is None


def run_cmd(a):
    d, v = deploy.project(a.site)
    ok_ids = {i for i, _ in deploy.available(d, v)}
    steps = [s for s in a.steps.split(",") if s]
    if not steps or len(steps) > deploy.MAX_STEPS:
        die("pilih 1-12 langkah")
    for s in steps:
        if s not in ok_ids:
            die(f"langkah '{s}' tidak tersedia untuk proyek ini (tersedia: {', '.join(sorted(ok_ids)) or '-'})")
    with deploy.only_one(a.site), stoppable():
        for s in steps:
            if s in MIGRATES:
                need_access(a.only_db, d, *database_of(d, s))
        was = answers(a.site)
        run = Run(a.site, d, v, steps)
        try:
            for s in steps:
                if s in MIGRATES:
                    run.save_database(s, a.only_db)
                run.save(TOUCHES.get(s, ()), s)
                if not deploy.run_step(s, d, v):
                    die(f"berhenti di langkah '{s}'")
            if not healthy(a.site, was):
                die("situs tidak menjawab dengan benar sesudah deploy")
        except BaseException:
            hold_signals()
            undo_failed(run, was)
            raise
        run.finish("ok")
    print("OK: deploy selesai")


def can_go_back(d, runs, i):
    """A deploy can be taken back while its copies, and those of every later deploy, are here, and nobody moved the branch in between."""
    r, last = runs[i], runs[-1]
    if r["status"] not in ("ok", "cut", "stuck") or not all(x["kept"] or x["status"] == "undone" for x in runs[i:]):
        return False
    commit, _, branch = head(d)
    if branch != r["branch"] or (last["status"] in ("ok", "undone") and commit != last["after"]):
        return False
    return commit != r["before"] or any(x["saved"] for x in runs[i:])


def busy(site):
    """Whether a deploy holds the lock of this site right now."""
    try:
        with (deploy.LOCKS / f"{site}.lock").open() as f:
            fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
        return False
    except FileNotFoundError:
        return False
    except OSError:
        return True


def history(a):
    d, _ = deploy.project(a.site)
    runs = deployhist.load(a.site, d)
    now = busy(a.site)
    runs = runs if now else settled(runs)
    rows = []
    for i, r in enumerate(runs):
        m = r["db"]
        row = {k: r[k] for k in ("id", "kind", "at", "end", "status", "steps", "before_title", "after_title")}
        rows.append(row | dict(can=not now and can_go_back(d, runs, i), db=dict(name=m["name"], engine=m["engine"], can=m["can"] and Path(m["file"]).is_file()) if m else None))
    rows.reverse()
    if a.json:
        print(dump(dict(site=a.site, runs=rows)))
        return
    for r in rows:
        print(f"{r['id']:20} {r['kind']:9} {r['status']:8} {'<-' if r['can'] else '  '} {r['before_title'][:40]} -> {r['after_title'][:40]}")


def pick(site, d, rid):
    runs = settled(deployhist.load(site, d))
    i = next((i for i, r in enumerate(runs) if r["id"] == rid), None)
    if i is None:
        die("deploy itu tidak ada di riwayat")
    return runs, i


def rollback(a):
    d, v = deploy.project(a.site)
    with deploy.only_one(a.site), stoppable():
        runs, i = pick(a.site, d, a.id)
        if not can_go_back(d, runs, i):
            die("deploy itu tidak bisa dibatalkan lagi: salinannya sudah dihapus, atau kodenya berubah di luar MacPanel")
        run = Run(a.site, d, v, sorted({s for r in runs[i:] for s in r["steps"] if s in RESTARTS}), "rollback")
        run.save(sorted({p for r in runs[i:] for p in r["saved"]}))
        try:
            why = go_back(a.site, d, v, run.runs, i)
            if why:
                die(f"kode TIDAK dikembalikan: {why}")
        except BaseException:
            hold_signals()
            undo_failed(run)
            raise
        run.finish("ok")
    print(f"OK: {a.site} kembali ke {run.e['after_title'] or 'keadaan sebelum deploy itu'}")
    if any(r["db"] for r in runs[i:]):
        print("catatan: database tidak ikut dikembalikan")


def restore_db(a):
    d, _ = deploy.project(a.site)
    with deploy.only_one(a.site):
        runs, i = pick(a.site, d, a.id)
        m = runs[i]["db"]
        f = Path(m["file"]) if m else None
        if not m or not m["can"] or not f.is_file():
            die("salinan database dari deploy itu tidak ada atau tidak bisa dimuat")
        if m["engine"] == "sqlite":
            target = Path(m["path"])
            need_inside(a.only_db, d, target)
            old = target.with_name(f"{target.name}.bak.{time.strftime('%Y%m%d-%H%M%S')}")
            copy_sqlite(target, old)
            copy_sqlite(f, target)
        else:
            dbaccess.need(a.only_db, m["engine"], m["name"])
            db.scan_dump(f, m["engine"])
            try:
                old = restoredb.replace_one(m["engine"], m["name"], lambda: db.clean_lines(f, m["engine"]), m["tables"])["dump"]
            except SetupError as e:
                die(f"database tidak dikembalikan: {e}")
    print(f"isi database yang tadi disimpan di {old}", flush=True)
    print(f"OK: database {m['name']} kembali ke isi sebelum deploy itu")


def deploy_cmd(a):
    if a.act in ("run", "rollback", "restore-db"):
        previewrec.refuse(a.site)
    if a.act in ("run", "history", "rollback", "restore-db"):
        return {"run": run_cmd, "history": history, "rollback": rollback, "restore-db": restore_db}[a.act](a)
    return deploy.deploy(a)
