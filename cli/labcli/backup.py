"""macpanel backup: scheduled backup, list, extract, cleanup."""

import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

from labcli import backupdest as bd
from labcli import backupdocker as apps
from labcli import backupfolders, dbver, launchd
from labcli import backupidx as idx
from labcli import backuploc as loc
from labcli.core import ENV, HOME, OPS, ROOT, die, du_kb, sh, stream

STAGING = loc.INTERNAL_ROOT  # internal location; the active location can be an external disk (see backuploc)


BK_LABEL = "com.macminiops.backup"


BK_PLIST = HOME / "Library/LaunchAgents" / f"{BK_LABEL}.plist"


BK_CONF = HOME / ".config/macminiops/backup.conf"


RESTORE_DIR = ROOT / "backup/restore"


BK_NAME = re.compile(r"^\d{8}-\d{6}\Z")


PARTS = {"developer": "developer.tar.gz", "folders": "folders.tar.gz", "dotfiles": "dotfiles.tar.gz", "config": "config.tar.gz"}


def bk_archive(name, part):
    if not BK_NAME.match(name or ""):
        die("nama backup tidak valid")
    if part not in PARTS:
        die(f"bagian: {', '.join(PARTS)}")
    hit = loc.find(name)
    f = hit[1] / PARTS[part] if hit else None
    if not f or not f.is_file():
        die("arsip tidak ada (disk lokasinya mungkin sedang tidak terpasang)")
    return f


BK_DB = ROOT / "backup/db"


BK_RESTORE = ROOT / "backup/restore"


BK_RETIRED = ROOT / "backup/retired"


DUMP_RE = re.compile(r"^[a-z0-9_-]+-(mariadb|mysql|pgsql)-\d{8}-\d{6}\.sql\.gz\Z")


EXTRACT_RE = re.compile(r"^\d{8}-\d{6}-(developer|folders|dotfiles|config)-\d{6}\Z")


def bk_read_sched():
    """(enabled, every_n_days) from backup.conf. Damaged/missing = enabled, every 1 day."""
    en, every = True, 1
    if BK_CONF.exists():
        t = BK_CONF.read_text()
        m = re.search(r"^ENABLED=([01])$", t, re.MULTILINE)
        if m:
            en = m.group(1) == "1"
        m = re.search(r"^EVERY_DAYS=(\d{1,2})$", t, re.MULTILINE)
        if m and 1 <= int(m.group(1)) <= 30:
            every = int(m.group(1))
    return en, every


def bk_read_conf():
    keep, days, extra = 7, 0, 0
    if BK_CONF.exists():
        t = BK_CONF.read_text()
        for k in ("KEEP", "DAYS", "EXTRA_DAYS"):
            m = re.search(rf"^{k}=(\d{{1,4}})$", t, re.MULTILINE)
            if m:
                v = int(m.group(1))
                if k == "KEEP" and 1 <= v <= 60:
                    keep = v
                if k == "DAYS" and v <= 3650:
                    days = v
                if k == "EXTRA_DAYS" and v <= 3650:
                    extra = v
    return keep, days, extra


def bk_names():
    """Backups in the ACTIVE location (the basis for retention). When the active location is not mounted: empty (nothing may be pruned)."""
    root = loc.root_of(loc.active())
    if not loc.is_mounted(loc.active()) or not root.is_dir():
        return []
    try:
        return sorted((p.name for p in root.iterdir() if BK_NAME.match(p.name) and bk_time(p.name) and p.is_dir() and not p.is_symlink()), reverse=True)
    except OSError:  # location folder not readable: the same as not mounted, nothing may be pruned
        return []


bk_time = loc.made_at


def bk_age_days(name):
    return (time.time() - bk_time(name)) / 86400


def dir_kb(p):
    return du_kb(p) or 0


def bk_last_dump(whole):
    """{backup name: [what]}: the newest backup that holds each database, for the engines and for Docker apps (docker:<project>). `whole` = [(name, folder)] of
    complete backups, newest first. While a database is off newer backups do not include it, so this one is the only copy of its data and must not disappear."""
    held = [(n, {e for e, f in dbver.DUMPS.items() if (p / f).is_file()} | {apps.PREFIX + a for a in apps.dumps(p)}) for n, p in whole]
    out = {}
    for what in [*dbver.DUMPS, *sorted({w for _, have in held for w in have} - set(dbver.DUMPS))]:
        n = next((n for n, have in held if what in have), None)
        if n:
            out.setdefault(n, []).append(what)
    return out


def bk_plan(keep, days):
    """List of the backups that will be deleted (newest -> oldest). The newest COMPLETE backup and the last backup that contains a database engine are never
    deleted, and an interrupted copy is not counted: if it were, it would push out a complete backup. Backups made for an update are counted on their own, so
    what happens to the ordinary ones is the same as if those did not exist; that is also why the newest ordinary one always stays."""
    root, plan, names = loc.root_of(loc.active()), [], bk_names()
    whole = {n: loc.purpose(root / n) for n in names if not loc.incomplete(root / n)}
    only = bk_last_dump([(n, root / n) for n in whole])
    newest, count = next(iter(whole), ""), {"": 0, "update": 0}
    for n in names:
        if n not in whole:
            if n < newest:  # there is a newer complete backup; this leftover is of no use anymore
                plan.append((n, "salinan yang terputus"))
            continue
        why = whole[n]
        count[why] += 1
        if n == newest or n in only or (count[why] == 1 and not why):
            continue
        if why and count[why] > loc.KEEP_UPDATES:
            plan.append((n, f"melebihi {loc.KEEP_UPDATES} backup sebelum pembaruan"))
        elif not why and count[why] > keep:
            plan.append((n, f"melebihi {keep} backup terakhir"))
        elif days and bk_age_days(n) > days:
            plan.append((n, f"lebih tua dari {days} hari"))
    return plan


def bk_remove(name, where=""):
    """Delete one backup. Returns "" or the reason why it failed, so that one stuck folder does not hold up the rest."""
    if not BK_NAME.match(name or ""):
        die("nama backup tidak valid")
    hit = loc.one_copy(name, where)
    if not hit:
        die("backup tidak ada (disk lokasinya mungkin sedang tidak terpasang)")
    p = hit[1]
    if p.is_symlink() or not p.is_dir() or p.resolve().parent != loc.root_of(hit[0]).resolve():
        die("backup tidak ada")
    try:
        shutil.rmtree(p)
    except OSError as e:
        return f"gagal menghapus backup {name}: {e.strerror or e}"
    idx.forget(name)
    return ""


def extras_list(kind):
    if kind == "db":
        base = BK_DB
        items = [p for p in base.iterdir() if DUMP_RE.match(p.name) and p.is_file() and not p.is_symlink()] if base.exists() else []
    else:
        base = BK_RESTORE
        items = [p for p in base.iterdir() if EXTRACT_RE.match(p.name) and p.is_dir() and not p.is_symlink()] if base.exists() else []
    return items


def extras_remove(kind, days):
    """(number deleted, KB, list of the failed ones)."""
    gone, kb, bad = 0, 0, []
    for p in extras_list(kind):
        try:
            if days and (time.time() - p.stat().st_mtime) / 86400 <= days:
                continue
            k = dir_kb(p)
            shutil.rmtree(p) if p.is_dir() else p.unlink()
        except OSError as e:
            bad.append(f"gagal menghapus {p.name}: {e.strerror or e}")
            continue
        gone += 1
        kb += k
    return gone, kb, bad


def bk_prune(a):
    keep, days, extra = bk_read_conf()
    if a.keep is not None:
        if not 1 <= a.keep <= 60:
            die("simpan 1-60 backup")
        keep = a.keep
    if a.days is not None:
        if not 0 <= a.days <= 3650:
            die("umur 0-3650 hari")
        days = a.days
    plan = bk_plan(keep, days)
    here = loc.active()
    if a.expect is not None and ((a.loc and a.loc != here) or sorted(a.expect) != sorted(n for n, _ in plan)):
        die("daftar backup berubah sejak pratinjau, jadi tidak ada yang dihapus. Buat pratinjaunya lagi")  # a new backup, another disk, other settings
    if a.dry_run:
        print(json.dumps(dict(keep=keep, days=days, loc=here, remove=[dict(name=n, reason=r, kb=dir_kb(loc.root_of(loc.active()) / n)) for n, r in plan], kept=len(bk_names()) - len(plan))))
        return
    bad = []
    for n, r in plan:
        err = bk_remove(n, here)
        if err:
            bad.append(err)
        else:
            print(f"dihapus: {n} ({r})")
    if a.auto and extra:
        for kind in ("db", "restore"):
            g, kb, err = extras_remove(kind, extra)
            bad += err
            if g:
                print(f"dihapus: {g} item {kind} lebih tua dari {extra} hari ({kb // 1024} MB)")
    if bad:
        die("; ".join(bad))
    print(f"OK: {len(plan)} backup dihapus, {len(bk_names())} tersisa")


def registered(eng):
    """This engine still exists on this Mac, by the same conditions as have_db in backup.sh. One that was removed together with its data will never be in a
    backup again, so a person may delete its last copy; the automatic cleanup still does not."""
    from labcli import setup

    if eng.startswith(apps.PREFIX):
        return eng.removeprefix(apps.PREFIX) in apps.projects()
    return bool(setup.root_keys().get(setup.sw.ROOT_KEY[eng])) and (os.path.isdir(dbver.bindir(eng)) or setup.data_dir(eng, dbver.active(eng)).is_dir())


def bk_delete(a):
    """Delete the chosen copies. What has to stay is judged by what would be LEFT, so a backup that is on two disks can lose one of them."""
    have = sorted(((i["name"], i["loc"], loc.root_of(i["loc"]) / i["name"]) for i in loc.listing() if i["available"]), reverse=True)
    if not have:
        die("tidak ada backup")
    goal = []
    for n, at in zip(a.names, loc.per_name(a.names, a.loc or ())):
        if not BK_NAME.match(n):
            die(f"nama backup tidak valid: {n!r}")
        hit = loc.one_copy(n, at)
        if not hit:
            die(f"backup {n} tidak ada atau disk lokasinya sedang tidak terpasang")
        if (n, *hit) not in goal:
            goal.append((n, *hit))
    whole = [x for x in have if not loc.incomplete(x[2])]  # a copy that was cut off is not a backup to rely on
    rest = [x for x in whole if x not in goal]
    newest = (whole or have)[0][0]
    was, then = (bk_last_dump([(n, p) for n, _, p in rows]) for rows in (whole, rest))
    for n, _, _ in goal:
        if n == newest and not any(m == n for m, _, _ in rest):
            die(f"{n} adalah backup terbaru; tidak bisa dihapus agar selalu ada satu backup")
        lone = [dbver.LABEL.get(w) or apps.label(w) for w in was.get(n, []) if w not in then.get(n, []) and registered(w)]
        if lone:
            die(f"{n} adalah backup terakhir yang memuat {', '.join(lone)}, jadi tidak dihapus. Nyalakan databasenya dan jalankan backup dulu; sesudah itu backup ini bisa dihapus")
    kb, bad = 0, []
    for n, at, p in goal:
        size = dir_kb(p)
        err = bk_remove(n, at)
        if err:
            bad.append(err)
        else:
            kb += size
    if bad:
        die("; ".join(bad))
    print(f"OK: {len(goal)} backup dihapus, {kb // 1024} MB dibebaskan")


def bk_extras(a):
    if a.act2 == "info":
        out = {}
        for kind in ("db", "restore"):
            its = extras_list(kind)
            out[kind] = dict(count=len(its), kb=sum(dir_kb(p) for p in its), oldest=int(min((p.stat().st_mtime for p in its), default=0)))
        out["retired"] = dict(kb=dir_kb(BK_RETIRED) if BK_RETIRED.exists() else 0, note="data lama hasil migrasi (mis. MariaDB); hapus manual lewat Terminal bila yakin")
        print(json.dumps(out))
        return
    if a.days < 0 or a.days > 3650:
        die("umur 0-3650 hari (0 = semua)")
    if a.dry_run:
        its = [p for p in extras_list(a.act2) if not a.days or (time.time() - p.stat().st_mtime) / 86400 > a.days]
        print(json.dumps(dict(count=len(its), kb=sum(dir_kb(p) for p in its))))
        return
    g, kb, bad = extras_remove(a.act2, a.days)
    if bad:
        die(f"{g} item dihapus; " + "; ".join(bad))
    print(f"OK: {g} item dihapus, {kb // 1024} MB dibebaskan")


def bk_default_plist():
    """Daily schedule at 02:30. Installed by `macpanel setup agents`; it used to be made by hand, so a new installation had no automatic backup."""
    env = {"HOME": str(HOME), "PATH": ENV["PATH"]}
    if ROOT != HOME / "MacPanel":
        env["MACPANEL_HOME"] = str(ROOT)
    log = str(HOME / "Library/Logs/macminiops-backup.log")
    return {
        "Label": BK_LABEL,
        "ProgramArguments": launchd.via_panel("backup", ["/bin/bash", str(OPS / "scripts/backup.sh")]),
        "EnvironmentVariables": env,
        "StartCalendarInterval": {"Hour": 2, "Minute": 30},
        "Nice": 10,
        "StandardOutPath": log,
        "StandardErrorPath": log,
    }


def write_whole(path, data, mode):
    """Write it whole or not at all. A truncated backup.conf (disk full) is read as the defaults: "keep 30" becomes 7, and then retention deletes 23."""
    tmp = path.with_name(path.name + ".tmp")
    try:
        with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode), "wb") as f:
            f.write(data)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except OSError as e:
        tmp.unlink(missing_ok=True)
        die(f"gagal menulis {path}: {e.strerror or e}. Pengaturan lama tetap berlaku")


def bk_config(a):
    import plistlib

    if a.cact == "get":
        t = "02:30"
        try:
            pl = plistlib.loads(BK_PLIST.read_bytes())
            c = pl["StartCalendarInterval"]
            t = f"{c['Hour']:02d}:{c['Minute']:02d}"
        except (*bd.PLIST_ERRORS, KeyError, TypeError):
            pass
        keep, days, extra = bk_read_conf()
        en, every = bk_read_sched()
        print(json.dumps(dict(time=t, keep=keep, days=days, extra_days=extra, enabled=en, every_days=every)))
        return
    tm = re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)", a.time or "")
    if not tm:
        die("jam format HH:MM (00:00-23:59)")
    if not (1 <= a.keep <= 60):
        die("simpan 1-60 backup")
    if not (0 <= a.days <= 3650):
        die("umur maksimal 0-3650 hari (0 = tanpa batas umur)")
    if not (0 <= a.extra_days <= 3650):
        die("umur dump/ekstrak 0-3650 hari (0 = jangan hapus otomatis)")
    if a.enabled not in ("yes", "no"):
        die("--enabled harus yes atau no")
    if not (1 <= a.every_days <= 30):
        die("interval 1-30 hari")
    en = a.enabled == "yes"
    BK_CONF.parent.mkdir(parents=True, exist_ok=True)
    write_whole(BK_CONF, f"KEEP={a.keep}\nDAYS={a.days}\nEXTRA_DAYS={a.extra_days}\nENABLED={int(en)}\nEVERY_DAYS={a.every_days}\n".encode(), 0o600)
    try:
        pl = dict(plistlib.loads(BK_PLIST.read_bytes()))
        shutil.copy2(BK_PLIST, f"{BK_PLIST}.bak.{time.strftime('%Y%m%d-%H%M%S')}")
    except (*bd.PLIST_ERRORS, TypeError):  # a new installation, the agent was removed by uninstall level 1, or its plist is damaged
        pl = bk_default_plist()
        BK_PLIST.parent.mkdir(parents=True, exist_ok=True)
    pl["StartCalendarInterval"] = {"Hour": int(tm.group(1)), "Minute": int(tm.group(2))}
    write_whole(BK_PLIST, plistlib.dumps(pl), 0o644)
    uid = os.getuid()
    sh(["/bin/launchctl", "bootout", f"gui/{uid}/{BK_LABEL}"])
    if not en:
        # disable survives a reboot; the plist stays, so it can be turned on again
        sh(["/bin/launchctl", "disable", f"gui/{uid}/{BK_LABEL}"])
        print("OK: backup otomatis DIMATIKAN. Backup manual (macpanel backup run) tetap bisa dijalankan.")
        return
    sh(["/bin/launchctl", "enable", f"gui/{uid}/{BK_LABEL}"])
    lc = lambda *a: sh(["/bin/launchctl", *a])
    launchd.wait_gone(lc, f"gui/{uid}/{BK_LABEL}")
    r = launchd.bootstrap(lc, f"gui/{uid}", BK_PLIST)
    if r.returncode:
        die("launchctl gagal: " + (r.stderr or r.stdout).strip()[-200:])
    from labcli import backupcatch

    backupcatch.anchor()  # new schedule: slots that have passed are not caught up
    err = backupcatch.install(lc)
    if err:
        print("peringatan: pengejar backup terlewat gagal dipasang: " + err)
    print(
        f"OK: backup {'harian' if a.every_days == 1 else f'tiap {a.every_days} hari'} pukul {a.time}, simpan {a.keep} terakhir"
        + (f", hapus yang lebih tua dari {a.days} hari" if a.days else "")
        + (f"; dump/ekstrak > {a.extra_days} hari dibersihkan otomatis" if a.extra_days else "")
    )


def bk_ls(a):
    """Contents of one folder in the archive + archive details (location, path, size). Read from the index, not the archive, so a folder opens instantly."""
    f = bk_archive(a.name, a.part)
    pre = idx.norm(a.prefix or "")
    if pre and not path_ok(pre):
        die("path tidak valid")
    hit = loc.find(a.name)
    st = f.stat()
    try:
        index = idx.load(f)
    except idx.DAMAGED as e:
        die("arsip backup rusak atau tidak terbaca: " + str(e)[-200:])
    got = idx.entries(index, pre)
    out = dict(
        prefix=pre,
        entries=[dict(e, ok=path_ok(f"{pre}/{e['name']}" if pre else e["name"])) for e in (got[0] if got else [])],
        truncated=bool(got and got[1]),
        missing=got is None,
        archive=dict(
            name=a.name,
            part=a.part,
            file=f.name,
            path=loc.tilde(f),
            loc=hit[0] if hit else "",
            disk=loc.display_name(hit[0]) if hit else "",
            size=st.st_size,
            at=int(st.st_mtime),
            files=index["files"],
            bytes=index["bytes"],
        ),
    )
    print(json.dumps(out))


PATH_BAD = set(';$`|<>\\"*?')  # same as bkPathRE in internal/backup


def path_ok(p):
    """Path inside the archive: matched LITERALLY (tarfile, no glob), so parentheses, square brackets and % are allowed. Rejected: control characters,
    shell/glob metacharacters, a '..' segment, a leading '-' (argparse reads it as an option), and a path that is too long."""
    return bool(p) and len(p) <= 300 and not p.startswith("-") and ".." not in p.split("/") and not any(ord(c) < 32 or ord(c) == 127 or c in PATH_BAD for c in p)


def _extract(f, p, dest):
    """Extract `p` and everything in it. This code writes the files itself and creates links last (restorebox), so no file can pass through a link to a place
    outside the target folder. Returns (number of entries, {links that were left out: their target})."""
    from labcli import restorebox as box

    n, links, hard, res = 0, [], {}, dict(files=0, skipped=[])
    with box.opened(f) as tf:
        for m, name in box.members(tf):
            if name == p or name.startswith(p + "/"):  # exact, no glob like in bsdtar, which takes [id] and * for patterns
                n += 1
                src = box.clean_name(m.linkname) if m.islnk() else ""
                if src and not (dest / src).is_file():
                    hard.setdefault(src, []).append(name)  # hard link: its content is in another member, outside the selection
                else:
                    box._put(tf, m, name, dest, links, res, "")
    if hard:
        with box.opened(f) as tf:
            for m, name in box.members(tf):
                for to in hard.get(name, [])[:1] if m.isfile() else []:
                    box._put(tf, m, to, dest, links, res, "")
                    for other in hard[name][1:]:
                        shutil.copy2(dest / to, dest / other)
    want = dict(links)
    for rel, target in links:  # absolute links into the same tree (public/storage of Laravel) become relative, so that they point to the extracted files
        i = target.find(f"/{rel.split('/')[0]}/") if target.startswith("/") else -1
        want[rel] = os.path.relpath(target[i + 1 :], os.path.dirname(rel) or ".") if i >= 0 else target
    box._links(dest, list(want.items()), res, "\0")
    return n, {r: dict(links).get(r, "") for r in res["skipped"]}


def bk_extract(a):
    from labcli.setup import SetupError  # setup imports this module

    f = bk_archive(a.name, a.part)
    p = idx.norm(a.path or "")
    if not p or not path_ok(p):
        die("path tidak valid")
    RESTORE_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(RESTORE_DIR, 0o700)
    dest = RESTORE_DIR / f"{a.name}-{a.part}-{time.strftime('%H%M%S')}"
    dest.mkdir(mode=0o700)
    try:
        n, skipped = _extract(f, p, dest)
    except (*idx.DAMAGED, SetupError) as e:
        shutil.rmtree(dest, ignore_errors=True)
        die("ekstrak gagal: " + str(e)[-200:])
    if n == 0:
        shutil.rmtree(dest, ignore_errors=True)
        die("path tidak ada di arsip")
    print(f"OK: {n} entri diekstrak ke {dest} (berkas asli tidak disentuh; salin manual bila perlu)")
    if skipped:
        some = "; ".join(f"{k} -> {v}" for k, v in list(skipped.items())[:5])
        print(f"PERHATIAN: {len(skipped)} tautan tidak ikut karena menunjuk ke luar folder hasil: {some}{'; ...' if len(skipped) > 5 else ''}")


def backup(a):
    if a.act == "config":
        return bk_config(a)
    if a.act == "dest":
        from labcli.backupdest import cmd_dest

        return cmd_dest(a)
    if a.act == "loc":
        return loc.cmd(a)
    if a.act == "catchup":
        from labcli import backupcatch

        sys.exit(backupcatch.run())
    if a.act == "ls":
        return bk_ls(a)
    if a.act == "extract":
        return bk_extract(a)
    if a.act == "prune":
        return bk_prune(a)
    if a.act == "delete":
        return bk_delete(a)
    if a.act == "extras":
        return bk_extras(a)
    if a.act == "folders":
        return backupfolders.cmd(a)
    if a.act == "docker-missing":
        print("\n".join(apps.missing(Path(a.folder))))
        return
    if a.act == "run":
        sys.exit(stream([str(OPS / "scripts/backup.sh")], env={**ENV, "BACKUP_FORCE": "1"}))
    rows = loc.listing()
    locs = loc.locations()
    from labcli.backupdest import offsite_state

    off = offsite_state()
    print(json.dumps(dict(backups=rows, locations=locs, active=loc.active(), offsite=off["ok"], offsite_info=off)))
