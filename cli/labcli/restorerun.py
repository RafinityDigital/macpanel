"""macpanel restore apply: restores sites, databases, workers, and cron from one backup, per item and resumable.

The rules kept here:
  - Existing sites, folders, and databases are only touched when they are named in --replace, and then restoreover.py keeps them first. New folders and
    configurations are created exclusively, and recorded (inode) so that the next run recognizes its own.
  - A failure of one site stops at that site; the cleanup only touches what this run created.
  - Workers and cron are stored turned off (labcli.worker.DISABLED).
  - The key and secret contents stay in memory: not printed, not in arguments, not in the result record.
"""

import contextlib
import json
import os
import re
import shutil
import signal
import subprocess
import time
from urllib.parse import quote

from labcli import deploy, domain, isolaterun, nginxlinks, projects, restoredb, setup, waf, waflists, worker
from labcli import restorebox as box
from labcli import restoreover as ro
from labcli import restoreplan as plan
from labcli.core import APPS_DIR, ENV, MISE, OPS, ROOT, SITES, sh, tld
from labcli.dbcore import PROJ
from labcli.nginx import nginx_test
from labcli.restoreplan import SetupError, t
from labcli.setup import reason
from labcli.undo import stoppable

STEPS = ("files", "env", "db", "packages", "build", "domain", "check")
STEP_LIMIT = 20 * 60  # seconds per package/build command
PLIST_KEYS = ("ProgramArguments", "ProcessType", "Nice", "LabType", "LabApp", "LabSchedule", "KeepAlive", "RunAtLoad", "ThrottleInterval", "StartInterval", "StartCalendarInterval")
LARAVEL_CACHE = ("config.php", "events.php", "packages.php", "services.php", "routes-v7.php")


def step_name(s):
    return {
        "files": t("berkas", "files"),
        "env": ".env",
        "db": "database",
        "packages": t("paket", "packages"),
        "build": "build",
        "domain": t("alamat", "address"),
        "check": t("pemeriksaan", "check"),
    }.get(s, s)


def stopped(e):
    """The whole run was told to stop (undo.stoppable), as opposed to one command that refused."""
    return isinstance(e, SystemExit) and e.code in (128 + signal.SIGTERM, 128 + signal.SIGHUP)


def why_of(e):
    if isinstance(e, Exception):
        return reason(e) or type(e).__name__
    if stopped(e) or not isinstance(e, SystemExit):
        return t("dihentikan sebelum selesai", "stopped before it finished")
    return t("perintah ditolak; pesannya ada di riwayat Pekerjaan", "the command was refused; its message is in the Jobs history")


class Fail(SetupError):
    """A step that failed, with what has to be done next."""

    def __init__(self, msg, fix=""):
        super().__init__(msg)
        self.fix = fix


# ---------------------------------------------------------------- running project commands with a time limit


def descendants(pid):
    kids = {}
    for ln in subprocess.run(["/bin/ps", "-axo", "pid=,ppid="], capture_output=True, text=True).stdout.splitlines():
        p, _, pp = ln.strip().partition(" ")
        kids.setdefault(int(pp), []).append(int(p))
    out, todo = [], [pid]
    while todo:
        cur = todo.pop()
        out.append(cur)
        todo += kids.get(cur, [])
    return out


def run_limited(argv, cwd=None, env=None, stdin=None, limit=None):
    """Like core.stream, with a time limit that also stops the descendants. The process group is not split off: the panel can still stop everything."""
    limit = limit or STEP_LIMIT
    p = subprocess.Popen(argv, cwd=cwd, env=env or ENV, stdin=stdin if stdin is not None else subprocess.DEVNULL)
    try:
        return p.wait(limit)
    except subprocess.TimeoutExpired:
        for pid in descendants(p.pid):
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                continue
        p.wait()
        print("  " + t(f"dihentikan: melewati {limit // 60} menit", f"stopped: took longer than {limit // 60} minutes"), flush=True)
        return 124


# ---------------------------------------------------------------- changing .env and wp-config.php in the restored folder


def replace_file(path, text):
    """Replace the contents of a file in a folder that was created here, mode 0600. Links are refused."""
    if path.is_symlink():
        raise Fail(t(f"{path.name} berupa tautan; tidak diubah", f"{path.name} is a link; it was not changed"))
    tmp = path.with_name(path.name + ".pulih-tmp")
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as w:
        w.write(text)
    os.replace(tmp, path)


def set_env(path, kv):
    """Change values in .env in place; the other lines and their order stay. Returns the names of the variables that changed."""
    lines, changed = path.read_text(errors="surrogateescape").splitlines(), []
    now = plan.dotenv("\n".join(lines))
    for k, v in kv.items():
        if now.get(k) == v:
            continue
        changed.append(k)
        at = [i for i, ln in enumerate(lines) if re.match(rf"^\s*(?:export\s+)?{k}\s*=", ln)]
        if at:
            lines[at[-1]] = f"{k}={v}"
        else:
            lines.append(f"{k}={v}")
    if changed:
        replace_file(path, "\n".join(lines) + "\n")
    return changed


def point_config(d, name, user, pw):
    """Make .env (DB_* or DATABASE_URL) or wp-config.php use the right database user and password. (file, names that changed) or None."""
    env, wp = d / ".env", d / "wp-config.php"
    if env.is_file():
        now = plan.dotenv(env.read_text(errors="surrogateescape"))
        if now.get("DATABASE_URL") and not now.get("DB_DATABASE"):
            ref = plan.db_of_env(now) or {}
            if (ref.get("user"), ref.get("password")) == (user, pw):
                return ".env", []
            url = re.sub(r"^([a-z0-9+]+://)(?:[^/@]*@)?", lambda m: f"{m.group(1)}{user}:{quote(pw, safe='')}@", now["DATABASE_URL"])
            return ".env", set_env(env, {"DATABASE_URL": url})
        return ".env", set_env(env, {"DB_DATABASE": name, "DB_USERNAME": user, "DB_PASSWORD": pw})
    if wp.is_file():
        text, changed = wp.read_text(errors="surrogateescape"), []
        for k, v in (("DB_NAME", name), ("DB_USER", user), ("DB_PASSWORD", pw)):
            new = re.sub(rf"""(define\(\s*['"]{k}['"]\s*,\s*)(['"]).*?\2(\s*\))""", lambda m, v=v: f"{m.group(1)}'{v}'{m.group(3)}", text)
            if new != text:
                changed.append(k)
                text = new
        if changed:
            replace_file(wp, text)
        return "wp-config.php", changed
    return None


# ---------------------------------------------------------------- one restore


class Restore:
    held = None  # restoreover.Over of the site or database being replaced

    def __init__(self, folder, info, raw, st, sites, dbs, tasks, build=True, over=()):
        self.folder, self.info, self.raw, self.st, self.build = folder, info, raw, st, build
        self.sites, self.dbs, self.tasks = sites, dbs, tasks
        self.paths = raw["paths"]
        for k in ("results", "folders", "confs"):
            st.setdefault(k, {})
        self.tried = set()  # databases already tried in this run
        self.fresh = {}  # what this run extracted: {folder: dict}
        self.over = set(over)  # ids of sites and databases on this Mac that may be replaced
        self.staging, self.staged = None, {}  # extracted, but waiting until the site itself is replaced: {folder: path}

    # ---- record

    def note(self, kind, i, **kw):
        r = self.st["results"].setdefault(f"{kind}:{i}", dict(status="wait", step="", steps={}, notes=[], error="", fix=""))
        r.update(kw)
        plan.save_state(self.st)
        return r

    def say(self, who, text):
        with contextlib.suppress(OSError):  # the panel was reloaded halfway: its pipe is closed, the work goes on and the result is in the record
            print(f"[{who}] {text}", flush=True)

    # ---- files

    def extract(self):
        """All folders that are needed, in one pass over the archive, through temporary folders next to their destination."""
        want = []
        again = {s["folder"] for s in self.sites if s["id"] in self.over}
        for s in self.sites:
            f = s["folder"]
            if f and f not in want and (f in again or not plan.ours(self.st, f)) and self.info_size(f):
                if os.path.lexists(APPS_DIR / f) and f not in again:
                    self.fresh[f] = dict(error=t(f"folder wwwroot/{f} sudah ada; tidak ditimpa", f"the folder wwwroot/{f} already exists; it is not overwritten"), skipped=[], files=0)
                else:
                    want.append(f)
        if not want:
            return
        APPS_DIR.mkdir(parents=True, exist_ok=True)
        self.staging = APPS_DIR / f".pulih-{self.info['id']}-{os.getpid()}"
        self.staging.mkdir(mode=0o700)
        self.say(t("berkas", "files"), t(f"mengekstrak {len(want)} folder", f"extracting {len(want)} folders"))
        jobs = {f: self.staging / f for f in want}
        for d in jobs.values():
            d.mkdir()
        self.fresh.update(box.extract(self.folder, self.raw["prefix"], jobs, self.paths.root or str(ROOT)))
        for f, d in jobs.items():
            if self.fresh[f]["error"]:
                continue
            if f in again:
                self.staged[f] = d  # the site keeps running until everything for it is ready
            else:
                self.fresh[f]["error"] = self.place(f, d)

    def info_size(self, f):
        return self.raw["folders"].get(f, {}).get("dir")

    def place(self, f, src):
        """Move it into place. mkdir fails when the name already exists, so a folder of someone else can never be overwritten."""
        dst = APPS_DIR / f
        for proj in {s["project"] for s in self.sites if s["folder"] == f}:
            cache = src / proj / "bootstrap/cache"
            for c in LARAVEL_CACHE if cache.is_dir() and not cache.is_symlink() else ():  # holds paths and passwords of the old Mac; Laravel creates it again
                (cache / c).unlink(missing_ok=True)
        try:
            dst.mkdir()
        except FileExistsError:
            return t(f"folder wwwroot/{f} sudah ada; tidak ditimpa", f"the folder wwwroot/{f} already exists; it is not overwritten")
        try:
            os.rename(src, dst)
        except OSError as e:
            try:
                dst.rmdir()  # only the empty folder that was just created here; if another program has filled it, it stays
            except OSError:
                pass
            return e.strerror
        s = os.lstat(dst)
        self.st["folders"][f] = [s.st_dev, s.st_ino]
        plan.save_state(self.st)
        return None

    # ---- site steps. They return (status, notes): ok, skip, or todo (the user has to act)

    def dir(self, s):
        return APPS_DIR / s["folder"] / s["project"] if s["folder"] else None

    def do_files(self, s):
        if not s["folder"]:
            return "skip", [t("hanya alamat: aplikasinya tidak ada di folder situs backup ini", "address only: its application is not in this backup's site folders")]
        r = self.fresh.get(s["folder"])
        if r is None:
            if plan.ours(self.st, s["folder"]):
                return "ok", []
            raise Fail(t(f"folder {s['folder']} tidak ada di backup", f"the folder {s['folder']} is not in the backup"))
        if r["error"]:
            raise Fail(r["error"], t("Ganti nama atau pindahkan folder yang sudah ada, lalu jalankan lagi.", "Rename or move the existing folder, then run this again."))
        out = []
        if src := self.staged.pop(s["folder"], None):
            self.held.clear()
            err = self.place(s["folder"], src)
            if err:
                raise Fail(err)
            out += self.held.carry(s["project"], s["steps"], self.build)
        if r["skipped"]:
            out.append(t(f"{len(r['skipped'])} tautan ke luar folder situs tidak dibuat: ", f"{len(r['skipped'])} links leaving the site folder were not created: ") + ", ".join(r["skipped"][:5]))
        return "ok", out

    def env_text(self, s, data):
        """(new contents, names of the variables that changed) after adapting the old paths and the old domain suffix."""
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            return None, []
        new = self.paths.swap(text)
        if self.info["old_tld"] != tld():
            host = re.compile(rf"(?<![A-Za-z0-9-]){re.escape(s['name'])}\.{re.escape(self.info['old_tld'])}(?![A-Za-z0-9-]|\.[A-Za-z0-9])")
            new = host.sub(f"{s['name']}.{tld()}", new)
        a, b = plan.dotenv(text), plan.dotenv(new)
        return new, [k for k in b if a.get(k) != b[k]]

    def do_env(self, s):
        if not s["folder"]:
            return "skip", []
        base = f"{self.raw['prefix']}/wwwroot/{s['folder']}/"
        found = {n[len(base) :]: v for n, v in self.raw["secrets"].items() if n.startswith(base)}
        mine = [t(".env yang sekarang tetap dipakai", "the current .env stays in use")] if self.held and self.held.env else []
        if mine and not found:
            return "ok", mine
        if not found:
            if self.info["unlocked"] or not s["app"]:
                return "skip", []
            if (self.dir(s) / ".env").exists():
                return "ok", [t(".env dibuat sendiri, dibiarkan", ".env was created by you, left as is")]
            if self.info["secrets"]:
                return "todo", [
                    t(
                        "Berkas .env belum dipulihkan. Masukkan kunci backup lalu pulihkan lagi, atau buat sendiri .env-nya.",
                        "The .env file is not restored yet. Enter the backup key and restore again, or create .env yourself.",
                    )
                ]
            return "todo", [t("Backup ini tidak memuat .env. Buat sendiri .env-nya bila situs ini membutuhkannya.", "This backup has no .env files. Create .env yourself if this site needs one.")]
        top, out = (APPS_DIR / s["folder"]).resolve(), mine
        for rel, data in sorted(found.items()):
            p = APPS_DIR / s["folder"] / rel
            if not p.parent.is_dir() or not (str(p.parent.resolve()) + os.sep).startswith(str(top) + os.sep):
                out.append(t(f"{rel} dilewati: foldernya tidak ada", f"{rel} skipped: its folder does not exist"))
                continue
            new, changed = self.env_text(s, data)
            try:
                fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            except FileExistsError:
                continue
            with os.fdopen(fd, "wb") as w:
                w.write(data if new is None else new.encode())
            if changed:
                out.append(t(f"{rel}: disesuaikan dengan Mac ini: ", f"{rel}: adjusted to this Mac: ") + ", ".join(changed))
        return "ok", out

    def cred(self, eng, name, s):
        """The old user and password of the database: the credentials file of the project, then the .env or wp-config.php of its site."""
        f = self.raw["secrets"].get(f".config/macminiops/projects/{name}.{eng}.env")
        if f:
            v = plan.dotenv(f.decode("utf-8", "replace"))
            if v.get("DB_USERNAME") and v.get("DB_PASSWORD"):
                return dict(user=v["DB_USERNAME"], password=v["DB_PASSWORD"])
        if not s or not s["folder"]:
            return None
        env, wp = self.dir(s) / ".env", self.dir(s) / "wp-config.php"
        if env.is_file():
            ref = plan.db_of_env(plan.dotenv(env.read_text(errors="replace")))
            return ref if ref and ref["name"] == name else None
        if wp.is_file():
            v = dict(re.findall(r"""define\(\s*['"](DB_NAME|DB_USER|DB_PASSWORD)['"]\s*,\s*'([^'\\]*)'""", wp.read_text(errors="replace")))
            return dict(user=v.get("DB_USER"), password=v.get("DB_PASSWORD")) if v.get("DB_NAME") == name else None
        return None

    def cred_name(self, s):
        """The database name in the .env of a restored site."""
        env = self.dir(s) / ".env"
        ref = plan.db_of_env(plan.dotenv(env.read_text(errors="replace"))) if env.is_file() else None
        return ref["name"] if ref else ""

    def one_db(self, d, s=None):
        """Restore one database (or recognize one that was already restored here). Returns its record."""
        self.tried.add(d["id"])
        old = self.st["results"].get(f"db:{d['id']}", {})
        if old.get("status") == "ok" and plan.db_here(d):
            return []
        self.note("db", d["id"], status="run", step="db", error="", fix="", notes=[])
        try:
            if not plan.engine_up(d["engine"]):
                raise Fail(t(f"{d['label']} belum terpasang atau belum berjalan", f"{d['label']} is not installed or not running"), f"macpanel setup db {d['engine']}")
            r = restoredb.restore_one(self.folder / box.DUMPS[d["engine"]], d["engine"], d["name"], self.cred(d["engine"], d["name"], s))
        except (SetupError, OSError, SystemExit) as e:
            msg = reason(e) if not isinstance(e, SystemExit) else t("mesin database menolak perintah", "the database engine refused the command")
            self.note("db", d["id"], status="fail", error=msg, fix=getattr(e, "fix", ""))
            self.say(d["name"], t("GAGAL: ", "FAILED: ") + msg)
            raise Fail(msg, getattr(e, "fix", "")) from e
        out = [t(f"{r['tables']} tabel", f"{r['tables']} tables")]
        if r["changed"]:
            out.append(t(f"pengguna {r['user']} dibuat dengan kata sandi baru", f"user {r['user']} was created with a new password"))
        if r["events"]:
            out.append(t("jadwal di dalam database dimatikan: ", "schedules inside the database were turned off: ") + ", ".join(r["events"]))
        self.note("db", d["id"], status="ok", notes=out)
        self.say(d["name"], t("database pulih: ", "database restored: ") + "; ".join(out))
        return out

    def over_db(self, d):
        """Replace the contents of a database that is on this Mac. Its users, their passwords, and so every .env stay valid."""
        self.tried.add(d["id"])
        self.note("db", d["id"], status="run", step="db", error="", fix="", notes=[])
        try:
            r = self.held.database(d, self.folder / box.DUMPS[d["engine"]])
        except (SetupError, OSError, SystemExit) as e:
            if stopped(e):
                raise
            msg = reason(e) if not isinstance(e, SystemExit) else t("mesin database menolak perintah", "the database engine refused the command")
            self.note("db", d["id"], status="fail", error=msg)
            self.say(d["name"], t("GAGAL: ", "FAILED: ") + msg)
            raise Fail(msg) from e
        out = [t(f"{r['tables']} tabel", f"{r['tables']} tables"), t(f"isi sebelumnya disimpan di backup/db/{r['dump'].name}", f"the previous contents are kept in backup/db/{r['dump'].name}")]
        self.note("db", d["id"], status="ok", notes=out)
        self.say(d["name"], t("database diganti: ", "database replaced: ") + "; ".join(out))

    def do_db(self, s):
        mine = [d for d in self.info["databases"] if s["id"] in d["sites"]]
        if not mine:
            return (
                ("todo", [t(f"Database {s['db_missing']} yang disebut situs ini tidak ada di backup.", f"The database {s['db_missing']} used by this site is not in the backup.")])
                if s.get("db_missing")
                else ("skip", [])
            )
        out = []
        for d in mine:
            if d["id"] not in self.dbs and self.st["results"].get(f"db:{d['id']}", {}).get("status") != "ok":
                out.append(t(f"database {d['name']} tidak dipilih", f"database {d['name']} was not selected"))
                continue
            if d["id"] in self.over:
                self.over_db(d)
            else:
                self.one_db(d, s)
            if self.held and self.held.env:
                continue  # the .env that was here already points to it
            cred = plan.dotenv((PROJ / f"{d['name']}.{d['engine']}.env").read_text())
            if not s["folder"]:
                continue
            ref = self.cred_name(s)
            # .env points to only one database; another database that is paired with this site must not push it aside
            hit = None if len(mine) > 1 and ref and ref != d["name"] else point_config(self.dir(s), d["name"], cred["DB_USERNAME"], cred["DB_PASSWORD"])
            if hit and hit[1]:
                out.append(t(f"{hit[0]}: disesuaikan: ", f"{hit[0]}: updated: ") + ", ".join(hit[1]))
            elif not hit:
                out.append(
                    t(
                        f"kredensial database ada di ~/.config/macminiops/projects/{d['name']}.{d['engine']}.env",
                        f"the database credentials are in ~/.config/macminiops/projects/{d['name']}.{d['engine']}.env",
                    )
                )
        return "ok", out

    def command(self, s, argv, what, extra=None):
        self.say(s["name"], what)
        if run_limited(argv, cwd=str(self.dir(s)), env=dict(ENV, CI="1", GIT_TERMINAL_PROMPT="0", COMPOSER_NO_INTERACTION="1", **(extra or {}))):
            raise Fail(
                t(f"{what} gagal", f"{what} failed"),
                t(
                    "Baca pesannya di riwayat Pekerjaan, perbaiki, lalu pulihkan lagi. Langkah yang sudah selesai dilewati.",
                    "Read its message in the Jobs history, fix it, then restore again. Finished steps are skipped.",
                ),
            )

    def app(self, s, step):
        """The record of the app of this site. Its worker, which holds that, is put back later. A backup from before 1.13 has none, and then Go is built as it was."""
        d, p = self.dir(s), self.raw["tasks"].get(worker.label("worker", s["name"]))
        m = projects.record_in(self.paths.deep(p), s["name"]) if p else None
        if m or step != "go_build":
            return m and {**m, "dir": str(d)}
        return dict(name=s["name"], dir=str(d), port=0, kind="go", runtime=projects.runtime_version("go", ""), known=False)

    def deploy_step(self, s, step):
        what = {"composer_install": "composer install", "node_install": t("pemasangan paket Node", "installing Node packages"), "go_build": "go build"}.get(step, "build")
        if not deploy.run_step(step, self.dir(s), s["php"], run=run_limited, meta=self.app(s, step)):
            raise Fail(
                t(f"{what} gagal", f"{what} failed"),
                t(
                    "Baca pesannya di riwayat Pekerjaan, perbaiki, lalu pulihkan lagi. Langkah yang sudah selesai dilewati.",
                    "Read its message in the Jobs history, fix it, then restore again. Finished steps are skipped.",
                ),
            )

    def do_packages(self, s):
        want = [x for x in s["steps"] if x not in ("build", "go")]
        if not want:
            return "skip", []
        if not self.build:
            return "skip", [t("tidak dipilih; pasang lewat menu Deploy situs ini", "not selected; install them from this site's Deploy menu")]
        d, out = self.dir(s), []
        if "composer" in want:
            self.composer(s, d)
        if "composer_nolock" in want:
            out.append(t("composer.lock tidak ada: folder vendor dari backup dipakai apa adanya", "no composer.lock: the vendor folder from the backup is used as is"))
        if {"npm", "pnpm"} & set(want):
            self.deploy_step(s, "node_install")
        manual = "node_manual" in want and not (self.held and (d / "node_modules").is_dir())  # taken from the version that was here
        if manual:
            out.append(
                t("paket Node tidak dipasang otomatis: tidak ada package-lock.json atau pnpm-lock.yaml", "Node packages are not installed automatically: no package-lock.json or pnpm-lock.yaml")
            )
        if "uv" in want:
            self.command(s, [plan.UV, "sync", "--frozen"], "uv sync")
        if "pip" in want:
            if not (d / ".venv").exists():
                self.command(s, [MISE, "exec", "--", "python", "-m", "venv", ".venv"], "python -m venv")
            self.command(s, [str(d / ".venv/bin/python"), "-m", "pip", "install", "-r", "requirements.txt"], "pip install")
        return "todo" if manual else "ok", out

    def composer(self, s, d):
        """vendor from a backup lacks the dist folders of packages, so it is installed again from composer.lock. Failure = the original vendor is put back."""
        old = d / ".vendor-pulih"
        if (d / "vendor").is_dir() and not old.exists():
            os.rename(d / "vendor", old)
        try:
            self.deploy_step(s, "composer_install")
        except BaseException:
            if old.exists():
                shutil.rmtree(d / "vendor", ignore_errors=True)
                os.rename(old, d / "vendor")
            raise
        shutil.rmtree(old, ignore_errors=True)

    def do_build(self, s):
        want = [x for x in s["steps"] if x in ("build", "go")]
        if not want or not self.build:
            return "skip", [t("tidak dipilih", "not selected")] if want else []
        for x in want:
            self.deploy_step(s, "node_build" if x == "build" else "go_build")
        return "ok", []

    # ---- address (nginx)

    def conf_text(self, s, text):
        new = isolaterun.pointed(self.paths.swap(text), s["name"], own=False)  # the box of an isolated site is not in a backup
        return domain.rewrite(new, self.info["old_tld"], tld(), keep_old=False) if self.info["old_tld"] != tld() else new

    def policy_ok(self, s, text):
        """The same rules as the panel's configuration editor (sites.CheckConf). Subdomains of this site are taken out first: the rules do not know them."""
        host = f"{s['name']}.{tld()}"
        lean = re.sub(r"(server_name\s+)([^;]+)(;)", lambda m: m.group(1) + " ".join(x for x in m.group(2).split() if not x.endswith("." + host)) + m.group(3), text)
        try:
            r = subprocess.run([str(OPS / "panel/panel"), "check-conf", s["name"]], input=lean, capture_output=True, text=True, timeout=30, env=dict(ENV, MACPANEL_HOME=str(ROOT)))
        except (OSError, subprocess.TimeoutExpired):
            return t("program panel tidak bisa memeriksanya", "the panel program could not check it")
        why = (r.stderr or r.stdout).strip()
        if r.returncode:
            print("  " + why[:300], flush=True)
        if r.returncode == 1 and why.startswith("panel: ") and "perintah tidak dikenal" not in why:
            return t("memuat pengaturan yang tidak diizinkan panel", "it contains settings the panel does not allow")
        return t("program panel tidak bisa memeriksanya", "the panel program could not check it") if r.returncode else ""

    def restore_conf(self, s):
        """Install the stored configuration. Returns the reason when it cannot be used; nothing is left behind on failure."""
        text = waf.own_first(self.conf_text(s, self.raw["confs"][s["name"] + (".conf" if s["enabled"] else ".conf.disabled")] or ""))  # a backup from before 1.6
        why = self.policy_ok(s, text)
        if why:
            return why
        auth = None
        if s["auth"]:
            auth = OPS / "nginx/auth" / f"{s['name']}.htpasswd"
            if not self.raw["auth"].get(s["name"]):
                return t("berkas kata sandi situs ini tidak ada di backup", "this site's password file is not in the backup")
        pem, key = (domain.CERTS / f"{s['name']}.{tld()}{x}.pem" for x in ("", "-key"))
        made = [p for p in (pem, key) if not p.exists()]
        f = SITES / f"{s['name']}.conf{'' if s['enabled'] else '.disabled'}"
        with os.fdopen(os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644), "w") as w:
            w.write(text)
        try:
            if auth and not auth.exists():
                auth.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                with os.fdopen(os.open(auth, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as w:
                    w.write(self.raw["auth"][s["name"]])
                made.append(auth)
            if made and (pem in made or key in made):
                pem.parent.mkdir(mode=0o700, parents=True, exist_ok=True)  # new Mac: Homebrew does not create this folder
                domain.issue_cert(pem, key, domain.local_names(text, [tld()]))
            r = nginx_test()
            if r.returncode:
                raise Fail("nginx -t: " + next((ln for ln in (r.stderr + r.stdout).splitlines() if "[emerg]" in ln), "")[-200:])
        except (SetupError, domain.DomainError, OSError) as e:
            for p in [f, *made]:
                p.unlink(missing_ok=True)
            return reason(e)
        self.own_conf(s, f)
        if s["enabled"]:
            sh([str(plan.setup.PREFIX / "bin/nginx"), "-s", "reload"])
        else:
            waf.refresh()  # the page of a paused site
        return ""

    def own_conf(self, s, f):
        x = os.lstat(f)
        self.st["confs"][s["name"]] = dict(path=str(f), id=[x.st_ino, x.st_dev])
        plan.save_state(self.st)

    def lock_public(self, s):
        """Its public address asked for a password, so it does again. The site is closed to the internet after a restore; a failure is told and does not undo the rest."""
        asked, users = waf.asked_before(self.raw["guard"]), self.raw["auth"].get(s["name"])
        if s["name"] not in asked if asked is not None else not users:  # unreadable: a site with users counts as one that asked
            return []
        try:
            waf.lock_public(s["name"], users or "")
        except (waf.Problem, OSError) as e:
            return [
                t(
                    f"alamat publiknya dulu meminta kata sandi, tetapi itu tidak bisa dinyalakan lagi ({reason(e)}). Nyalakan di tab Publik sebelum situs ini dibuka ke internet",
                    f"its public address used to ask for a password, but that could not be turned on again ({reason(e)}). Turn it on in the Public tab before you open this site to the internet",
                )
            ]
        return [t("alamat publiknya meminta kata sandi, seperti di backup", "its public address asks for a password, as in the backup")]

    def forms(self, s):
        """What the owner chose for the forms of its public address, and what he allowed there. Without that a site only notes, so a failure does not undo the rest.
        The same for the addresses that are not checked while it is under attack. That mode itself does not come back: the site is closed after a restore."""
        out = []
        try:
            if waf.forms_before(self.raw["guard"], s["name"]):
                out.append(t("isi formulir di alamat publiknya diperiksa seperti di backup", "the forms of its public address are checked as in the backup"))
            if waf.free_before(self.raw["guard"], s["name"]):
                out.append(t("alamat yang dikecualikan dari pemeriksaan browser sama seperti di backup", "the addresses that are excluded from the browser check are those of the backup"))
        except OSError as e:
            out.append(
                t(
                    f"pilihan untuk isi formulirnya tidak bisa dikembalikan ({reason(e)}). Atur lagi di tab Publik",
                    f"what was chosen for its forms could not be restored ({reason(e)}). Set it again in the Public tab",
                )
            )
        return out

    def lists(self):
        """The lists of known bad addresses hold for all sites, so the first site that comes back brings them. What they hold is not in the backup."""
        try:
            if waflists.before(self.raw["guard"]):
                return [
                    t(
                        "daftar alamat jahat menyala lagi seperti di backup; panel mengunduh isinya sendiri",
                        "the lists of known bad addresses are on again as in the backup; the panel downloads them by itself",
                    )
                ]
        except OSError as e:
            return [
                t(
                    f"daftar alamat jahat tidak bisa dinyalakan lagi ({reason(e)}). Nyalakan di halaman WAF",
                    f"the lists of known bad addresses could not be turned on again ({reason(e)}). Turn them on on the WAF page",
                )
            ]
        return []

    def unboxed(self, s):
        if not nginxlinks.has(self.raw.get("confs", {}).get(s["name"] + (".conf" if s["enabled"] else ".conf.disabled")) or ""):
            return []
        return [t("situs ini dulu terisolasi. Isolasinya menyala lagi saat Anda membukanya ke internet", "this site was isolated. Its isolation comes back when you open it to the internet")]

    def do_domain(self, s):
        if s["kind"] == "folder":
            return "skip", [t("situs ini tidak punya alamat di backup; daftarkan di halaman Website", "this site has no address in the backup; add one on the Websites page")]
        if plan.our_site(self.st, s["name"]):
            return "ok", []
        if self.held and self.held.live and plan.site_exists(s["name"]):
            return "ok", [t("alamat dan pengaturannya tetap seperti sekarang", "its address and settings stay as they are")]
        if plan.site_exists(s["name"]):
            raise Fail(t(f"alamat {s['name']}.{tld()} sudah dipakai di Mac ini; tidak ditimpa", f"the address {s['name']}.{tld()} is already used on this Mac; it is not overwritten"))
        r = nginx_test()
        if r.returncode:
            raise Fail(
                t("konfigurasi nginx di Mac ini sudah rusak sebelum situs ini ditambahkan", "the nginx configuration on this Mac was already broken before this site was added"), "macpanel nginx test"
            )
        target = APPS_DIR / s["folder"] / s["root"] if s["kind"] != "proxy" else None
        if target and not target.is_dir():
            raise Fail(
                t(f"folder web {s['root'] or s['folder']} belum ada: biasanya hasil build", f"the web folder {s['root'] or s['folder']} does not exist: it is usually made by the build"),
                t("Pulihkan lagi dengan langkah paket dan build dicentang.", "Restore again with the packages and build step ticked."),
            )
        why = t("situs Apache didaftarkan ulang", "Apache sites are registered again") if s["kind"] == "apache" else self.restore_conf(s)
        if not why:
            return "ok", [*self.lock_public(s), *self.forms(s), *self.lists(), *self.unboxed(s)]
        if s["auth"]:
            raise Fail(
                t(
                    f"situs ini dilindungi kata sandi, tetapi pengaturannya tidak bisa dipakai ({why}). Tidak didaftarkan supaya tidak terbuka tanpa kata sandi",
                    f"this site is password protected, but its settings could not be used ({why}). It was not registered, so it is not left open without a password",
                ),
                t("Tambahkan situs ini di halaman Website, lalu pasang lagi kata sandinya.", "Add this site on the Websites page, then set its password again."),
            )
        argv = [str(OPS / "scripts/addsite.sh"), s["name"], str(s["port"] or target)]
        argv += (["--php", s["php"]] if s["php"] else []) + (["--apache"] if s["kind"] == "apache" else []) + (["--wildcard"] if s["wildcard"] else [])
        r = sh(argv, env=dict(ENV, MACPANEL_HOME=str(ROOT)))
        if r.returncode:
            raise Fail(t("alamat gagal didaftarkan: ", "the address could not be registered: ") + (r.stdout + r.stderr).strip()[-240:])
        f = SITES / f"{s['name']}.conf"
        if not s["enabled"]:
            f = f.rename(f"{f}.disabled")
            sh([str(plan.setup.PREFIX / "bin/nginx"), "-s", "reload"])
            waf.refresh()
        self.own_conf(s, f)
        return "ok", [t(f"memakai konfigurasi standar, bukan yang tersimpan: {why}", f"uses a standard configuration, not the saved one: {why}"), *self.lock_public(s), *self.forms(s), *self.lists()]

    def do_check(self, s):
        if s["kind"] == "folder":
            return "skip", []
        if not s["enabled"]:
            return "skip", [t("dijeda, seperti di Mac lama", "paused, as on the old Mac")]
        host, ca = f"{s['name']}.{tld()}", setup.caroot()
        trust = ["--cacert", str(ca)] if ca and ca.exists() else ["-k"]
        code = "000"
        for i in range(5):
            code = setup.http_code("--noproxy", "*", *trust, "--resolve", f"{host}:443:127.0.0.1", f"https://{host}/")
            if code not in ("000", "502"):
                break
            time.sleep(0.5 * (i + 1))
        self.st["results"][f"site:{s['id']}"]["http"] = code
        if s["kind"] == "proxy" and code in ("502", "504"):
            w = [k["name"] for k in self.info["tasks"] if k["kind"] == "worker" and k["folder"] and k["folder"] == s["folder"]]
            if w:
                return "todo", [
                    t(
                        f"Aplikasinya belum berjalan. Nyalakan worker {', '.join(w)} di halaman Worker dan cron.",
                        f"The application is not running yet. Turn on the worker {', '.join(w)} on the Workers and cron page.",
                    )
                ]
            return "todo", [t(f"Tidak ada aplikasi yang menjawab di port {s['port']}. Jalankan aplikasinya.", f"No application answers on port {s['port']}. Start the application.")]
        if code == "000":
            raise Fail(t("nginx tidak menjawab", "nginx does not answer"), "brew services start nginx")
        if code[0] == "5":
            raise Fail(
                t(f"situs menjawab galat {code}", f"the site answers with error {code}"),
                t("Buka log situs ini, atau periksa .env dan databasenya.", "Open this site's log, or check its .env and database."),
            )
        if code == "404":
            return "todo", [t("Situs menjawab 404 di halaman depan. Periksa apakah memang begitu.", "The site answers 404 on its front page. Check whether that is expected.")]
        return "ok", [t(f"situs menjawab ({code})", f"the site answers ({code})")]

    def one_site(self, s):
        over = s["id"] in self.over
        if not over and not any(d["id"] in self.over and d["id"] in self.dbs and s["id"] in d["sites"] for d in self.info["databases"]):
            return self.steps(s)
        self.held = ro.Over(s["name"], s["folder"] if over else "", [s["folder"]] if s["folder"] else [], self.info["name"])
        if over:
            self.st["results"].pop(f"site:{s['id']}", None)  # a replacement always starts from the first step
        try:
            with deploy.only_one(s["name"]):  # a deploy writes to the same folder
                self.held.begin()
                end = self.steps(s)
                if end == "fail" and over:
                    self.took_back(s)
                else:
                    self.after(s)
                    self.held.finish()
        except BaseException as e:
            if not self.st["results"].get(f"site:{s['id']}"):
                self.note("site", s["id"])
            self.took_back(s, why_of(e))
            if stopped(e) or not isinstance(e, (Exception, SystemExit)):
                raise
            end = "fail"
        finally:
            self.held = None
        return end

    def after(self, s):
        """Workers and cron jobs on again; what does not start is something for the user to look at."""
        for n in self.held.resume():
            r = self.st["results"][f"site:{s['id']}"]
            r["steps"]["task"] = "todo"
            self.note("site", s["id"], status="todo" if r["status"] == "ok" else r["status"], notes=[*r["notes"], dict(step="task", text=n)])

    def took_back(self, s, why=""):
        """Everything of this site as it was. The result says so, for the site and for its databases."""
        new = [e["id"] for e in self.held.rec["dbs"] if e["new"]]
        bad = self.held.back()
        r = self.st["results"][f"site:{s['id']}"]
        end = "; ".join(bad) if bad else t("Versi sebelumnya sudah dipasang lagi.", "The previous version is back in place.")
        self.note(
            "site",
            s["id"],
            status="fail",
            error=f"{(why or r['error']).rstrip('.')}. {end}",
            fix=t("Baca pesannya di riwayat Pekerjaan, perbaiki, lalu ulangi.", "Read its message in the Jobs history, fix it, then try again."),
        )
        for i in new:
            self.note("db", i, status="fail", error=t("dibatalkan bersama situsnya", "undone together with its site"), notes=[])
        self.say(s["name"], end)

    def alone(self, d):
        """A database that is replaced without its site."""
        near = [s["folder"] for s in self.info["sites"] if s["id"] in d["sites"] and s["folder"]]
        self.held = ro.Over(d["name"], "", near, self.info["name"])
        try:
            self.held.begin()
            self.over_db(d)
            for n in self.held.resume():
                self.note("db", d["id"], status="todo", notes=[*self.st["results"][f"db:{d['id']}"]["notes"], n])
            self.held.finish()
        except BaseException as e:
            bad = self.held.back()
            r = self.note("db", d["id"], status="fail")
            self.note("db", d["id"], error="; ".join([r["error"] or why_of(e), *bad]))
            if stopped(e) or not isinstance(e, (Exception, SystemExit)):
                raise
            raise Fail(r["error"]) from e
        finally:
            self.held = None

    def steps(self, s):
        r = self.note("site", s["id"], status="run", error="", fix="")
        r["steps"] = {k: v for k, v in r["steps"].items() if v == "ok" and k != "check"}
        r["notes"] = [n for n in r["notes"] if n["step"] in r["steps"]]
        # The key or credentials may only be there since this run, so .env and the database pairs are always checked again (both are safe to repeat).
        for step in STEPS:
            if r["steps"].get(step) == "ok" and step not in ("files", "env", "db", "domain"):
                continue
            self.note("site", s["id"], step=step)
            late = step == "check" and s["id"] in self.over
            if step == "check" and self.held:
                self.after(s)  # an application behind a worker only answers when that worker runs
            try:
                status, notes = getattr(self, "do_" + step)(s)
            except (Exception, SystemExit) as e:  # noqa: BLE001 - whatever fails in one site must not stop the others
                if stopped(e):
                    raise
                msg = reason(e) or type(e).__name__
                if isinstance(e, SystemExit):
                    msg = t("perintah ditolak; pesannya ada di riwayat Pekerjaan", "the command was refused; its message is in the Jobs history")
                if late:  # everything is in place; whether this version is the right one is up to the user, who can swap back
                    status, notes = (
                        "todo",
                        [msg + ". " + t("Buka log situs ini, atau kembalikan versi sebelumnya dari halaman ini.", "Open this site's log, or put the previous version back from this page.")],
                    )
                    r["steps"][step] = status
                    r["notes"] += [dict(step=step, text=n) for n in notes]
                    self.say(s["name"], notes[0])
                    continue
                r["steps"][step] = "fail"
                self.note("site", s["id"], status="fail", error=msg, fix=getattr(e, "fix", ""))
                self.say(s["name"], t(f"GAGAL di {step_name(step)}: {msg}", f"FAILED at {step_name(step)}: {msg}"))
                return "fail"
            kept = {(n["step"], n["text"]) for n in r["notes"]}
            r["steps"][step] = status
            r["notes"] += [dict(step=step, text=n) for n in notes if (step, n) not in kept]
            self.say(s["name"], f"{step_name(step)}: {status}" + (f" ({'; '.join(notes)})" if notes else ""))
        end = "todo" if "todo" in r["steps"].values() else "ok"
        self.note("site", s["id"], status=end)
        return end

    # ---- workers and cron

    def safe_plist(self, k, p):
        """A new definition from the stored one: only known keys, paths adapted, logs always in the folder of this Mac."""
        d = self.paths.deep(p)
        work = str(d.get("WorkingDirectory", ""))
        if os.path.normpath(work) != work or not (work + "/").startswith(f"{APPS_DIR}/"):
            raise Fail(t("berjalan di luar folder situs", "it runs outside the site folders"))
        env = d.get("EnvironmentVariables")
        env = {a: b for a, b in (env if isinstance(env, dict) else {}).items() if isinstance(b, str) and re.fullmatch(r"[A-Z][A-Z0-9_]{0,40}", a) and not a.startswith(("DYLD_", "LD_"))}
        log = str(worker.LOGS / f"{k['name']}.log")
        out = {x: d[x] for x in PLIST_KEYS if x in d}
        out.update(Label=k["id"], WorkingDirectory=work, EnvironmentVariables={**env, "HOME": str(plan.HOME)}, StandardOutPath=log, StandardErrorPath=log)
        if d.get("LabType") == "shell":
            script = worker.SCRIPTS / f"{k['name']}.sh"
            text = self.raw["scripts"].get(k["name"]) or p.get("_script_text")
            out.update(LabScript=str(script), ProgramArguments=["/bin/zsh", str(script)], _script_text=self.paths.swap(text))
        changed = sorted(x for x in ("ProgramArguments", "WorkingDirectory", "EnvironmentVariables") if p.get(x) != d.get(x))
        return out, changed

    def one_task(self, k):
        self.note("task", k["id"], status="run", step="task", error="", fix="", notes=[])
        try:
            why = plan.task_block(k)
            if why:
                raise Fail(why)
            p, changed = self.safe_plist(k, self.raw["tasks"][k["id"]])
            worker.save_disabled(k["kind"], k["name"], p)
        except (SetupError, OSError) as e:
            self.note("task", k["id"], status="fail", error=reason(e), fix=getattr(e, "fix", ""))
            self.say(k["name"], t("GAGAL: ", "FAILED: ") + reason(e))
            return "fail"
        out = [t("tersimpan mati", "saved, turned off")]
        if changed:
            out.append(t("jalur disesuaikan dengan Mac ini", "paths adjusted to this Mac"))
        self.note("task", k["id"], status="ok", notes=out)
        self.say(k["name"], "; ".join(out))
        return "ok"

    # ---- everything

    def run(self):
        try:
            return self.everything()
        finally:
            if self.staging:
                shutil.rmtree(self.staging, ignore_errors=True)

    def everything(self):
        res = []
        self.extract()
        for s in self.sites:
            res.append(self.one_site(s))
        for d in self.info["databases"]:
            if d["id"] in self.dbs and d["id"] not in self.tried:
                if d["id"] in self.over and any(s["id"] in d["sites"] and self.st["results"][f"site:{s['id']}"]["status"] == "fail" for s in self.sites):
                    self.note("db", d["id"], status="fail", error=t("tidak diganti, karena situsnya gagal dipulihkan", "not replaced, because its site could not be restored"), fix="", notes=[])
                    res.append("fail")
                    continue
                try:
                    self.alone(d) if d["id"] in self.over else self.one_db(d)
                    res.append("ok")
                except Fail:
                    res.append("fail")
        res += [self.one_task(k) for k in self.tasks]
        return res


# ---------------------------------------------------------------- commands


def backup_folder(a):
    if a.loc:
        return plan.by_location(a.loc, a.backup)
    return box.find_backup(a.backup)


def read_key(a):
    import sys

    return sys.stdin.read(50_000) if a.key_stdin else None


def check_backup(a):
    """Check the integrity and the contents of a backup, then store its summary (no secrets) for display."""
    folder, key = backup_folder(a), read_key(a)
    hold = plan.lock()
    try:
        print(t(f"Memeriksa {folder.name}", f"Checking {folder.name}"), flush=True)
        info, _ = plan.read(folder, key)
        st = plan.load_state(info["id"])
        plan.save_state(dict(st, info=keep_pairs(st, info)))
    finally:
        hold.close()
    n = lambda k: len(info[k])
    print(
        t(f"OK: utuh. {n('sites')} situs, {n('databases')} database, {n('tasks')} worker dan cron", f"OK: intact. {n('sites')} sites, {n('databases')} databases, {n('tasks')} workers and cron jobs")
    )
    return 0


def keep_pairs(st, info):
    """The site-database pairs chosen by the user survive when the backup is checked again."""
    for d in info["databases"]:
        pick = st.get("pairs", {}).get(d["id"])
        if pick and d["how"] == "unknown" and any(s["id"] == pick for s in info["sites"]):
            d.update(sites=[pick], how="chosen")
    return info


def tame(v):
    """The panel masks 'password: ...' up to the next space, also the closing quote of the JSON. The separator is dropped so that the JSON stays intact."""
    if isinstance(v, str):
        return re.sub(r"(?i)(pass(?:word)?|token|secret|key)\s*[=:]\s*", r"\1 ", v)
    if isinstance(v, list):
        return [tame(x) for x in v]
    return {k: tame(x) for k, x in v.items()} if isinstance(v, dict) else v


def show(a):
    folder = backup_folder(a)
    box.sums(folder)
    st = plan.load_state(box.backup_id(folder))
    print(json.dumps(tame(plan.overlay(st)) if st else dict(unchecked=True, name=folder.name, running=plan.running())))
    return 0


def choose(rows, arg, what, over=()):
    """The selected items: 'all' = everything that is not here yet. Names that are unknown or cannot be restored are refused before anything changes, and so is
    what is already on this Mac, unless it is named in `over`."""
    if arg == "all":
        return [r for r in rows if not r["blocked"] and not r["done"] and not r.get("exists")]
    by, out = {r["id"]: r for r in rows}, []
    for i in [x for x in (arg or "").split(",") if x]:
        r = by.get(i)
        if not r:
            raise SetupError(t(f"{what} {i!r} tidak ada di backup ini", f"{what} {i!r} is not in this backup"))
        if r["blocked"]:
            raise SetupError(f"{i}: {r['blocked']}")
        if r.get("exists") and not r["done"] and i not in over:
            raise SetupError(f"{i}: " + t(f"sudah ada di Mac ini. Untuk menggantinya: --replace {i}", f"already on this Mac. To replace it: --replace {i}"))
        if (not r["done"] or (r.get("exists") and i in over)) and r not in out:
            out.append(r)
    return out


def print_apply(o, sites, dbs, tasks, build, over=()):
    print(t("Yang akan dipulihkan:", "Would restore:"))
    for s in sites:
        print(f"  {t('situs', 'site'):10}{s['name']}" + (f" ({', '.join(s['steps'])})" if s["steps"] and build else ""))
    for d in dbs:
        print(f"  {'database':10}{d['label']} {d['name']} -> {', '.join(d['sites']) or t('tidak diketahui untuk situs mana', 'unknown which site uses it')}")
    for k in tasks:
        print(f"  {k['kind']:10}{k['name']} ({t('dalam keadaan mati', 'turned off')}): {k['cmd']}")
    if over:
        print("  " + t(f"DIGANTI, versi sekarang disimpan dulu: {', '.join(over)}", f"REPLACED, the current version is kept first: {', '.join(over)}"))
    if build and any(s["steps"] for s in sites):
        print(
            t(
                "Memasang paket dan build menjalankan kode proyek dari backup ini. --no-build untuk melewatinya.",
                "Installing packages and building runs project code from this backup. Use --no-build to skip it.",
            )
        )
    for kind in ("sites", "databases", "tasks"):
        for r in o[kind]:
            if r["blocked"]:
                print(f"  - {t('tidak bisa', 'not possible')}: {r['name']}: {r['blocked']}")
    for m in o["missing"]:
        print("  - " + m)
    print(t("Tidak termasuk: login Tailscale, DNS, kode 2FA, kepercayaan sertifikat, volume Docker.", "Not included: Tailscale login, DNS, 2FA codes, certificate trust, Docker volumes."))


def apply_backup(a):
    folder = backup_folder(a)
    key = read_key(a)
    hold = plan.lock()
    try:
        info, raw = plan.read(folder, key)
        st = plan.load_state(info["id"])
        st["info"] = keep_pairs(st, info)
        for pair in a.pair or []:
            db, _, site = pair.partition("=")
            d = next((d for d in info["databases"] if d["id"] == db), None)
            if not d or (site and all(s["id"] != site for s in info["sites"])):
                raise SetupError(t(f"pasangan tidak dikenal: {pair}", f"unknown pair: {pair}"))
            if d["how"] in ("env", "wp"):
                continue  # already certain from the configuration of its site
            d.update(sites=[site] if site else [], how="chosen")
            st.setdefault("pairs", {})[db] = site
        o = plan.overlay(dict(st, results=st.get("results", {})))
        over = [x for x in (a.replace or "").split(",") if x]
        sites = choose(o["sites"], a.sites, t("situs", "site"), over)
        dbs = choose(o["databases"], a.dbs, "database", over)
        over = [r["id"] for r in (*sites, *dbs) if r["exists"] and r["id"] in over]
        tasks = choose(o["tasks"], a.tasks, "worker/cron")
        build = not a.no_build
        if not (sites or dbs or tasks):
            named = {x for x in f"{a.sites},{a.dbs}".split(",") if x}
            again = ",".join(r["id"] for r in (*o["sites"], *o["databases"]) if r["id"] in named and r["exists"])
            print(
                t("Tidak ada yang perlu dipulihkan.", "Nothing to restore.")
                + (t(f" Untuk mengganti yang sudah ada: --replace {again}", f" To replace what is already here: --replace {again}") if again else "")
            )
            return 0
        if not a.yes:
            print_apply(o, sites, dbs, tasks, build, over)
            print(t("Belum ada yang diubah. Tambahkan --yes.", "Nothing was changed. Add --yes."))
            return 0
        lack = [(s, n) for s in sites for n in s["needs"] if build and not n["ok"]]
        if lack:
            raise SetupError("; ".join(t(f"{s['name']} butuh {n['what']}: {n['fix']}", f"{s['name']} needs {n['what']}: {n['fix']}") for s, n in lack[:4]))
        want, free = plan.space_needed(info, {s["folder"] for s in sites if s["folder"] and (s["id"] in over or not plan.ours(st, s["folder"]))}, {d["id"] for d in dbs}), plan.free_space()
        if want > free:
            raise SetupError(t(f"ruang disk kurang: butuh sekitar {want >> 20} MB, tersisa {free >> 20} MB", f"not enough disk space: about {want >> 20} MB needed, {free >> 20} MB free"))
        for old in APPS_DIR.glob(".pulih-*"):  # leftovers of any interrupted restore: only one can run at a time, and its lock is held here
            if re.fullmatch(r"\.pulih-[0-9a-f]{16}-\d+", old.name):
                shutil.rmtree(old, ignore_errors=True)
        st["run"] = dict(at=int(time.time()), sites=[s["id"] for s in sites], dbs=[d["id"] for d in dbs], tasks=[k["id"] for k in tasks], ended=0)
        for kind, rows in (("site", sites), ("db", dbs), ("task", tasks)):
            for r in rows:
                was = st.setdefault("results", {}).get(f"{kind}:{r['id']}")
                if was and was["status"] in ("run", "wait"):
                    was["status"] = "fail"  # the previous run was interrupted; the steps that finished are still remembered
        plan.save_state(st)
        with stoppable():  # a stopped job puts back what it was replacing
            res = Restore(folder, st["info"], raw, st, sites, {d["id"] for d in dbs}, tasks, build, over).run()
        st["run"]["ended"] = int(time.time())
        plan.save_state(st)
    finally:
        hold.close()
    bad = res.count("fail")
    print(t(f"Selesai: {len(res) - bad} berhasil, {bad} gagal.", f"Finished: {len(res) - bad} succeeded, {bad} failed."))
    if tasks:
        print(
            t(
                "Worker dan cron dalam keadaan mati. Nyalakan di halaman Worker dan cron setelah memeriksa situsnya.",
                "Workers and cron jobs are turned off. Turn them on from the Workers and cron page after checking the sites.",
            )
        )
    return 0 if not bad else 1 if bad == len(res) else 3


def list_backups(a):
    print(json.dumps(tame(dict(plan.listing(), kept=ro.kept()))))
    return 0
