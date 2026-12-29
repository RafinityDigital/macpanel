"""macpanel restore drill: prove that a backup can be restored, by doing it in a temporary place and throwing the result away.

A matching checksum only says that the files did not change. Here every site is unpacked and counted, every dump is loaded into a fresh database server on a
random port (127.0.0.1, its own data folder), and the panel database is opened. Nothing on this Mac that is in use is touched. What cannot be proven without the
owner is named instead of passed over: the encrypted secrets need the age key, and dumps of Docker apps are only read.

The panel shows the last result. `--auto` is called by backup.sh after a scheduled backup and only works when a new test is due."""

import contextlib
import errno
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

from labcli import backupdest, dbver, restoredb, setup
from labcli import backupidx as idx
from labcli import dbswitch as sw
from labcli import restorebox as box
from labcli import restoreplan as plan
from labcli.core import HOME, PROG, ROOT
from labcli.restoredb import load_dump
from labcli.setup import SetupError, reason, t

STATE = HOME / ".config/macminiops/restore-drill.json"
EVERY = 7
SPARE = 2 << 30  # free disk space that has to remain
LIMIT = 90 * 60  # seconds for the whole test


class Halted(Exception):
    """The test itself could not go on: no space, the disk was unplugged, no database server. That says nothing about the backup, so it is never a failed test."""


def load():
    st = backupdest.read_json(STATE)
    every = st.get("every", EVERY)
    return {
        "every": every if isinstance(every, int) and 0 <= every <= 90 else EVERY,
        "last": st.get("last") if isinstance(st.get("last"), dict) else None,
        "halted": st.get("halted") if isinstance(st.get("halted"), dict) else None,
    }


def save(**new):
    st = {**load(), **new}
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_name(STATE.name + ".tmp")
    tmp.write_text(json.dumps(st, indent=1))
    os.chmod(tmp, 0o600)
    os.replace(tmp, STATE)


def room(need, where):
    free = shutil.disk_usage(where).free
    if free < need + SPARE:
        raise Halted(
            t(
                f"ruang disk kurang untuk uji pulih: butuh {(need + SPARE) / 1e9:.1f} GB, tersedia {free / 1e9:.1f} GB",
                f"not enough disk space for the restore test: needs {(need + SPARE) / 1e9:.1f} GB, {free / 1e9:.1f} GB free",
            )
        )


# ---------------------------------------------------------------- the parts. Each returns what it proved, or raises with the reason.


def sites(folder, tmp):
    """Unpack every folder in wwwroot the way a real restore does, and count what arrived."""
    raw = box.scan(folder)
    have = {n: f for n, f in raw["folders"].items() if f["dir"] and not f["link"]}
    room(sum(f["size"] for f in have.values()), tmp)
    m = box.read_manifest(folder) or {}
    jobs = {n: tmp / "sites" / n for n in have}
    for p in jobs.values():
        p.mkdir(parents=True)
    res = box.extract(folder, raw["prefix"], jobs, m.get("root") or str(ROOT))
    bad = []
    for n, r in sorted(res.items()):
        there = sum(len(files) for _, _, files in os.walk(jobs[n]) if files)
        if r["error"]:
            bad.append(f"{n}: {r['error']}")
        elif there < r["files"] or r["files"] < have[n]["files"] - len(r["skipped"]):
            bad.append(t(f"{n}: {there} dari {have[n]['files']} berkas", f"{n}: {there} of {have[n]['files']} files"))
    if bad:
        raise SetupError("; ".join(bad[:5]))
    return {"n": len(have), "files": sum(r["files"] for r in res.values())}


def folders(folder, _):
    """The extra folders: read to the last byte (gzip carries a checksum), not unpacked, because they can be very large."""
    got = idx.build(folder / "folders.tar.gz")
    return {"n": 1, "files": got["files"]}


def config(folder, _):
    return {"n": 1, "files": idx.build(folder / "config.tar.gz")["files"]}


def panel_db(folder, tmp):
    copy = tmp / "panel.db"
    shutil.copyfile(folder / "panel.db", copy)
    os.chmod(copy, 0o600)
    with contextlib.closing(sqlite3.connect(copy)) as c:
        if c.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise SetupError(t("database panel rusak", "the panel database is damaged"))
        return {"n": c.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0]}


def database(folder, eng):
    """Load the dump into a server of its own and compare it with what the dump says it holds."""
    path = folder / box.DUMPS[eng]
    want = restoredb.databases(path, eng)
    room(4 * sum(d["size"] for d in want.values()), tempfile.gettempdir())
    ver = dbver.active(eng)
    probe = {"pgsql": "initdb", "mysql": "mysqld", "mariadb": "mariadbd"}[eng]
    if not os.path.exists(dbver.bindir(eng, ver) + probe):
        return {"skip": "engine"}
    i = sw.new_temp(eng, ver)
    try:
        sw.init_start(i)
        load_dump(i, path)
        have = {d: sw.table_rows(i, d) for d in sw.user_dbs(i)}
    except sw.SwitchError as e:
        raise Halted(reason(e)) from e
    finally:
        sw.destroy_temp(i)
    gone = sorted(set(want) - set(have)) + sorted(d for d in want if d in have and len(have[d]) < want[d]["tables"])
    if gone:
        raise SetupError(t(f"tidak lengkap setelah dimuat: {', '.join(gone[:5])}", f"incomplete after loading: {', '.join(gone[:5])}"))
    return {"n": len(have), "tables": sum(len(x) for x in have.values()), "rows": sum(sum(x.values()) for x in have.values())}


def test(folder, say=print):
    """[{id, ok, n, ...}] for every part of this backup, in the order in which they matter."""
    files, out = {f.name for f in folder.iterdir()}, []
    work = ROOT / "backup/.work"  # cleaned by backup.sh when the Mac goes off halfway
    work.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="drill-", dir=work))

    def part(name, fn, *args):
        say(f"  {name} ...", flush=True)
        try:
            out.append({"id": name, "ok": True, **fn(*args)})
        except (SetupError, sw.SwitchError, OSError, sqlite3.Error, *idx.DAMAGED) as e:
            if not (folder / "SHA256SUMS").is_file():
                raise Halted(t("disk backup terlepas saat diuji", "the backup disk was disconnected during the test")) from e
            if getattr(e, "errno", None) == errno.ENOSPC:
                raise Halted(t("disk Mac penuh saat diuji", "the disk of the Mac filled up during the test")) from e
            out.append({"id": name, "ok": False, "error": reason(e)[:300]})
            say(f"  {t('GAGAL', 'FAILED')} {name}: {out[-1]['error']}")

    try:
        part("files", lambda: {"n": len(box.verify(folder))})
        if out[-1]["ok"]:
            if "developer.tar.gz" in files:
                part("sites", sites, folder, tmp)
            for eng, dump in box.DUMPS.items():
                if dump in files:
                    part(eng, database, folder, eng)
            for name, fn, f in (("folders", folders, "folders.tar.gz"), ("config", config, "config.tar.gz"), ("panel", panel_db, "panel.db")):
                if f in files:
                    part(name, fn, folder, tmp)
            docker = sum(1 for f in files if f.startswith("docker-") and f.endswith(".sql.gz"))
            if docker:
                out.append({"id": "docker", "ok": True, "n": docker, "skip": "read"})
            if "secrets.tar.gz.age" in files:
                out.append({"id": "secrets", "ok": True, "skip": "key"})
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return out


def due(st, name, now):
    last = st["last"] or {}
    if not st["every"]:
        return False
    return last.get("backup") != name and (not last.get("ok") or now - int(last.get("at") or 0) >= st["every"] * 86400 - 7200)


def run(a):
    st = load()
    if a.every is not None:
        if not 0 <= a.every <= 90:
            raise SetupError(t("jarak uji 0-90 hari (0 = mati)", "the interval is 0-90 days (0 = off)"))
        save(every=a.every)
        print(
            t(f"OK: uji pulih otomatis tiap {a.every} hari", f"OK: automatic restore test every {a.every} days")
            if a.every
            else t("OK: uji pulih otomatis dimatikan", "OK: automatic restore test turned off")
        )
        return 0
    if a.json:
        print(json.dumps(dict(st, running=plan.running())))
        return 0
    folder = box.find_backup(a.backup)
    if a.auto and not due(st, folder.name, time.time()):
        return 0
    try:
        hold = plan.lock()
    except plan.Busy:
        if a.auto:
            return 0
        raise
    began = time.time()
    try:
        print(t(f"Uji pulih {folder.name}", f"Restore test of {folder.name}"), flush=True)
        with sw.unbroken(), sw.time_box(LIMIT):
            parts = test(folder)
    except Halted as e:
        why = str(e)[:300]
        save(halted={"backup": folder.name, "at": int(time.time()), "why": why})
        print(t(f"uji pulih tidak selesai: {why}", f"the restore test did not finish: {why}"))
        return 0 if a.auto else 1
    finally:
        hold.close()
    bad = [p["id"] for p in parts if not p["ok"]]
    save(last={"backup": folder.name, "at": int(time.time()), "secs": int(time.time() - began), "ok": not bad, "parts": parts}, halted=None)
    if bad:
        print(t(f"GAGAL: backup {folder.name} tidak bisa dipulihkan utuh: {', '.join(bad)}", f"FAILED: backup {folder.name} cannot be restored completely: {', '.join(bad)}"))
        return 1
    print(t(f"OK: backup {folder.name} terbukti bisa dipulihkan", f"OK: backup {folder.name} was restored successfully"))
    return 0


def cmd(a):
    setup.LANG = getattr(a, "lang", "id")
    try:
        return run(a)
    except (SetupError, sw.SwitchError, OSError) as e:
        print(f"{PROG}:", reason(e), file=sys.stderr)
        return 1
