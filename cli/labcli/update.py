"""macpanel update: check for and apply updates (Homebrew, mise, npm apps, Docker apps, libraries; for MacPanel it only reports them)."""

import contextlib
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

from labcli import backupdest, backuploc, dbver, dockerupdate, launchd, macosupdate, pkglock, previewbox, selfupdate
from labcli import php as phpmod
from labcli import pkg as pkgmod
from labcli import services as svcmod
from labcli import updatecheck as uc
from labcli.core import BREW, ENV, MISE, OPS, ROOT, UID, die, sh, stream
from labcli.runtime import TOOLS
from labcli.services import NR_NPM

# npm apps that may be upgraded from the panel: package name -> (folder in server/apps, launchd label, port for the health check).
NPM_APPS = {"9router": ("9router", "com.macminiops.9router", 20128)}
# Data folders of the npm apps: backed up before an upgrade and restored on rollback (a new version can migrate the data when it starts).
HOME = Path.home()
NPM_DATA = {"9router": HOME / ".9router"}
RECORDS = HOME / ".config/macminiops"  # backup-last.json and backup-good.json, written by backup.sh
DATA_SKIP = ("runtime", "logs")


# Exit code for "partly done": some targets were upgraded, but something was left behind or broken, or a service has a problem. The panel maps this code (only
# for update_apply) to the job status "sebagian".
EXIT_PARTIAL = 3
# The same by hand, for when the button does not work. `make deploy` only builds the code that is already on disk; git pull is what fetches the new version.
PANEL_UPDATE = f"cd {OPS}/panel && git pull --ff-only && ./install.sh --yes"

# brew only touches what was asked for and its dependencies. Without this, brew upgrades every outdated dependent on its own (php as a user of freetds) along
# with THEIR dependencies (krb5), which no dry run mentions. The job that is switched off this way is taken over here: dependents that have to come along go
# into the plan (updatecheck.full_plan), and the linkage of everything that uses them is checked and repaired afterwards.
BREW_ENV = dict(ENV, HOMEBREW_NO_INSTALLED_DEPENDENTS_CHECK="1", HOMEBREW_NO_INSTALL_CLEANUP="1", HOMEBREW_NO_ENV_HINTS="1")
# With HOMEBREW_NO_AUTO_UPDATE alone, Homebrew's version data is never refreshed and the list of updates can be days out of date. This refreshes only the data
# (at most once per 24 hours, or after brew's own default age), not Homebrew or any package.
CHECK_ENV = dict(ENV, HOMEBREW_FORCE_API_AUTO_UPDATE="1")

# --formula: without it, a name that a cask also has (the `flock` tool from a tap vs the `flock` cask) is taken for the cask and its upgrade fails.
UPGRADE = [BREW, "upgrade", "--formula"]

_GRAPH = {}


def brew_graph():
    """Graph of the installed dependencies from `brew info --json=v2 --installed` (once per process)."""
    if "g" not in _GRAPH:
        _GRAPH["g"] = uc.brew_graph(uc.json_from(sh([BREW, "info", "--json=v2", "--installed"]).stdout))
    return _GRAPH["g"]


def pin_links(pins, graph, libs):
    """{pin: set(formulas whose libraries it links directly)} for the pins that use one of the libraries; None = could not be read."""
    want = {p for lib in libs for p in graph.get("used_by_all", {}).get(lib, ()) if p in pins}
    out = {}
    for p in sorted(want):
        r = sh([BREW, "linkage", p])
        out[p] = uc.parse_linkage(r.stdout) if r.returncode == 0 and "Homebrew libraries" in (r.stdout or "") else None
    return out


class BrewUnreadable(Exception):
    """`brew outdated` or the list of pins could not be read: the state of the packages is UNKNOWN, not "everything is up to date"."""


def collect_brew():
    """(item_homebrew, pins). The output of brew can start with lines like '==> ...', so the JSON is taken from the first curly brace on. Libraries are marked
    by the pin guard: used by a pinned formula that links them -> updated together with it, or skipped. BrewUnreadable when the reading fails; pins that
    cannot be read would bypass the pin guard, so that is a failure too."""
    pinned = sh([BREW, "list", "--pinned"])
    pins = uc.short_names(pinned.stdout)
    out = uc.json_from(sh([BREW, "outdated", "--json=v2"], env=CHECK_ENV).stdout)
    if pinned.returncode or not isinstance(out.get("formulae"), list):
        raise BrewUnreadable
    leaves = uc.short_names(sh([BREW, "leaves"]).stdout)
    svc = {ln.split()[0] for ln in sh([BREW, "services", "list"]).stdout.splitlines()[1:] if ln.split()}
    g = brew_graph()
    items = uc.brew_items(out, pins, svc, leaves, g, brew_versions())
    libs = [i["name"] for i in items if i["kind"] == "lib" and i.get("skip") in (None, "major")]
    uc.guard_libs(items, pins, g, pin_links(pins, g, libs))
    uc.mark_blocked_rows(items, g)
    return items, pins


def mise_json(*args):
    """JSON output of a mise command. ValueError when the command fails: empty because of an error does not mean there are no updates."""
    r = sh([MISE, *args, "--json"])
    if r.returncode:
        raise ValueError(f"mise {' '.join(args)} gagal")
    return json.loads(r.stdout or "{}")


def collect(with_net=True, seen=None):
    """(items, pins, sources that could not be read). seen: a dict that gets "panel", the MacPanel version that was compared with the latest one."""
    errors = []
    try:
        items, pins = collect_brew()
    except BrewUnreadable:
        items, pins = [], set()
        errors.append("homebrew")
    try:
        o, b, ls = mise_json("outdated"), mise_json("outdated", "--bump"), mise_json("ls")
        inst = {k: {uc.series_of(k, v.get("version", "")) for v in vs} for k, vs in ls.items()}
        items += uc.mise_items(o, set(TOOLS), installed=inst, bump=b)
    except FileNotFoundError:
        pass  # mise is not installed on this Mac: there are no mise runtimes to check
    except (ValueError, AttributeError):
        errors.append("mise")
    if with_net:
        for folder in uc.read_npm_apps(OPS / "apps"):
            res = uc.read_npm_outdated(NR_NPM, folder)
            if res is None:
                errors.append(f"npm:{folder.name}")
            else:
                items += uc.npm_items(folder.name, res, set(NPM_APPS))
        rows, unread = dockerupdate.items()
        items += rows
        errors += unread
        p = uc.fetch_panel(OPS / "panel", f"http://127.0.0.1:{svcmod.BY_ID['panel']['port']}/healthz")
        if p is None:
            if (OPS / "panel/.git").exists():
                errors.append("panel")
        else:
            items += uc.panel_item(*p, homepage=selfupdate.notes_url(p[1]))
            if seen is not None:
                seen["panel"] = p[0]
    return items, sorted(pins), errors


def check(a):
    seen = {}
    items, pins, errors = collect(seen=seen)
    if getattr(a, "json", False):
        from labcli import autoupdate  # here because autoupdate imports this module

        g = brew_graph()
        autoupdate.annotate(items, g, autoupdate.service_names(g))
        print(json.dumps(dict(checked=int(time.time()), pins=pins, items=items, errors=errors, panel=seen.get("panel", ""), macos=macosupdate.read(), counts=uc.summarize(items))))
        return

    def head(title, rows, key):
        print(f"{title}:" if rows else f"{title}: {'TIDAK TERBACA' if any(e.split(':')[0] == key for e in errors) else 'semua terbaru'}")

    brew = [i for i in items if i["source"] == "homebrew"]
    head("Homebrew", brew, "homebrew")
    for i in brew:
        tag = "PIN" if i["pinned"] else ""
        why = {"blocked": f"(dilewati: dipakai oleh {', '.join(i.get('blocked_by', []))} yang di-pin)", "major": "(MAYOR: dilewati)", "pinned": "(di-pin)"}.get(i.get("skip", ""), "")
        if i.get("blocked_libs"):
            why = f"(ditahan: ikut menaikkan {', '.join(i['blocked_libs'])} yang dipakai {', '.join(i.get('blocked_by', []))} (di-pin))"
        elif i.get("needs"):
            why = f"(perbarui {', '.join(i['needs'])} dulu)"
        if not why and i["major"]:
            why = "(MAYOR: --allow-major)" if i["kind"] == "tool" else f"(MAYOR: lewat halaman {i.get('action_page', '-')})"
        used = f" dipakai oleh: {', '.join(i['used_by'][:4])}" if i["kind"] == "lib" and i.get("used_by") else ""
        print(f"  {i['name']:18} {i['from']} -> {i['to']}  {tag} {why}  [{i['kind']}]{used}")
    mise = [i for i in items if i["source"] == "mise"]
    head("mise", mise, "mise")
    for i in mise:
        print(f"  {i['name']:10} {i['from']} -> {i['to']}")
    npm = [i for i in items if i["source"] == "npm"]
    head("npm", npm, "npm")
    for i in npm:
        print(f"  {i['name']:18} {i['from']} -> {i['to']}  {'(MAYOR)' if i['major'] else ''}")
    apps = [i for i in items if i["source"] == "docker"]
    head("Docker", apps, "docker")
    for i in apps:
        print(f"  {i['name']:18} {i['from']} -> {i['to']}  {'(MAYOR)' if i['major'] else ''}")
    pn = [i for i in items if i["kind"] == "panel"]
    if pn:
        print(f"MacPanel: {pn[0]['behind']} commit baru ({pn[0]['from']} -> {pn[0]['to']}). Perbarui: macpanel update apply panel")
    elif seen:
        print(f"MacPanel: terbaru ({seen['panel']})")
    else:
        print("MacPanel:", "TIDAK TERBACA" if "panel" in errors else "tidak bisa diperiksa, dipasang tanpa git")
    if errors:
        print("Gagal diperiksa:", ", ".join(errors))
    print("Pin aktif:", ", ".join(pins) or "-")
    print("Catatan: PostgreSQL/MySQL di-pin. Update patch: macpanel update apply <formula> --allow-pinned. Rencana lengkap: macpanel update plan <target>.")


def newest_whole(loc):
    """The time of the newest complete backup at this location, for records from before backup-good.json. 0 = none, or the disk cannot be read."""
    root = ROOT / "backup/staging" if loc == backuploc.INTERNAL else Path(loc) / "macmini-backup"
    with contextlib.suppress(OSError, ValueError):
        whole = [d.name for d in root.iterdir() if re.fullmatch(r"20\d{6}-\d{6}", d.name) and (d / "SHA256SUMS").is_file()]
        return int(time.mktime(time.strptime(max(whole), "%Y%m%d-%H%M%S"))) if whole else 0
    return 0


def _records():
    """What backup.sh wrote about the last backups that worked."""
    return [d for f in ("backup-last", "backup-good") if (d := backupdest.read_json(RECORDS / f"{f}.json")).get("ok") is True and type(d.get("at")) is int]


def last_ordinary():
    """Unix seconds of the last backup that was not made for an update, 0 = none known. The schedule goes by this one: a backup for an update does not take its
    turn, because it is deleted sooner. The records only name the last ones, so the catalog is asked too; it also knows disks that are not connected."""
    listed = [backuploc.made_at(i["name"]) for i in backuploc.load_catalog()["items"] if not i.get("purpose") and "SHA256SUMS" in i["files"]]
    return int(max([d["at"] for d in _records() if d.get("purpose") != "update"] + listed, default=0))


def backup_state():
    """Can a backup be made right now, and when was the last successful one? Read-only.
    {ok, loc, last, skipped}: ok=False when the backup location (an external disk) is not mounted; last = unix seconds of the last successful backup
    (partial ones count too), 0 = unknown; skipped = the database engines that are missing from that backup."""
    loc = backuploc.active()
    ok = loc == backuploc.INTERNAL or (backuploc.is_mounted(loc) and Path(loc).is_dir())
    done = _records()
    d = max(done, key=lambda d: d["at"], default={"at": newest_whole(loc)})
    lost = d.get("skipped")
    return dict(
        ok=bool(ok),
        loc="" if loc == backuploc.INTERNAL else backuploc.display_name(loc),
        last=d["at"],
        skipped=[e for e in dbver.DUMPS if e in lost] if isinstance(lost, list) else [],
    )


REUSE = 3600  # seconds after the start of a backup in which other updates go by it as well


def recent_backup(now=None):
    """(name, seconds since it was started) of the last backup, when that one is enough for an update: it worked, it is at the active location, nothing was left
    out of it, and it is new. None in every other case, also when something about it cannot be read: then a new one is made.
    The age goes by the seconds that backup.sh wrote down and not by the folder name, because a change of the time zone moves what that name means."""
    now = int(now or time.time())
    d = backupdest.read_json(RECORDS / "backup-last.json")
    name, start, end = d.get("name"), d.get("started"), d.get("at")
    if d.get("ok") is not True or d.get("loc") != backuploc.active() or d.get("skipped") != [] or d.get("unread") != 0:
        return None
    if type(start) is not int or type(end) is not int or not start <= end <= now or now - start > REUSE:
        return None
    if not isinstance(name, str) or not backuploc.NAME_RE.match(name) or not backuploc.is_mounted(d["loc"]):
        return None
    folder = backuploc.root_of(d["loc"]) / name
    with contextlib.suppress(OSError, ValueError):
        if not folder.is_symlink() and not backuploc.cut_off(folder) and backupdest.read_json(folder / "manifest.json").get("skipped") == []:
            return name, now - start
    return None


def _backup_or_die(databases=(), no_backup=False):
    """Prove that there is a backup from just now, and make it when there is none. An update that touches a database always gets one of its own: its data may
    have changed a minute ago. backup.sh exits 0 on purpose when the disk is missing or the schedule is off (right for the schedule, misleading here), so the
    result is judged from backup-last.json. Going without a backup is allowed only when the location really is not there, the user agreed to it (--no-backup),
    and the plan does not touch a database."""
    st = backup_state()
    if not st["ok"]:
        if databases:
            die(f"pembaruan ini menyentuh database ({', '.join(databases)}) dan backup tidak bisa dibuat: disk {st['loc']} tidak terpasang. Colok disknya atau pilih lokasi lain di halaman Backup")
        if not no_backup:
            die(f"backup tidak bisa dibuat: disk {st['loc']} tidak terpasang. Colok disknya, pilih lokasi lain di halaman Backup, atau setujui tanpa backup (--no-backup)")
        print(f"PERINGATAN: berjalan TANPA backup atas persetujuan Anda (disk {st['loc']} tidak terpasang).")
        return
    recent = None if databases else recent_backup()
    if recent:
        print(f"memakai backup {recent[0]}, dibuat {max(1, round(recent[1] / 60))} menit lalu")
        return
    t0 = int(time.time())
    rc = stream(["/bin/bash", str(OPS / "scripts/backup.sh")], env={**ENV, "BACKUP_FORCE": "1", "BACKUP_PURPOSE": "update"})
    st = backup_state()
    if rc not in (0, EXIT_PARTIAL) or st["last"] < t0:
        die("backup gagal, update dibatalkan")
    # A partial backup is enough for other packages, but not for the very databases it skipped.
    lost = {dbver.FORMULA[e]: dbver.LABEL[e] for e in st.get("skipped", ())}
    hit = sorted({lost[n.split("@")[0]] for n in databases if n.split("@")[0] in lost})
    if hit:
        die(f"pembaruan ini menyentuh database yang tidak ikut backup barusan: {', '.join(hit)}. Nyalakan dulu dari halaman Aplikasi, lalu ulangi")


def _log(line):
    log = ROOT / "backup/update-log.txt"
    log.parent.mkdir(exist_ok=True)
    with open(log, "a") as fh:
        fh.write(f"{time.strftime('%F %T')} {line}\n")


def _alive(port, wait=45):
    """True when the server answers over HTTP (any status below 500) within `wait` seconds."""
    end = time.time() + wait
    while time.time() < end:
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=3)
            return True
        except urllib.error.HTTPError as e:
            if e.code < 500:
                return True
        except OSError:
            pass
        time.sleep(2)
    return False


def apply_npm(a, name):
    if not uc.NPM_NAME.match(name) or name not in NPM_APPS:
        die(f"aplikasi npm {name!r} tidak dikenal atau tidak boleh di-upgrade dari sini")
    folder_name, label, port = NPM_APPS[name]
    folder = OPS / "apps" / folder_name
    res = uc.read_npm_outdated(NR_NPM, folder)
    if res is None:
        die("npm outdated gagal (jaringan atau npm); tidak ada yang diubah")
    row = res.get(name)
    if not row or not row.get("current") or row.get("current") == row.get("latest"):
        return up_to_date(name)
    cur, new = row["current"], row["latest"]
    major = uc.is_major(cur, new)
    if major and not getattr(a, "allow_major", False):
        die(f"{cur} -> {new} berganti versi mayor (atau minor di seri 0.x): baca catatan rilis, lalu ulangi dengan --allow-major")
    data = NPM_DATA.get(name)
    was_up = svcmod.launchd_loaded(label)  # one the user had stopped is started briefly for the health check, then stopped again
    held = svcmod.launchd_disabled(label)  # stopped with Stop: it stays off, also after the Mac restarts
    plan = "simpan package*.json" + (f" dan data {data}" if data else "")
    how = f"restart {label}" if was_up else f"nyalakan {label} sebentar"
    print(f"rencana: {plan} -> npm install {name}@{new} (tanpa skrip) -> {how} -> uji sehat -> rollback bila gagal" + ("" if was_up else " -> matikan lagi"))
    if major:
        print("PERINGATAN: versi mayor. Rollback memulihkan paket dan data bila tidak sehat, tetapi masalah yang tidak terlihat dari uji sehat tetap mungkin.")
    if a.dry_run:
        return
    bk = ROOT / "backup" / f"update-npm-{name}-{time.strftime('%Y%m%d-%H%M%S')}"
    bk.mkdir(parents=True, exist_ok=True)
    bk.chmod(0o700)
    keep = [f for f in ("package.json", "package-lock.json") if (folder / f).exists()]
    for f in keep:
        shutil.copy2(folder / f, bk / f)
    if data:
        snapshot_data(data, bk / "data")
    _log(f"npm:{name} {cur} -> {new}{' (mayor)' if major else ''} (cadangan {bk.name})")

    def install(ver):
        return stream([str(NR_NPM), "install", "--prefix", str(folder), f"{name}@{ver}", "--ignore-scripts", "--no-audit", "--no-fund"])

    def restore():
        for f in keep:
            shutil.copy2(bk / f, folder / f)

    lc = lambda *a: sh(["/bin/launchctl", *a])  # noqa: E731
    target, plist = f"gui/{UID}/{label}", HOME / "Library/LaunchAgents" / f"{label}.plist"

    def boot():
        """Load the service. A label that was stopped with Stop refuses bootstrap, so it is enabled and IMMEDIATELY marked again: a job that is already running
        is not affected, and an update that is cut off in the middle of the health check does not make it start by itself after the Mac restarts."""
        if held:
            lc("enable", target)
        try:
            launchd.bootstrap(lc, f"gui/{UID}", plist)
        finally:
            if held:
                lc("disable", target)

    def leave():
        """Put back the original state: a service that was off is stopped again."""
        if not was_up:
            lc("bootout", target)

    if install(new):
        restore()
        die("npm install gagal; package.json dikembalikan. Versi lama masih terpasang.")
    if was_up:
        lc("kickstart", "-k", target)
    else:
        boot()
    if not _alive(port):
        print(f"{name} tidak menjawab setelah upgrade; mengembalikan {cur} ...")
        install(cur)
        restore()
        if data:
            # The new version may already have migrated the data when it started; stop the service first so that the old data is not overwritten again.
            lc("bootout", target)
            restore_data(bk / "data", data)
            launchd.wait_gone(lc, target)
            boot()
        else:
            lc("kickstart", "-k", target)
        what, ok = "paket dan data" if data else "paket", _alive(port, 30)
        leave()
        die(f"upgrade {name} dibatalkan: tidak sehat setelah restart. {what.capitalize()} dikembalikan ke {cur} ({'sehat' if ok else 'CEK MANUAL: belum menjawab'}). Cadangan: {bk}")
    leave()
    print(
        f"OK: {name} {cur} -> {new} | " + (f"restart {label} | menjawab di :{port}" if was_up else f"menjawab saat diuji di :{port}, layanan tetap dimatikan seperti semula") + f" | cadangan {bk.name}"
    )


def snapshot_data(src, dst):
    """Copy the app's data folder. SQLite databases are copied through the backup API (consistent even while the app is writing, WAL included); folders that
    can be rebuilt (runtime, logs) are skipped."""
    skip = shutil.ignore_patterns(*DATA_SKIP, "*.sqlite", "*.sqlite-wal", "*.sqlite-shm", "*.db", "*.db-wal", "*.db-shm")
    shutil.copytree(src, dst, ignore=skip, symlinks=True)
    for db in [*src.rglob("*.sqlite"), *src.rglob("*.db")]:
        if any(p in DATA_SKIP for p in db.relative_to(src).parts):
            continue
        out = dst / db.relative_to(src)
        out.parent.mkdir(parents=True, exist_ok=True)
        s = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        d = sqlite3.connect(out)
        try:
            s.backup(d)
        finally:
            d.close()
            s.close()
    dst.chmod(0o700)


def restore_data(bk, dst):
    """Put the copy of the data back. The -wal/-shm files of the new version are thrown away so that they are not replayed into the old database."""
    for db in [*bk.rglob("*.sqlite"), *bk.rglob("*.db")]:
        live = dst / db.relative_to(bk)
        for extra in (live.with_name(live.name + "-wal"), live.with_name(live.name + "-shm")):
            extra.unlink(missing_ok=True)
    shutil.copytree(bk, dst, dirs_exist_ok=True, symlinks=True)


def up_to_date(name):
    """Asked to update something that is already up to date: the wish is already fulfilled, so this is success, not failure."""
    print(f"OK: {name} sudah versi terbaru")


def plan_text(p, rows):
    """The same plan lines for lib:all and for one formula: everything that changes, including what was not asked for."""

    def ver(names):
        return ", ".join(f"{n} {rows[n]['from']} -> {rows[n]['to']}" if n in rows else n for n in names)

    if p["pinned"]:
        print(f"  ikut diperbarui (pin dilepas sementara lalu dipasang lagi): {ver(p['pinned'])}")
    if p["along"]:
        print(f"  pemakai yang harus ikut diperbarui: {ver(p['along'])}")
    if p["deps"]:
        print(f"  dependensi yang ikut naik: {ver(p['deps'])}")
    svc = sorted(started_services() & set(p["touched"]))
    if svc:
        print(f"  layanan di-restart: {', '.join(svc)}")


def by_formula(items):
    return {uc.formula_of(i): i for i in items if i["source"] == "homebrew"}


def databases_in(p, rows):
    """Databases that the plan touches: upgraded along, or pinned and linking a library that is upgraded."""
    hit = set(p["touched"]) | {d for n in p["touched"] for d in rows.get(n, {}).get("pinned_dependents", [])}
    return sorted(n for n in hit if uc.DB_BREW.match(n))


def prove_abi(p):
    """Prove all check_abi libraries in the plan. Returns {library: reason} for those that are NOT proven."""
    bad = {}
    for lib, pins in sorted(p["check_abi"].items()):
        ok, why = abi_proof(lib, pins)
        print(f"  {lib} untuk {', '.join(pins)}: " + ("kompatibel, dibuktikan dari isi paket baru" if ok else f"tidak terbukti kompatibel ({why})"))
        if not ok:
            bad[lib] = why
    return bad


def libs_plan(items):
    """(plan, names, pins, skipped) for lib:all. Libraries that would pull in something held back are already marked skip by collect_brew."""
    ok, co, skipped = uc.lib_plan(items)
    p = uc.full_plan(ok, items, brew_graph() if ok else {})
    return p, ok, sorted(set(co) | set(p["pinned"])), skipped


def apply_libs(a):
    items, _ = collect_brew()
    p, ok, co, skipped = libs_plan(items)
    if not ok and not skipped:
        return up_to_date("semua pustaka")
    if ok and not a.dry_run and p["check_abi"]:
        bad = prove_abi(p)
        if bad:
            for i in items:
                if i["name"] in bad:
                    i.update(skip="blocked", blocked_by=i.pop("check_abi"))
            uc.mark_blocked_rows(items, brew_graph())
            p, ok, co, skipped = libs_plan(items)
    if not ok:
        die("tidak ada pustaka usang yang aman diperbarui" + (f" ({len(skipped)} dilewati: {_skip_text(skipped)})" if skipped else ""))
    if p["blocked"] or p["stuck"]:
        die("rencana pustaka ikut menaikkan paket yang ditahan; tidak ada yang diubah")
    rows = by_formula(items)
    names = [*ok, *p["along"]]
    print(f"rencana: backup -> brew upgrade {len(ok)} pustaka: {', '.join(ok)}")
    plan_text(p, rows)
    if skipped:
        print(f"  dilewati {len(skipped)}: {_skip_text(skipped)}")
    if a.dry_run:
        return
    die_if_plan_differs(names, p["touched"], co)
    _backup_or_die(databases_in(p, rows), getattr(a, "no_backup", False))
    _log(f"lib:all {len(ok)} pustaka: {' '.join(ok)}" + (f" + {' '.join(p['along'])}" if p["along"] else "") + (f" + pin {' '.join(co)}" if co else ""))
    rc = brew_upgrade(names, co, label="pustaka", expected=p["touched"])
    if rc:
        sys.exit(rc)


# ---- proof before running: the dry run must match the plan, and the libraries of pinned formulas must be proven compatible


def dry_run_read(names):
    """(result of parse_dry_run, error) for `brew upgrade --dry-run`; error is "" when it could be read."""
    r = sh([*UPGRADE, "--dry-run", *names], env=BREW_ENV)
    d = uc.parse_dry_run((r.stdout or "") + "\n" + (r.stderr or ""))
    if r.returncode:
        return d, "brew upgrade --dry-run gagal: " + ((r.stderr or r.stdout or "").strip().splitlines() or ["tanpa pesan"])[-1][:160]
    return d, ""


def dry_run_diff(names, expected):
    """Compare `brew upgrade --dry-run` (same environment as the real run) with the plan. [] when they match; otherwise the reasons. Unreadable = no match:
    better to stop than to run something the user was not shown."""
    if not names:
        return []
    d, err = dry_run_read(names)
    if err:
        return [err]
    listed = {x["name"] for x in d["requested"] + d["dependents"]}
    out = [f"{n} akan ikut berubah" for n in sorted((listed | set(d["pinned_skipped"])) - set(expected) - set(names))]
    out += [f"{n} tidak disebut Homebrew" for n in names if n not in listed and n not in d["current"]]
    return out


def die_if_plan_differs(names, expected, co):
    # Formulas that are still pinned make the dry run fail; for such a plan the check is repeated in brew_upgrade after the pins are released.
    diff = [] if co else dry_run_diff(names, expected)
    if diff:
        die(f"rencana Homebrew berbeda dari yang ditampilkan ({'; '.join(diff[:5])}). Tidak ada yang diubah; periksa lagi pembaruannya lalu ulangi")


OTOOL_VER = re.compile(r"^\s+\S+ \(compatibility version ([\d.]+), current version [\d.]+")


def dylib_facts(path):
    """(compatibility version, set of exported symbols) of a dylib; None when it cannot be read."""
    o = sh(["/usr/bin/otool", "-L", str(path)])
    n = sh(["/usr/bin/nm", "-gUj", str(path)])
    m = OTOOL_VER.match(((o.stdout or "").splitlines()[1:2] or [""])[0])
    syms = {x.strip() for x in (n.stdout or "").splitlines() if x.startswith("_")}
    if o.returncode or n.returncode or not m or not syms:
        return None
    return tuple(int(x) for x in m.group(1).split(".")), syms


def abi_proof(lib, pins, opt=Path("/opt/homebrew/opt")):
    """(proven, reason). Download the new bottle into the cache (nothing is installed yet), then for every dylib that the pinned formula links: the file is
    still there under the same name, its compatibility version has not gone down, and every old symbol is still exported. What this proves: the old program
    can still load and find all its functions. A change of behavior inside a function is not visible."""
    want = set()
    for p in pins:
        files = uc.linked_files(sh([BREW, "linkage", p]).stdout, lib)
        if not files:
            return False, f"pustaka yang dipakai {p} tidak terbaca"
        want |= files
    if sh([BREW, "fetch", lib], env=BREW_ENV).returncode:
        return False, "paket baru tidak bisa diunduh"
    path = (sh([BREW, "--cache", lib]).stdout or "").strip()
    try:
        with tarfile.open(path) as tar, tempfile.TemporaryDirectory() as tmp:
            members = {m.name.split("/", 2)[2]: m for m in tar.getmembers() if m.name.count("/") >= 2 and m.name.startswith(f"{lib}/")}
            for f in sorted(want):
                m = members.get(f"lib/{f}")
                if m is not None and m.issym() and "/" not in m.linkname:
                    m = members.get(f"lib/{m.linkname}")
                src = tar.extractfile(m) if m is not None and m.isfile() else None
                if src is None:
                    return False, f"{f} tidak ada di paket baru"
                new = Path(tmp) / "new.dylib"
                new.write_bytes(src.read())
                a, b = dylib_facts(opt / lib / "lib" / f), dylib_facts(new)
                if a is None or b is None:
                    return False, f"{f} tidak bisa diperiksa"
                if b[0] < a[0]:
                    return False, f"versi kompatibilitas {f} turun"
                if a[1] - b[1]:
                    return False, f"{f} kehilangan {len(a[1] - b[1])} fungsi"
    except (OSError, tarfile.TarError, KeyError):
        return False, "paket baru tidak bisa dibaca"
    return True, ""


def _skip_text(skipped):
    def one(s):
        if s["reason"] == "blocked":
            via = f"ikut menaikkan {', '.join(s['blocked_libs'])}, " if s.get("blocked_libs") else ""
            return f"{s['name']} ({via}dipakai oleh {', '.join(s['blocked_by'])} yang di-pin, belum ada versi yang dibangun ulang)"
        if s["reason"] == "needs":
            return f"{s['name']} (perbarui {', '.join(s.get('needs', []))} dulu)"
        return f"{s['name']} ({'versi mayor' if s['reason'] == 'major' else 'di-pin'})"

    return "; ".join(one(s) for s in skipped)


# ---- shared brew upgrade executor: pins, linkage, cleanup, service restarts, bind guard


def started_services():
    out = sh([BREW, "services", "list"]).stdout.splitlines()[1:]
    return {ln.split()[0] for ln in out if len(ln.split()) > 1 and ln.split()[1] == "started"}


def brew_versions():
    """The ACTIVE version of each formula. Cleanup is postponed during apply, so the old keg is still listed (`mailpit 1.35.1 1.35.0`); the last column is
    not the active version. Go through services.brew_versions, which reads the target of the opt/<formula> symlink."""
    return svcmod.brew_versions()


def outdated_names():
    """Names of the formulas that are still outdated; None when `brew outdated` fails (unknown, not empty)."""
    d = uc.json_from(sh([BREW, "outdated", "--json=v2"]).stdout)
    return {uc.short(f.get("name")) for f in d["formulae"]} if isinstance(d.get("formulae"), list) else None


def listeners(name):
    """TCP listen addresses of the process of a brew service (PID from launchd sh.brew.<f>). Empty when they cannot be read."""
    r = sh(["/bin/launchctl", "list", f"sh.brew.{name}"])
    m = re.search(r'"PID" = (\d+);', r.stdout or "")
    if not m:
        return set()
    return uc.parse_lsof_listen(sh(["/usr/sbin/lsof", "-nP", "-a", "-p", m.group(1), "-iTCP", "-sTCP:LISTEN", "-Fn"]).stdout)


def linkage_broken(names):
    if not names:
        return set()
    return uc.broken_from_linkage_test(sh([BREW, "linkage", "--test", *sorted(names)]).stdout)


def restart_checked(name, before):
    """Restart through lab (a custom plist is kept), then make sure it runs and its bind has not widened. Returns (ok, message)."""
    svcmod.restart_brew(name)
    time.sleep(5)
    if name not in started_services():
        return False, f"{name}: TIDAK berjalan setelah restart"
    wide = uc.bind_widened(before, listeners(name))
    if not wide:
        return True, f"{name}: restart, berjalan" + (f" ({', '.join(sorted(before))})" if before else "")
    print(f"PERINGATAN KERAS: {name} kini mendengar di {', '.join(wide)} (sebelumnya hanya {', '.join(sorted(before))}). Memulihkan lewat MacPanel ...")
    svcmod.restart_brew(name)
    time.sleep(5)
    wide = uc.bind_widened(before, listeners(name))
    if not wide:
        return False, f"{name}: bind sempat melebar, sudah DIPULIHKAN ke {', '.join(sorted(before))}; periksa config layanan"
    sh([BREW, "services", "stop", name])
    return False, f"{name}: BIND MELEBAR ke {', '.join(wide)} dan tidak bisa dipulihkan; layanan DIHENTIKAN agar tidak terbuka ke LAN"


def brew_upgrade(names, pinned_co, label="paket", expected=None):
    """Shared brew upgrade with safeguards. Returns the exit code: 0 success, EXIT_PARTIAL partly done, 1 failed.

    1. pins that are updated along are released, then ALWAYS set again (finally);
    2. BREW_ENV: old kegs are not removed before the dependents are proven healthy, and brew does not upgrade dependents of its own accord.
       expected = everything that may change; anything that changes beyond it is reported as a problem;
    3. the result is judged from the installed versions and brew outdated, not from brew's exit code alone;
    4. `brew linkage --test` on every installed dependent of what was upgraded; broken ones are repaired (upgrade/reinstall) unless they are pinned
       (reported loudly); cleanup only when everything is healthy;
    5. services with status started that changed as well are restarted through lab; their binds are compared before and after."""
    g = brew_graph()
    started = started_services()
    binds = {n: listeners(n) for n in sorted(started)}
    before = brew_versions()
    env = BREW_ENV
    unpinned, problems = [], []
    rc, want = 1, list(names)
    try:
        for p in pinned_co:
            if sh([BREW, "unpin", p]).returncode == 0:
                unpinned.append(p)
            else:
                problems.append(f"{p}: gagal melepas pin, tidak ikut diperbarui")
        want = [*names, *unpinned]
        diff = dry_run_diff(want, expected) if unpinned and expected is not None else []
        if diff:
            print(f"GAGAL: rencana Homebrew berbeda dari yang ditampilkan ({'; '.join(diff[:5])}). Tidak ada yang diubah")
            return 1
        rc = stream([*UPGRADE, *want], env=env)
    finally:
        for p in unpinned:
            if sh([BREW, "pin", p]).returncode != 0:
                print(f"PERINGATAN KERAS: pin {p} GAGAL dipasang lagi. Jalankan: brew pin {p}")
                problems.append(f"{p}: pin gagal dipasang lagi")
    after = brew_versions()
    changed = {n for n, v in after.items() if before.get(n) != v}
    old = outdated_names()
    left = sorted(set(want) - changed if old is None else set(want) & old)  # unreadable: those whose version did not change count as not upgraded
    done = [n for n in want if n in changed]
    print(f"\nHasil brew upgrade (kode keluar {rc}): {len(done)}/{len(want)} {label} naik")
    for n in want:
        print(f"  {n}: {before.get(n, '-')} -> {after.get(n, '-')}" + ("" if n in changed else " (TIDAK berubah)"))
    extra = sorted(changed - set(want))
    if extra:
        print(f"  ikut diperbarui oleh brew ({len(extra)}): " + ", ".join(f"{n} {before.get(n, '-')} -> {after[n]}" for n in extra))
    odd = sorted(changed - set(want) - set(expected)) if expected is not None else []
    if odd:
        problems.append(f"berubah di luar rencana: {', '.join(odd)}")
    # Linkage: the installed dependents (recursive) of everything that changed, plus what changed itself.
    used_all = g.get("used_by_all", {})
    check = set(changed) | {d for n in changed for d in used_all.get(n, ())}
    check &= set(after)
    broken = linkage_broken(check)
    repaired = set()
    if broken:
        print(f"Linkage rusak setelah upgrade: {', '.join(sorted(broken))}")
        pins = uc.short_names(sh([BREW, "list", "--pinned"]).stdout)
        old = outdated_names() or set()
        try:
            held = uc.held_libs(collect_brew()[0]) if set(broken) - pins else {}
        except BrewUnreadable:
            held = {}
        for n in sorted(broken):
            hit = sorted(set(held) & (g.get("deps_all", {}).get(n, set()) | {n}))
            if n not in pins and hit:
                # A repair through brew also upgrades outdated dependencies; that must not break a pinned formula.
                print(f"PERINGATAN KERAS: {n} rusak, tetapi memperbaikinya ikut menaikkan {', '.join(hit)} yang dipakai {', '.join(held[hit[0]])} (di-pin)")
                problems.append(f"{n}: rusak, perbaikan ditahan pin")
                continue
            if n in pins:
                print(f"PERINGATAN KERAS: {n} di-pin dan linkage-nya rusak. Perbaiki: brew unpin {n} && brew upgrade {n} && brew pin {n}")
                problems.append(f"{n}: rusak dan di-pin")
                continue
            r = stream([BREW, "upgrade" if n in old else "reinstall", "--formula", n], env=env)
            print(f"  perbaikan {n}: {'upgrade' if n in old else 'reinstall'} -> kode {r}")
            repaired.add(n)
        broken = linkage_broken(check)
        for n in sorted(broken):
            if f"{n}: rusak dan di-pin" not in problems and f"{n}: rusak, perbaikan ditahan pin" not in problems:
                problems.append(f"{n}: linkage masih rusak")
    print(f"Linkage {len(check)} paket: " + ("semua sehat" if not broken else f"RUSAK {', '.join(sorted(broken))}"))
    if not broken and changed:
        sh([BREW, "cleanup", *sorted(changed | repaired)], env=ENV)
        print("Keg lama dibersihkan (brew cleanup) setelah linkage lolos.")
    elif broken:
        print("Keg lama TIDAK dibersihkan supaya program yang masih me-link versi lama tetap jalan.")
    final = brew_versions()
    changed |= {n for n, v in final.items() if after.get(n) != v}
    for v in sorted({phpmod.version_of_formula(n) for n in changed} - {None}):
        # Homebrew puts the default www.conf back (TCP 127.0.0.1:9000) on a PHP upgrade; without this, FPMs fight over the port and sites answer 502.
        for step in phpmod.prepare_fpm(v):
            print(f"  FPM {v}: {step}")
        previewbox.restart_php(v)  # the PHP of a test copy is a process of its own, still running the version that is gone now
    for n in sorted(started & changed):
        ok, msg = restart_checked(n, binds.get(n, set()))
        print(("  " if ok else "  MASALAH: ") + msg)
        if not ok:
            problems.append(msg)
    if left:
        problems.append(f"belum naik: {', '.join(left)}")
    if not done and want:
        print(f"GAGAL: tidak ada {label} yang naik. Cek: brew doctor")
        return 1
    if problems:
        print("SEBAGIAN BERHASIL. Perlu perhatian:")
        for p in problems:
            print(f"  - {p}")
        return EXIT_PARTIAL
    print(f"OK: {len(done)} {label} diperbarui" + (f", {len(extra)} dependent ikut" if extra else ""))
    return 0


def newver_php_plan(items):
    """Plan for a new PHP series. The flow calls brew directly and does not release pins, so a plan that needs a pinned formula to be upgraded as well is
    refused: update that formula first in the usual way (which releases its pin and sets it again)."""
    p = uc.full_plan(["php"], items, brew_graph())
    die_if_blocked("php", p)
    if p["pinned"]:
        needs = ", ".join(p["pinned"])
        die(f"upgrade php ditahan: perbarui {needs} dulu, karena memakai pustaka yang sama")
    return p


def apply_newver(a, t):
    """Install a new series SIDE BY SIDE. Never replaces an existing version and does not change the default."""
    parts = t.split(":", 2)
    if len(parts) != 3:
        die("target versi baru tidak valid")
    src, spec = parts[1], parts[2]
    if src == "mise":
        tool, _, ns = spec.partition("@")
        if tool not in TOOLS or not uc.MISE_SERIES.match(ns):
            die("tool atau seri mise tidak valid")
        if a.dry_run:
            print(f"rencana: mise install {tool}@{ns} (berdampingan; default tidak diubah)")
            return
        _log(f"newver:{tool}@{ns}")
        rc = stream([MISE, "install", f"{tool}@{ns}"])
        if rc:
            die(f"mise install {tool}@{ns} gagal; versi yang ada tidak berubah")
        print(f"OK: {tool} {ns} terpasang berdampingan. Default tidak diubah (macpanel runtime use {tool} {ns} untuk memakainya).")
        return
    if src == "php":
        items, _ = collect_brew()
        row = next((i for i in items if i["target"] == f"newver:php:{spec}"), None)
        if not row:
            die(f"PHP {spec} bukan seri baru yang tersedia")
        p = newver_php_plan(items)
        rows = by_formula(items)
        print(f"rencana: backup -> brew upgrade php ({row['from']} -> {row['to']}) -> seri lama dilepas ke php@X.Y -> semua FPM berjalan berdampingan")
        plan_text(p, rows)
        if a.dry_run:
            return
        die_if_unproven("php", p)
        die_if_plan_differs(["php", *p["along"]], p["touched"], p["pinned"])
        _backup_or_die(databases_in(p, rows), getattr(a, "no_backup", False))
        _log(f"newver:php:{spec} {row['from']} -> {row['to']}")
        if stream([*UPGRADE, "php", *p["along"]], env=BREW_ENV):
            die("brew upgrade php gagal. Versi lama masih di Cellar: brew info php")
        broken = linkage_broken({d for n in p["touched"] for d in brew_graph().get("used_by_all", {}).get(n, ())})
        if broken:
            print(f"PERINGATAN KERAS: linkage rusak setelah upgrade: {', '.join(sorted(broken))}. Perbaiki: brew reinstall {' '.join(sorted(broken))}")
        phpmod.rotate(SimpleNamespace(dry_run=False))
        return
    die("sumber versi baru tidak dikenal")


MISE_ATTEST = re.compile(r"attestations? verification failed", re.I)


def mise_hint(text):
    """Advice for known mise failures. Verification of a release signature usually fails because the project changed its signing identity (e.g. pnpm moved to
    GitHub releases signed by dotcom.releases.github.com) and an old mise does not know it yet. The fix is to update mise, NOT to turn verification off."""
    if MISE_ATTEST.search(text or ""):
        return "SARAN: verifikasi tanda tangan rilis ditolak oleh mise versi ini. Perbarui mise dulu (Pembaruan > Alat > mise, atau: macpanel update apply mise), lalu ulangi. Jangan mematikan verifikasi."
    return ""


def stream_tee(cmd):
    """Like stream(), but the output is also collected (at most the last 64 KB) so that error messages can be recognized."""
    p = subprocess.Popen(cmd, env=ENV, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    tail = []
    size = 0
    for ln in p.stdout:
        sys.stdout.write(ln)
        tail.append(ln)
        size += len(ln)
        while size > 65536 and tail:
            size -= len(tail.pop(0))
    return p.wait(), "".join(tail)


def apply_pin(a):
    name, on = a.target, not a.off
    if not re.fullmatch(r"[a-z0-9][a-z0-9@._+-]{0,59}", name):
        die("nama formula tidak valid")
    if name not in set(sh([BREW, "list", "--formula", "-1"]).stdout.split()):
        die(f"{name} tidak terpasang")
    with pkglock.hold(f"pin {name}"):
        sh([BREW, "pin" if on else "unpin", name], check=True)
    _log(f"{'pin' if on else 'unpin'} {name}")
    print(f"OK: versi {name} dikunci: tidak ikut brew upgrade" if on else f"OK: kunci versi {name} dibuka")


BREW_UNREADABLE = "brew outdated gagal, daftar pembaruan tidak terbaca (jaringan atau Homebrew); tidak ada yang diubah. Cek: brew doctor"


def apply(a):
    """One package job at a time: shares the lock with automatic updates and `macpanel pkg`."""
    try:
        if a.dry_run:
            return _apply(a)
        with pkglock.hold(f"update {a.target}"):
            return _apply(a)
    except BrewUnreadable:
        die(BREW_UNREADABLE)


def _apply(a):
    t = a.target
    if t.startswith("newver:"):
        return apply_newver(a, t)
    if t == "panel":
        return selfupdate.start()
    if t == "lib:all":
        return apply_libs(a)
    if t.startswith("npm:"):
        return apply_npm(a, t[4:])
    if t.startswith("docker:"):
        dockerupdate.apply(a, t[7:])
        if not a.dry_run:
            _log(t)
        return
    if t.startswith("mise:"):
        tool = t[5:]
        if tool not in TOOLS:
            die("tool mise tidak dikenal")
        if not Path(MISE).exists():
            die("mise belum terpasang; pasang di halaman Runtime, atau jalankan macpanel setup mise")
        if a.dry_run:
            print("dry-run:", MISE, "upgrade", tool)
            return
        rc, text = stream_tee([MISE, "upgrade", tool])
        hint = mise_hint(text) if rc else ""
        if hint:
            print(hint)
        sys.exit(rc)
    if not re.fullmatch(r"[a-z0-9@._+-]+", t):
        die("nama formula tidak valid")
    items, _ = collect_brew()
    hit = by_formula(items).get(t)
    if hit and hit["kind"] == "newver":
        die(f"{t} punya seri baru {hit['to']}: pasang lewat 'macpanel update apply {hit['target']}'")
    if not hit and t in brew_versions():
        return up_to_date(t)
    p = formula_plan(t, items, getattr(a, "allow_major", False), a.allow_pinned)
    row = p["row"]
    cur, new = row["from"], row["to"]
    co = p["pinned"]
    print(
        f"rencana: backup -> {'unpin -> ' if co else ''}upgrade {t} {cur} -> {new}"
        + (f" (bersama {', '.join(x for x in co if x != t)})" if [x for x in co if x != t] else "")
        + f"{' -> pin lagi' if co else ''} -> cek linkage -> restart layanan yang berubah"
    )
    if row["major"]:
        print(f"PERINGATAN: versi mayor {cur} -> {new}. Baca catatan rilis dulu" + (f": {row['homepage']}" if row.get("homepage") else "."))
    rows = by_formula(items)
    plan_text(dict(p, pinned=[x for x in co if x != t]), rows)
    if a.dry_run:
        return
    die_if_unproven(t, p)
    names = [*p["names"], *p["along"]]
    die_if_plan_differs(names, p["touched"], co)
    _backup_or_die(databases_in(p, rows), getattr(a, "no_backup", False))
    _log(f"{t} {cur} -> {new}" + (" (mayor)" if row["major"] else ""))
    rc = brew_upgrade(names, co, label="paket", expected=p["touched"])
    if rc:
        sys.exit(rc)


def formula_plan(t, items, allow_major=False, allow_pinned=False):
    """Upgrade plan for one formula: {row, names (without pins), pinned (released for a while)}. die() when it is not allowed. `brew upgrade t` also upgrades
    its outdated dependencies, so the library pin guard applies here too."""
    row = next((i for i in items if i["name"] == t and i["source"] == "homebrew"), None)
    if not row:
        die(f"{t} tidak terpasang lewat Homebrew")
    cur, new = row["from"], row["to"]
    lib = row["kind"] == "lib"
    if lib:
        # A library may be upgraded on its own only when it was skipped SOLELY because of a major version, was confirmed with --allow-major, is not pinned, and
        # is not blocked by a pinned dependent. Otherwise it still goes through lib:all.
        if not allow_major or row.get("skip") != "major":
            die(f"{t} adalah pustaka dependensi: perbarui bersama lewat 'macpanel update apply lib:all'")
        if row["pinned"]:
            die(f"{t}: versinya dikunci. Buka kuncinya dulu di halaman Pembaruan bila memang ingin menaikkan versi mayornya")
        if row.get("blocked_by"):
            # Fixed wording (registered in internal/core/errtexts.go) so that the UI can translate it.
            users = ", ".join(row["blocked_by"])
            die(f"upgrade {t} merusak paket yang versinya dikunci: {users} memakainya, dan Homebrew belum membangun ulang versinya")
    elif row["major"]:
        if row["kind"] != "tool":
            page = {"runtime": "Runtime", "database": "Database", "aplikasi": "Aplikasi"}.get(row.get("action_page", ""), "terkait")
            die(f"{cur} -> {new} berganti versi mayor: tidak otomatis. Tangani di halaman {page} (pasang berdampingan, dump/restore untuk database)")
        if not allow_major:
            die(f"{cur} -> {new} berganti versi mayor: baca catatan rilis, lalu ulangi dengan --allow-major")
    if row["pinned"] and not allow_pinned:
        die(f"{t} di-pin; tambahkan --allow-pinned bila yakin (hanya patch/minor)")
    p = uc.full_plan([t], items, brew_graph())
    die_if_blocked(t, p)
    co = sorted(set(p["pinned"]) | ({t} if row["pinned"] else set()))
    rows = by_formula(items)
    libs = [n for n in p["deps"] if rows[n]["kind"] == "lib"]
    return dict(p, row=row, names=[] if row["pinned"] else [t], pinned=co, libs=libs)


def die_if_blocked(t, p):
    """Fixed wording of the message (registered in internal/core/errtexts.go) so that the UI can translate it; always names the next step."""
    if p["blocked"]:
        libs = ", ".join(b["name"] for b in p["blocked"])
        users = ", ".join(sorted({u for b in p["blocked"] for u in b["blocked_by"]}))
        die(f"upgrade {t} ditahan: ikut menaikkan {libs}, yang dipakai {users} (versi dikunci). Tunggu Homebrew membangun ulang {users}, lalu periksa lagi")
    if p["stuck"]:
        needs = ", ".join(sorted({x["needs"] for x in p["stuck"]}))
        die(f"upgrade {t} ditahan: perbarui {needs} dulu, karena memakai pustaka yang sama")


def die_if_unproven(t, p):
    bad = prove_abi(p)
    if bad:
        users = ", ".join(sorted({u for n in bad for u in p["check_abi"][n]}))
        die_if_blocked(t, dict(blocked=[dict(name=n, blocked_by=[users]) for n in sorted(bad)], stuck=[]))


# ---- transparent plan and inventory (read-only)


def plan(a):
    """`macpanel update plan <target> [--json]`: everything that will change, before confirmation. Only reads; `brew upgrade --dry-run` does not change installed
    packages (it only downloads bottle manifests into the cache)."""
    t = a.target
    try:
        items, _ = collect_brew() if not t.startswith(("npm:", "mise:", "docker:")) else ([], set())
    except BrewUnreadable:
        die(BREW_UNREADABLE)
    rows = {i["name"]: i for i in items}
    res = dict(target=t, requested=[], dependents=[], pinned=[], restart=[], skipped=[], libs=[], notes=[], databases=[], backup=None)

    def ver(n):
        r = rows.get(n)
        return dict(name=n, **{"from": r["from"], "to": r["to"]}) if r else dict(name=n, **{"from": "", "to": ""})

    rows.update(by_formula(items))
    names, co, p = [], [], None
    if t == "lib:all":
        p, names, co, res["skipped"] = libs_plan(items)
        if not names:
            res["notes"].append("nothing")
    elif t.startswith("newver:php:"):
        if "php" not in rows:
            die(f"PHP {t.rsplit(':', 1)[1]} bukan seri baru yang tersedia")
        p = newver_php_plan(items)
        names, co = ["php"], []
    elif t.startswith(("npm:", "mise:", "docker:", "newver:")) or t == "panel":
        res["notes"].append("simple")
    else:
        if not re.fullmatch(r"[a-z0-9@._+-]+", t):
            die("nama formula tidak valid")
        if t not in rows and t in brew_versions():
            res["notes"].append("current")
        else:
            p = formula_plan(t, items, allow_major=True, allow_pinned=True)
            names, co = p["names"], p["pinned"]
            res["libs"] = p["libs"]
    res["requested"] = [ver(n) for n in names]
    res["pinned"] = [ver(n) for n in co]
    if p:
        extra = [n for n in p["touched"] if n not in names and n not in co]
        res["dependents"] = [ver(n) for n in extra]
        if p["check_abi"]:
            res["notes"].append("check-abi:" + ",".join(sorted(p["check_abi"])))
        # The dry run uses the same environment as the real run; when it names something outside the plan, that is shown too and apply refuses.
        if names and not co:
            if dry_run_diff([*names, *p["along"]], p["touched"]):
                res["notes"].append("dry-run-failed")
            res["dependents"] += [ver(n) for n in dry_run_read([*names, *p["along"]])[0]["installs"]]
        res["databases"] = databases_in(p, rows)
        res["backup"] = backup_state()
        touched = {*names, *co, *extra}
        res["restart"] = sorted(started_services() & touched) if touched else []
    if getattr(a, "json", False):
        print(json.dumps(res))
        return
    print(f"Rencana {t}:")
    for k, label in (("requested", "diminta"), ("pinned", "pin dilepas sementara lalu dipasang lagi"), ("dependents", "ikut diperbarui oleh brew")):
        if res[k]:
            print(f"  {label}: " + ", ".join(f"{x['name']} {x['from']} -> {x['to']}" for x in res[k]))
    if res["skipped"]:
        print(f"  dilewati: {_skip_text(res['skipped'])}")
    print(f"  restart layanan: {', '.join(res['restart']) or '-'}")
    if res["backup"] and not res["backup"]["ok"]:
        print(
            f"  backup: TIDAK bisa dibuat, disk {res['backup']['loc']} tidak terpasang. "
            + (f"Ditolak karena menyentuh database: {', '.join(res['databases'])}" if res["databases"] else "Perlu --no-backup")
        )


def inventory(a):
    """`macpanel update inventory [--json]`: every installed Homebrew package (formulas + casks), read-only."""
    info = uc.json_from(sh([BREW, "info", "--json=v2", "--installed"]).stdout)
    leaves = uc.short_names(sh([BREW, "leaves"]).stdout)
    sl = sh([BREW, "services", "list"]).stdout
    svc = pkgmod.services_names(sl)
    pins = uc.short_names(sh([BREW, "list", "--pinned"]).stdout)
    items = uc.inventory_items(info, svc, leaves, pins, brew_versions())
    # Action column of the Packages tab: may be removed, the reason it is locked, and the link to the Apps page (macpanel pkg works this out again when it runs).
    pkgmod.annotate(items, info, started=pkgmod.services_started(sl), svc_names=svc, leaves=leaves, pins=pins)
    r = sh([BREW, "autoremove", "--dry-run"])
    orphans = pkgmod.parse_autoremove((r.stdout or "") + "\n" + (r.stderr or ""))[:200]
    if getattr(a, "json", False):
        counts = {k: sum(1 for i in items if i["kind"] == k) for k in uc.INV_KINDS}
        print(json.dumps(dict(checked=int(time.time()), items=items, counts=counts, autoremove=orphans)))
        return
    for i in items:
        flags = " ".join(x for x in ("PIN" if i["pinned"] else "", "usang" if i["outdated"] else "", "otomatis" if not i["on_request"] else "") if x)
        used = f" dipakai oleh: {', '.join(i['used_by'][:5])}" if i["kind"] == "lib" and i["used_by"] else ""
        print(f"{i['name']:28} {i['version']:16} {i['kind']:8} {flags}{used}")
