"""macpanel restore apply --replace, undo, forget: put the version from a backup in place of a site or database that is on this Mac, and back again.

The rules kept here:
  - The version that is here now is always kept: its folder moves to backup/replaced, its database is dumped to backup/db. A record says what belongs together,
    and it is written before anything changes, so a run that dies halfway can still be taken back.
  - A failure before the site is complete puts everything back. After that, `macpanel restore undo` swaps the two versions, as often as needed.
  - Workers and cron jobs of the site are paused while its files and data change. Only those that were on are turned on again.
"""

import json
import os
import re
import shutil
import time
from pathlib import Path

from labcli import db, restoredb, sitesrc, worker
from labcli import restoreplan as plan
from labcli.core import du_kb, sh
from labcli.setup import SetupError, reason, t
from labcli.undo import stoppable, uninterrupted

ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}\.\d{8}-\d{6}\Z")
LEFT_OUT = ("node_modules", ".venv", "dist", ".next")  # not in a backup, see backup.sh
NO_ENTRY = {"node_modules", ".venv", ".git"}
BUILD_SCRIPT = re.compile(r'"build"\s*:')


# ---------------------------------------------------------------- records


def _dir():
    return plan.STATE / "replaced"


def shelf(rid):
    return sitesrc.REPLACED / rid


def new_id(name):
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40].strip("-") or "situs"
    at = int(time.time())
    while True:
        rid = slug + time.strftime(".%Y%m%d-%H%M%S", time.localtime(at))
        if not (_dir() / f"{rid}.json").exists() and not shelf(rid).exists():
            return rid
        at += 1


def save(rec):
    _dir().mkdir(parents=True, exist_ok=True)
    _dir().chmod(0o700)
    f = _dir() / f"{rec['id']}.json"
    tmp = f.with_suffix(".tmp")
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as w:
        json.dump(rec, w)
    os.replace(tmp, f)


def load(rid):
    try:
        if ID_RE.match(rid or ""):
            return json.loads((_dir() / f"{rid}.json").read_text())
    except (OSError, ValueError):
        pass
    raise SetupError(t("versi yang disimpan itu tidak ada", "that kept version does not exist"))


def kept():
    """The kept versions for the panel, newest first."""
    out, live = [], plan.running()
    for f in _dir().glob("*.json") if _dir().is_dir() else []:
        try:
            r = load(f.stem)
        except SetupError:
            continue
        if r["state"] == "running" and live:
            continue  # the one being made right now
        d = shelf(r["id"])
        out.append(
            dict(
                id=r["id"],
                name=r["name"],
                at=r["at"],
                what=r["what"],
                backup=r["backup"],
                stopped=r["state"] == "running",
                kb=(du_kb(d, timeout=5) or 0) if d.is_dir() else 0,
                folder=d.is_dir(),
                dbs=[dict(name=x["name"], label=x["label"], ok=Path(x["dump"]).is_file()) for x in r["dbs"]],
            )
        )
    return sorted(out, key=lambda r: (r["at"], r["id"]), reverse=True)


# ---------------------------------------------------------------- workers and cron jobs


def tasks_in(folders):
    dirs = [(plan.APPS_DIR / f).resolve() for f in folders]
    return [[kind, n] for kind in ("worker", "job") for n, wd, _ in worker.folders(kind, stored=False) if any(wd == d or d in wd.parents for d in dirs)]


def resume(tasks):
    """Turn the paused ones on again. Returns the names that did not start; those stay saved, switched off."""
    bad = []
    for kind, n in tasks:
        if n in worker.disabled_names(kind):
            try:
                worker.enable(kind, n)
            except (SystemExit, OSError):
                bad.append(n)
    return bad


def not_on(names):
    return t(f"Belum menyala lagi: {', '.join(names)}. Nyalakan di halaman Worker dan cron.", f"Not on again yet: {', '.join(names)}. Turn them on from the Workers and cron page.")


# ---------------------------------------------------------------- what a backup leaves out


def carry(old, new, steps, build):
    """Things a backup leaves out on purpose come from the version that was here: every .env, and the packages and build output that no step makes again.
    Returns (.env files, folders), relative."""
    made, skip = set(), NO_ENTRY | ({"vendor"} if build and "composer" in steps else set())
    if build:
        made |= {"node_modules"} if {"npm", "pnpm"} & set(steps) else set()
        made |= {".venv"} if {"pip", "uv"} & set(steps) else set()
        made |= {"dist", ".next"} if "build" in steps else set()
    envs, dirs_ = [], []
    for top, dirs, files in os.walk(old):
        rel = Path(os.path.relpath(top, old))
        to = new / rel
        if not to.is_dir():
            dirs[:] = []
            continue
        for n in dirs:
            if n in LEFT_OUT and n not in made and not os.path.lexists(to / n) and not Path(top, n).is_symlink() and (n not in ("dist", ".next") or _built(Path(top))):
                r = sh(["/bin/cp", "-c", "-R", "-p", str(Path(top, n)), str(to / n)])  # -c: a clone on APFS, at once and without using space
                if r.returncode:
                    raise SetupError(t(f"{n} gagal disalin: ", f"{n} could not be copied: ") + (r.stderr or "").strip()[-200:])
                dirs_.append(str(rel / n))
        dirs[:] = [n for n in dirs if n not in skip]
        for n in files if "vendor" not in rel.parts else ():  # those are not the user's (same as backup.sh)
            if (n == ".env" or n.startswith(".env.")) and n != ".env.example" and not os.path.lexists(to / n):
                shutil.copy2(Path(top, n), to / n, follow_symlinks=False)
                envs.append(str(rel / n))
    return envs, dirs_


def _built(d):
    try:
        return bool(BUILD_SCRIPT.search((d / "package.json").read_text(errors="replace")))
    except OSError:
        return False


# ---------------------------------------------------------------- one replacement


class Over:
    """What is taken out of the way for one site or one database, and how it comes back."""

    def __init__(self, name, folder, near, backup):
        """folder: the site folder that will be replaced ("" = only data). near: the folders whose workers and cron jobs must hold still."""
        self.rec = dict(id=new_id(name), name=name, folder=folder, dirs=near, dbs=[], tasks=[], backup=backup, what="before", state="running", at=int(time.time()))
        self.live, self.shelf = plan.APPS_DIR / folder if folder else None, shelf(self.rec["id"])
        self.env = False  # the .env that was here is in use again
        self.cleared = False

    def begin(self):
        self.rec["tasks"] = tasks_in(self.rec["dirs"])
        save(self.rec)
        for kind, n in self.rec["tasks"]:
            worker.disable(kind, n)

    def clear(self):
        """Move the folder that is here now out of the way."""
        if os.path.lexists(self.live):
            self.shelf.parent.mkdir(parents=True, exist_ok=True)
            self.shelf.parent.chmod(0o700)
            sitesrc.move(self.live, self.shelf)
        self.cleared = True

    def carry(self, project, steps, build):
        if not self.shelf.is_dir():
            return []
        envs, dirs = carry(self.shelf, self.live, steps, build)
        self.env = os.path.join(project, ".env") in {os.path.normpath(e) for e in envs}
        return [t("dari versi sekarang, karena tidak ada di backup: ", "taken from the current version, since a backup leaves them out: ") + ", ".join(dirs)] if dirs else []

    def database(self, d, path):
        e = dict(id=d["id"], engine=d["engine"], name=d["name"], label=d["label"], dump="", new=False)

        def note(dump):
            e["dump"] = str(dump)
            self.rec["dbs"].append(e)
            save(self.rec)

        want = restoredb.precheck(path, d["engine"], d["name"])
        r = restoredb.replace_one(d["engine"], d["name"], lambda: restoredb.lines_of(path, d["engine"], d["name"], hold_events=False), want, note)
        e["new"] = True
        save(self.rec)
        return r

    def resume(self):
        tasks, self.rec["tasks"] = self.rec["tasks"], []
        bad = resume(tasks)
        save(self.rec)
        return [not_on(bad)] if bad else []

    def back(self):
        """Everything as it was before. Returns the problems; empty = nothing of this run is left."""
        with uninterrupted():
            return self._back()

    def _back(self):
        bad = []
        for e in self.rec["dbs"]:
            if e["new"] and (err := restoredb.put_back(e["engine"], e["name"], e["dump"])):
                bad.append(err)
        try:
            if self.live and (self.cleared or self.shelf.is_dir()):
                if self.live.is_dir():
                    shutil.rmtree(self.live)  # only what this run put there
                if self.shelf.is_dir():
                    sitesrc.move(self.shelf, self.live)
        except (OSError, SystemExit) as e:
            bad.append(
                t(f"folder sebelumnya masih ada di {sitesrc.short(self.shelf)}", f"the previous folder is still in {sitesrc.short(self.shelf)}")
                + f" ({reason(e) if isinstance(e, OSError) else e.code})"
            )
        off = resume(self.rec["tasks"])
        if bad:
            save(self.rec)  # stays listed as interrupted, so that `undo` can try again
        else:
            self.forget()
        return bad + ([not_on(off)] if off else [])

    def finish(self):
        self.rec.update(state="kept", at=int(time.time()))
        self.rec["dbs"] = [e for e in self.rec["dbs"] if e["new"]]
        if self.rec["dbs"] or self.shelf.is_dir():
            save(self.rec)
        else:
            self.forget()  # nothing was in the way, e.g. the folder had been deleted

    def forget(self):
        (_dir() / f"{self.rec['id']}.json").unlink(missing_ok=True)


# ---------------------------------------------------------------- macpanel restore undo | forget


def settle(live, box):
    """Finish or take back a swap that was cut off between its moves."""
    mid = box.with_name(box.name + ".tukar")
    if mid.is_dir():
        if not os.path.lexists(live):
            sitesrc.move(mid, live)
        elif not box.exists():
            os.rename(mid, box)
    return mid


def swap(live, box):
    mid = settle(live, box)
    if not os.path.lexists(live):
        return sitesrc.move(box, live)
    sitesrc.move(live, mid)
    try:
        sitesrc.move(box, live)
    except BaseException:
        sitesrc.move(mid, live)
        raise
    return os.rename(mid, box)


def undo(a):
    """Swap a kept version with the one in use. The other one is kept in its place, so this can be repeated."""
    rec = load(a.id)
    live, box = plan.APPS_DIR / rec["folder"] if rec["folder"] else None, shelf(rec["id"])
    hold = plan.lock()
    try:
        if live:
            settle(live, box)
        files = bool(live) and box.is_dir()
        gone = [e["name"] for e in rec["dbs"] if not Path(e["dump"]).is_file()]
        if gone:
            raise SetupError(t(f"dump {', '.join(gone)} sudah dihapus dari backup/db; tidak ada yang diubah", f"the dump of {', '.join(gone)} was deleted from backup/db; nothing was changed"))
        if not files and not rec["dbs"] and not rec["tasks"]:
            raise SetupError(t("versi yang disimpan itu sudah dihapus", "that kept version was already deleted"))
        for e in rec["dbs"]:
            db.scan_dump(Path(e["dump"]), e["engine"])
        with stoppable():
            now = tasks_in(rec["dirs"])
            rec["tasks"] = [x for x in rec["tasks"] if x not in now] + now
            save(rec)
            done = []
            try:
                for kind, n in now:
                    worker.disable(kind, n)
                for e in rec["dbs"]:
                    r = restoredb.replace_one(e["engine"], e["name"], lambda e=e: db.clean_lines(e["dump"], e["engine"]), 0)
                    done.append(dict(e, dump=str(r["dump"]), new=True))
                if files:
                    swap(live, box)
            except BaseException:
                with uninterrupted():
                    for e in done:
                        if err := restoredb.put_back(e["engine"], e["name"], e["dump"]):
                            print(err, flush=True)
                raise
            finally:
                off = resume(rec["tasks"])
        rec.update(dbs=done, tasks=[], what="backup" if rec["what"] == "before" else "before", state="kept", at=int(time.time()))
        if rec["dbs"] or box.is_dir():
            save(rec)
        else:
            (_dir() / f"{rec['id']}.json").unlink(missing_ok=True)
    finally:
        hold.close()
    print(t(f"OK: {rec['name']} dikembalikan. Versi yang tadi dipakai sekarang disimpan", f"OK: {rec['name']} was put back. The version that was in use is now kept"))
    if off:
        print(not_on(off))
    return 0


def forget(a):
    """Delete a kept version. Database dumps stay in backup/db, where they are listed and cleaned up like any other."""
    rec = load(a.id)
    hold = plan.lock()
    try:
        box = shelf(rec["id"])
        for d in (box, box.with_name(box.name + ".tukar")):
            if d.is_dir():
                shutil.rmtree(d)
        (_dir() / f"{rec['id']}.json").unlink(missing_ok=True)
    finally:
        hold.close()
    print(t(f"OK: versi {rec['name']} yang disimpan sudah dihapus", f"OK: the kept version of {rec['name']} was deleted"))
    return 0
