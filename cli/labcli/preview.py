"""macpanel preview: test copies of a site. One Git branch at an address of its own, with its own database, in a closed box (previewbox.py).

The record is written before anything it describes exists, and goes last. So whatever ends a command, `remove` knows what may be left and takes it away; and it
only takes away what the record and the mark in the folder both say is a copy.
"""

import argparse
import contextlib
import json
import os
import re
import secrets
import shutil
import sys
import tempfile
import time
from pathlib import Path

from labcli import (
    core,
    db,
    dbaccess,
    dbcore,
    deploy,
    deployhist,
    deployrun,
    gitrepo,
    install,
    isolaterec,
    isolaterun,
    nginx,
    nginxlinks,
    previewbox,
    previewenv,
    previewrun,
    projects,
    public,
    siteroots,
    waf,
)
from labcli import previewrec as rec
from labcli.core import OPS, die, du_kb, lab, stream, tld
from labcli.dbusers import purge_users
from labcli.previewbox import Unproven
from labcli.previewenv import Refused
from labcli.previewrun import Stop, Undo
from labcli.setup import t
from labcli.undo import hold_signals, stoppable

PHP_KINDS = ("laravel", "wordpress", "php")
AUTH = OPS / "nginx/auth"
LOG_DIR = Path("/opt/homebrew/var/log/nginx")
PROBE = "panel-probe"  # what the panel calls itself when it looks whether a site is up
DAY = 86400
NEW_SECS = 10  # until nginx knows a new address
BIG = db.MAX_DUMP


def now():
    return int(time.time())


# ---------------------------------------------------------------- the parent


def parent_of(site):
    """(project folder, PHP version or "", kind, served folder inside the project) of a site that can have copies; Refused with the reason otherwise."""
    if rec.is_copy(site):
        raise Refused("is_copy", "situs ini sendiri salinan uji")
    if site in core.PROTECTED:
        raise Refused("system", f"situs sistem '{site}' tidak bisa punya salinan")
    if not re.fullmatch(nginx.LABEL, site or "") or not (core.SITES / f"{site}.conf").exists():
        die(f"situs '{site}' tidak ada atau sedang dijeda")
    root, _, apache = deploy.served(site)
    if apache:
        raise Refused("apache", "situs Apache belum bisa punya salinan")
    meta = None if root else projects.app_of(site)
    if meta:
        d, v, kind, inner = Path(meta["dir"]), "", rec.KINDS[meta["kind"]], "."
        if core.APPS_DIR.resolve() not in d.parents or not d.is_dir():
            raise Refused("unknown", "situs ini tidak punya folder proyek di wwwroot")
    else:
        base = core.APPS_DIR.resolve()
        d = siteroots.project_dir(root, base) if root else None
        if d is None or base not in d.parents or not d.is_dir():
            raise Refused("unknown", "situs ini tidak punya folder proyek di wwwroot")
        _, php = siteroots.read(site, (core.SITES / f"{site}.conf").read_text(errors="replace"))
        v, inner = php, str(root.relative_to(d))
        kind = "static" if not v else "laravel" if (d / "artisan").is_file() else "wordpress" if install.is_wordpress(d, root) else "php"
    if not (d / ".git").exists() or (why := previewrun.repo_problem(d)):
        raise Refused("not_git", why if (d / ".git").exists() else "situs ini tidak berasal dari Git")
    return d, v or "", kind, inner


def bytes_of(source):
    if source.engine == "sqlite" or not source.name:
        return 0
    return db.db_sizes().get(source.engine, {}).get(source.name, 0)


def look(site, uploads=True, only=None):
    """Everything that is known before a copy is made. uploads: also how large the uploaded files are, which can take a while. only: see dbaccess.py."""
    out = dict(ok=False, why="", kind="", db=dict(engine="", bytes=0), uploads=0, free=0, count=0, warn=[])
    d_rec = rec.read()
    limits, mine = d_rec["limits"], [c for c in d_rec["copies"].values() if c["parent"] == site]
    out |= dict(count=len(mine), free=shutil.disk_usage(core.APPS_DIR if core.APPS_DIR.exists() else core.HOME).free)
    try:
        d, _, kind, _ = parent_of(site)
        out["kind"] = kind
        source = previewenv.find(d)
        picked = dbaccess.may(only, source.engine, source.name)
        out["db"] = dict(engine=source.engine, bytes=bytes_of(source) if picked and not source.remote else 0)
        up = previewrun.UPLOADS.get(kind)
        out["uploads"] = (du_kb(d / up) or 0) * 1024 if uploads and up and (d / up).is_dir() else 0
        if source.remote:
            raise Refused("remote_db", "database situs ini ada di server lain, jadi salinannya hanya bisa dimulai kosong")
        if len(mine) >= limits["site"]:
            raise Refused("limit_site", f"situs ini sudah punya {limits['site']} salinan. Hapus satu dulu")
        if len(d_rec["copies"]) >= limits["mac"]:
            raise Refused("limit_mac", f"Mac ini sudah punya {limits['mac']} salinan. Hapus satu dulu")
        if source.name:
            out["warn"] = ["real_data"] + (["big_db"] if out["db"]["bytes"] > BIG else []) if picked else ["no_access"]
        need = 3 * out["db"]["bytes"] + (0 if same_disk(d) else (du_kb(d) or 0) * 1024)  # the dump, the contents, and the dump before a migration
        if out["free"] - need < limits["free_gb"] << 30:
            raise Refused("disk", f"ruang disk tidak cukup: sesudah salinan ini dibuat harus tersisa {limits['free_gb']} GB")
    except Refused as e:
        return out | dict(why=e.code, text=str(e))
    return out | dict(ok=True)


def same_disk(d):
    return d.stat().st_dev == core.APPS_DIR.stat().st_dev


# ---------------------------------------------------------------- the site config


OWN_DOOR = re.compile(r"^\s*(?:auth_basic\s+(?!off\b)|auth_request\s|allow\s)", re.M)


def own_door_in(raw):
    try:
        return any(OWN_DOOR.search(Path(f).read_text(errors="replace")) for f in public.included(raw))
    except FileNotFoundError:
        return False
    except OSError:
        return True


def rules_of(site, name):
    """The lines that keep visitors out of the parent, for its copy, and what belongs to its address (rewrites, limits). Stops when one of them cannot be
    carried over: a copy must not be easier to open than its parent."""
    text = (core.SITES / f"{site}.conf").read_text(errors="replace")
    https = [b for _, n, b in public.statements(text) if n == "server" and b is not None and re.search(r"\blisten\b[^;]*\b443\b", b)]
    if len(https) != 1:
        raise Stop("config situs induk tidak punya tepat satu blok HTTPS, jadi batas aksesnya tidak bisa disalin")
    acl, rest, spa, shut = [], [], False, False
    ours = (OPS / "scripts/addsite.sh").read_text().replace("\\", "")
    for raw, n, block in public.statements(https[0]):
        line = re.sub(r"(?m)^\s*#.*$", "", raw).strip()
        if block is not None:
            if OWN_DOOR.search(block) or any(own_door_in(x) for x in re.findall(r"(?m)^\s*include\s+[^;]+;", block)):
                raise Stop("sebagian halaman situs induk punya kata sandi atau batas IP sendiri, dan itu tidak bisa disalin. Pasang untuk seluruh situs dulu, lalu coba lagi")
            spa = spa or bool(re.search(r"try_files\s+[^;]*\s/index\.html\s*;", block))
            head = line.split("{", 1)[0].strip()
            if n == "location" and re.fullmatch(r"\s*(?:deny\s+all|return\s+40[34])\s*;\s*", block) and head.replace("\\", "") not in ours:
                rest.append(line)  # a page that is closed in the parent
        elif n in ("allow", "deny") or (n == "include" and ("tailnet_only.conf" in line or public.access_list_include(raw))):
            # what follows `deny all` does nothing in the parent; in the copy it would come before the rules that addsite.sh adds
            if not shut and "tailnet_only.conf" not in line:
                acl.append(line)
            shut = shut or n == "include" or line == "deny all;"
        elif n == "auth_request" or (n == "include" and own_door_in(raw)):
            raise Stop("situs induk punya aturan masuk yang tidak bisa disalin")
        elif n == "auth_basic_user_file":
            rest.append(f"auth_basic_user_file {copy_passwords(line, name)};")
        elif n in ("auth_basic", "rewrite", "client_max_body_size") or n.startswith("gzip"):
            rest.append(line)
    if any(x.startswith("auth_basic ") and x != "auth_basic off;" for x in rest) and not any(x.startswith("auth_basic_user_file") for x in rest):
        raise Stop("daftar kata sandi situs induk tidak ditemukan, jadi tidak bisa disalin")
    rest.append(f"access_log {LOG_DIR}/{name}.log{nginx.log_format()};")
    return "".join(f"    {x}\n" for x in [*acl, *rest]), spa


def copy_passwords(line, name):
    src = Path(line.split(None, 1)[1].rstrip(";").strip("\"'"))
    try:
        text = src.read_text()
    except OSError as e:
        raise Stop("daftar kata sandi situs induk tidak terbaca, jadi tidak bisa disalin") from e
    AUTH.mkdir(parents=True, exist_ok=True)
    AUTH.chmod(0o700)
    install.write_secret(AUTH / f"{name}.htpasswd", text)
    return AUTH / f"{name}.htpasswd"


def hold_links(name):
    """The links in the folder of a copy can be others after an update."""
    try:
        why = nginx.reload_error() if isolaterun.hold_copy(name) else ""
    except FileNotFoundError:  # it has no address yet
        return
    if why:
        raise Stop(f"nginx: {why}")


def add_site(name, c):
    text, spa = rules_of(c["parent"], name)
    text += f"    include {nginxlinks.file(name)};\n"  # nginx must not follow a link in this branch, from the first visit on
    nginxlinks.write(name, "" if c["kind"] in previewbox.APPS else f"root {rec.folder(name) / c['root']};\n", rec.folder(name))
    has_size = "client_max_body_size" in text
    with tempfile.NamedTemporaryFile("w", dir=rec.state(name), suffix=".rules") as f:
        f.write(text if not has_size or c["kind"] not in PHP_KINDS else re.sub(r"(?m)^\s*client_max_body_size[^\n]*\n", "", text))  # addsite.sh writes its own for PHP
        f.flush()
        waf.forget(name)
        cmd = [str(OPS / "scripts/addsite.sh"), name]
        if c["kind"] in previewbox.APPS:
            cmd += [str(c["port"])]
        else:
            cmd += [str(rec.folder(name) / c["root"])]
            cmd += ["--php", c["php"], "--sock", str(previewbox.sock(name, c["php"]))] if c["kind"] in PHP_KINDS else []
            cmd += ["--wordpress"] if c["kind"] == "wordpress" or c.get("all_php") else []
            cmd += ["--spa"] if spa and c["kind"] == "static" else []
        if stream([*cmd, "--rules", f.name]):
            raise Stop("alamat salinan tidak bisa dipasang")
    try:
        if waf.follow_public(c["parent"], name):
            print(f"OK: alamat publik {name} meminta kata sandi")
    except (waf.Problem, OSError) as e:
        raise Stop(f"kata sandi alamat publik situs induk tidak bisa disalin: {e}") from e
    waf.follow_forms(c["parent"], name)


# ---------------------------------------------------------------- create


def taken(name):
    """Whether anything has this name already: a site, a folder, a copy, a worker, a certificate, or a database with its user."""
    if not rec.NAME.fullmatch(name) or name in projects.RESERVED or rec.is_copy(name) or core.site_exists(name):
        return True
    if os.path.lexists(rec.folder(name)) or projects.has_worker(name) or previewbox.plist(name).exists():
        return True
    n = install.db_name(name)
    if any((dbcore.PROJ / f"{n}.{e}.env").exists() for e in dbcore.ENGINES) or n in {c.get("db") for c in rec.read()["copies"].values()}:
        return True
    return any(db.try_run(dbcore.exists, e, n) or db.try_run(dbcore.user_exists, e, n) for e in dbcore.ENGINES)


def reserve(site, branch, c, held):
    """Pick the address, take its lock, and write the record, in one step: two sites can lead to the same address."""
    with rec.change() as d:
        limits = d["limits"]
        if sum(x["parent"] == site for x in d["copies"].values()) >= limits["site"]:
            die(f"situs ini sudah punya {limits['site']} salinan. Hapus satu dulu")
        if len(d["copies"]) >= limits["mac"]:
            die(f"Mac ini sudah punya {limits['mac']} salinan. Hapus satu dulu")
        if any(x["parent"] == site and x["branch"] == branch for x in d["copies"].values()):
            die("cabang ini sudah punya salinan")
        name = rec.address(site, branch, taken)
        if c["kind"] in previewbox.APPS:
            c["port"] = projects.free_port({x.get("port") for x in d["copies"].values()})
        held.enter_context(deploy.only_one(name))
        d["copies"][name] = c
    return name


def create(a):
    site, branch = a.name, a.branch
    previewrun.refuse_branch(branch)
    for n in rec.of(site):  # one that was cut off while it was made or removed is in the way of a new one
        if rec.need(n)["branch"] == branch and rec.need(n)["state"] in ("creating", "removing") and not deployrun.busy(n):
            print(f"== bersihkan sisa salinan {n} ==", flush=True)
            remove(argparse.Namespace(name=n))
    known = look(site, uploads=False, only=a.only_db)
    if not known["ok"] and not (known["why"] == "remote_db" and a.data == "empty"):
        die(known["text"])
    if a.data == "copy" and "big_db" in known["warn"]:
        die("database situs ini lebih dari 4 GB, jadi isinya tidak bisa disalin. Pilih mulai kosong")
    with contextlib.ExitStack() as held, stoppable():  # held: the lock of the copy, from the moment that it is in the record
        token = secrets.token_hex(6)
        try:
            with deploy.only_one(site):
                d, v, kind, inner = parent_of(site)
                source = previewenv.find(d)
                if a.data == "copy" and source.name:
                    dbaccess.need(a.only_db, source.engine, source.name)
                t = now()
                c = dict(parent=site, branch=branch, kind=kind, php=v, engine=source.engine, db="", was=source.name, data=a.data if source.name else "empty", uploads=bool(a.uploads))
                c |= dict(state="creating", error="", commit="", subject="", created=t, updated=0, pushed=t, kept=0, size=0, gone=False, blank=[], net_from=0, net_until=0)
                c |= dict(token=token, src=str(d), root=inner, port=0, dirty=True, all_php=runs_all_php(site))
                name = reserve(site, branch, c, held)
                build(name, c, a.data == "copy")
            finish(name)
        except BaseException as e:
            hold_signals()
            text = explain(e)
            name = made(token)  # not from reserve(): it can be stopped after it wrote the record, before it returned
            if not name:
                raise e if isinstance(e, SystemExit) else SystemExit(1) from e
            print("== batalkan ==", flush=True)
            try:
                discard(name)
                print("dibatalkan: yang baru dibuat sudah dibersihkan", flush=True)
            except (Stop, Unproven, SystemExit) as x:
                rec.update(name, state="stuck", error=(text or "pembuatan terhenti")[:600])
                print(f"PERINGATAN: sisa salinan {name} belum bersih: {x}. Hapus salinannya untuk mencoba lagi", flush=True)
            raise SystemExit(1) from e
    print(f"OK: salinan {name} siap. Buka https://{name}.{tld()}")


def made(token):
    try:
        return next((n for n, c in rec.load()["copies"].items() if c.get("token") == token), "")
    except rec.Damaged:
        return ""


def explain(e):
    """Print why a command stops, in the way of die(). Returns the text."""
    if isinstance(e, (Stop, Refused, Unproven)):
        print(f"{core.PROG}: {e}", file=sys.stderr, flush=True)
        return str(e)
    if isinstance(e, (SystemExit, KeyboardInterrupt)):
        return ""
    print(f"{core.PROG}: berhenti karena galat tak terduga: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
    return f"{type(e).__name__}: {e}"


def runs_all_php(site):
    return re.search(r"location ~ \\\.php\$ \{(?!\s*return 404)", (core.SITES / f"{site}.conf").read_text(errors="replace")) is not None


def build(name, c, with_data):
    """The part that reads the parent, whose deploys wait for it: the folder, the database, and the branch."""
    previewbox.folders(name)
    if c["engine"] in dbcore.ENGINES and c["was"]:
        n = install.db_name(name)
        c |= dict(db=n)
        rec.update(name, db=n)
        print("== database baru ==", flush=True)
        core.need(lab("db", "create", n, "--engine", c["engine"]), "buat database")
    print("== salin folder ==", flush=True)
    previewrun.make_folder(name, c)
    if c["engine"] == "sqlite" and not with_data:
        deployhist.remove(rec.folder(name) / c["was"])
        (rec.folder(name) / c["was"]).parent.mkdir(parents=True, exist_ok=True)
        (rec.folder(name) / c["was"]).touch(mode=0o600)
    print("== ambil cabang ==", flush=True)
    previewrun.checkout(name, c, previewrun.fetch(rec.folder(name), c["branch"]))
    if with_data and c["was"]:
        print("== salin isi database ==", flush=True)
        previewrun.fill(name, c)


def first_answer(name):
    """HTTP code of an address that is new. `nginx -s reload` returns while the old workers still take connections, and they refuse a name that they do not know."""
    until = time.monotonic() + NEW_SECS
    while not (code := deployrun.answers(name)) and time.monotonic() < until:
        time.sleep(0.1)
    return code


def finish(name):
    """Packages, migrations, the box, and only then the address."""
    c = rec.need(name)
    d = rec.folder(name)
    root = (d / c["root"]).resolve()
    if d.resolve() not in (root, *root.parents):
        raise Stop("folder yang dilayani di cabang ini menunjuk ke luar foldernya")
    for s in previewrun.chosen(c["parent"], d, c["php"]):
        previewrun.step(name, c, s)
    if not root.is_dir():
        raise Stop(f"cabang ini tidak punya folder {c['root']} yang dilayani")
    print("== jalankan tanpa sambungan keluar ==", flush=True)
    previewbox.start(name)
    print("== pasang alamat ==", flush=True)
    add_site(name, c)
    hold_links(name)
    code = first_answer(name)
    if c["kind"] in previewbox.APPS and not code:
        raise Stop("aplikasi di salinan ini tidak menjawab")
    settled(name, c)
    if not 200 <= code < 500:
        print(f"PERINGATAN: salinan ini menjawab HTTP {code}. Periksa log aplikasinya", flush=True)


def settled(name, c, **more):
    """The end of everything that went well."""
    commit, subject = previewrun.head(rec.folder(name))
    rec.update(name, state="ok", error="", commit=commit[:12], subject=subject, updated=now(), gone=False, size=measure(name, c), **more)


def measure(name, c):
    own = previewrun.own_size(rec.folder(name))
    return own + (db.db_sizes().get(c["engine"], {}).get(c["db"], 0) if c.get("db") else 0)


# ---------------------------------------------------------------- update and refill


@contextlib.contextmanager
def changing(name, before=None):
    """One change to a copy that exists: its app is stopped, and everything comes back when the change fails. before(c): what can be done while it still runs;
    it returns the commit to go to, or None when there is nothing to do."""
    with deploy.only_one(name), stoppable():
        c = rec.need(name)
        why = rec.not_ours(name, c)
        if c["state"] in ("creating", "removing") or why:
            die(why or "salinan ini belum selesai dibuat atau dihapus. Hapus dulu, lalu buat lagi")
        undo = Undo(name, c)
        try:
            to = before(c) if before else ""
        except (Stop, Unproven, Refused) as e:
            rec.update(name, error=str(e)[:600], state=c["state"] if c["state"] not in rec.BUSY else "failed")
            die(str(e))
        if to is None:
            yield None, None, None
            return
        was = deployrun.answers(name)
        rec.update(name, state="updating", error="")
        stage = "berhenti sebelum selesai"
        try:
            previewbox.stop(name)
            if undo.there():
                print("== kembalikan sisa pembaruan yang terputus ==", flush=True)
                undo.back()
            undo.begin(previewrun.head(rec.folder(name))[0])
            yield c, undo, to
            previewbox.start(name)
            hold_links(name)
            if not deployrun.healthy(name, was):
                raise Stop("salinan ini tidak menjawab dengan benar sesudah pembaruan")
        except BaseException as e:
            hold_signals()
            text = explain(e) or stage
            state = "failed"
            print("== kembali ke versi sebelumnya ==", flush=True)
            try:
                previewbox.stop(name)
                if undo.there():
                    undo.back()
                previewbox.start(name)
                hold_links(name)
                print("salinan ini sudah kembali ke versi sebelumnya", flush=True)
            except (Stop, Unproven, Refused, SystemExit, OSError, ValueError) as x:
                state = "stuck"
                print(f"PERINGATAN: salinan ini tidak bisa dikembalikan: {x}", flush=True)
            rec.update(name, state=state, error=text[:600])
            raise SystemExit(1) from e
        undo.drop()


def update(a):
    name = a.name
    seen = {}

    def before(c):
        d = rec.folder(name)
        seen["old"] = previewrun.head(d)[0]
        try:
            to = previewrun.fetch(d, c["branch"])
        except Stop as e:
            if "cabang itu tidak ada" in str(e):
                rec.update(name, gone=True)
            raise
        return None if to == seen["old"] and c["state"] == "ok" and not c.get("dirty") else to

    with changing(name, before) as (c, undo, to):
        if c is None:
            print(f"OK: {name} sudah di versi terbaru")
            return
        forward(name, c, undo, to)
    settled(name, c, **({"pushed": now()} if to != seen["old"] else {}))
    print(f"OK: {name} diperbarui ke {previewrun.head(rec.folder(name))[0][:7]}")


def forward(name, c, undo, to):
    d = rec.folder(name)
    v = c["php"]
    undo.save({p for s in previewrun.chosen(c["parent"], d, v) for p in deployrun.TOUCHES.get(s, ())})
    print("== pasang versi baru ==", flush=True)
    previewrun.checkout(name, c, to)
    steps(name, c, undo)


def steps(name, c, undo):
    d = rec.folder(name)
    for s in previewrun.chosen(c["parent"], d, c["php"]):
        undo.save(deployrun.TOUCHES.get(s, ()))
        if s == "artisan_migrate":
            if not previewrun.pending(name, c):
                continue
            undo.save_database()
        previewrun.step(name, c, s)


def refill(a):
    name = a.name
    c = rec.need(name)
    if c["data"] != "copy":
        die("salinan ini dimulai kosong, jadi tidak ada isi yang disalin ulang")
    with changing(name, lambda c: dbaccess.need(a.only_db, c["engine"], c["was"]) or "") as (c, undo, _), deploy.only_one(c["parent"]):
        source = previewenv.find(Path(c["src"]))
        if (source.engine, source.name) != (c["engine"], c["was"]) or source.remote:
            raise Stop("database situs induk sudah berganti. Hapus salinan ini, lalu buat lagi")
        undo.save_database()
        print("== salin isi database ==", flush=True)
        previewrun.fill(name, c)
        up = previewrun.UPLOADS.get(c["kind"])
        if c["uploads"] and up and (Path(c["src"]) / up).is_dir() and not (Path(c["src"]) / up).is_symlink():
            undo.save((up,))
            if not deployhist.swap_in(Path(c["src"]) / up, rec.folder(name) / up):
                raise Stop("berkas unggahan gagal disalin")
        if "artisan_migrate" in previewrun.chosen(c["parent"], rec.folder(name), c["php"]):
            previewrun.step(name, c, "artisan_migrate")
    settled(name, c)
    print(f"OK: isi {name} disalin ulang dari {c['parent']}")


# ---------------------------------------------------------------- outgoing connections


def net(a):
    """The order keeps the record and the box together: while it changes, the app does not run."""
    name, want = a.name, getattr(a, "for")
    with deploy.only_one(name), stoppable():
        c = rec.need(name)
        if not previewbox.runs(c):
            die("situs statis tidak menjalankan aplikasi, jadi tidak ada sambungan yang bisa dibuka")
        if c["state"] in rec.BUSY or rec.not_ours(name, c):
            die("salinan ini belum selesai dibuat atau dihapus. Hapus dulu, lalu buat lagi")
        secs, t = rec.NET[want], now()
        try:
            previewbox.stop(name)
            rec.update(name, net_from=t if secs else 0, net_until=-1 if secs < 0 else t + secs if secs else 0)
            previewbox.start(name)
        except BaseException as e:
            hold_signals()
            rec.update(name, net_from=0, net_until=0)
            text = explain(e)
            with contextlib.suppress(Unproven, SystemExit):
                previewbox.start(name)
            raise SystemExit(1 if text or not isinstance(e, SystemExit) else e.code) from e
    if not secs:
        print(f"OK: sambungan keluar {name} ditutup")
    elif secs < 0:
        print(f"OK: aplikasi di {name} boleh menghubungi luar sampai dimatikan")
    else:
        print(f"OK: aplikasi di {name} boleh menghubungi luar sampai {time.strftime('%H:%M', time.localtime(t + secs))}")


# ---------------------------------------------------------------- remove


def public_open(name):
    return bool(public.fixed_state(name) or public.read_state(name) or public.conf_path(name).exists())


def shut_public(name):
    if public_open(name):
        core.need(lab("public", "off", name), "tutup alamat publik")
        if public_open(name):
            raise Stop("alamat publik salinan ini belum tertutup, jadi belum dihapus")


def guard(name, c):
    """Everything `discard` is about to delete belongs to this copy, or it stops before the first step."""
    d = rec.folder(name)
    if name in core.PROTECTED or name == c["parent"] or (os.path.lexists(d) and rec.not_ours(name, c)):
        raise Stop(f"folder {name} bukan folder salinan ini, jadi tidak ada yang dihapus. Pindahkan folder itu dulu")
    others = [s["name"] for s in siteroots.every() if s["name"] != name and (s["root"] == d.resolve() or d.resolve() in s["root"].parents)]
    if others:
        raise Stop(f"folder salinan ini masih dipakai situs {', '.join(others)}, jadi tidak ada yang dihapus")
    n = c.get("db")
    if not n:
        return
    if n != install.db_name(name) or n == c.get("was") or c.get("engine") not in dbcore.ENGINES:
        raise Stop(f"database {n} bukan database salinan ini, jadi tidak ada yang dihapus")
    for s in siteroots.every():
        if s["name"] != name and s["dir"].resolve() != d.resolve():
            with contextlib.suppress(Refused, OSError):
                if previewenv.find(s["dir"]).name == n:
                    raise Stop(f"database {n} dipakai situs {s['name']}, jadi tidak ada yang dihapus")


def drop_database(c):
    """Without the last dump that `macpanel db drop` makes: the data of customers would stay behind in it."""
    n, eng = c.get("db"), c.get("engine")
    if not n:
        return
    here = db.try_run(dbcore.exists, eng, n)
    if here is not None:  # None: that engine is not installed anymore, and its data went with it
        why = ""
        for _ in range(5):  # PostgreSQL refuses while a connection of the app is still closing
            why = db.cleanup(eng, n)
            if not why:
                break
            time.sleep(1)
        if why:
            raise Stop(f"database salinan belum terhapus: {why}")
        purge_users(eng, n)
    (dbcore.PROJ / f"{n}.{eng}.env").unlink(missing_ok=True)
    for f in previewrun.dumps(c):
        f.unlink(missing_ok=True)


def discard(name):
    """Take a copy away, from whatever state it is in. Every step can be done again, and the record goes last."""
    c = rec.need(name)
    guard(name, c)
    rec.update(name, state="removing")
    shut_public(name)
    previewbox.forget(name)
    if core.site_exists(name):
        if stream([str(OPS / "scripts/addsite.sh"), "--remove", name]):
            raise Stop("alamat salinan belum terhapus")
        waf.forget(name)
    nginxlinks.file(name).unlink(missing_ok=True)
    drop_database(c)
    d, old = rec.folder(name), rec.aside(name, c["token"], "old")
    if d.exists():
        shutil.rmtree(old, ignore_errors=True)
        os.rename(d, old)  # first out of the way under a name with its token: half deleted, it could not be recognized anymore
    for p in rec.leftovers(name, c["token"]):
        shutil.rmtree(p)
    deployhist.forget(name)
    (AUTH / f"{name}.htpasswd").unlink(missing_ok=True)
    for f in LOG_DIR.glob(f"{name}.log*"):
        f.unlink(missing_ok=True)
    shut_public(name)  # again: a `public on` that began before the state changed can end after the first look
    rec.drop_state(name)
    with rec.change() as r:
        r["copies"].pop(name, None)


def remove(a):
    name = a.name
    rec.need(name)
    with deploy.only_one(name), stoppable():
        try:
            discard(name)
        except (Stop, Unproven) as e:
            rec.update(name, error=str(e)[:600])
            die(str(e))
    print(f"OK: salinan {name} dihapus")


# ---------------------------------------------------------------- reading


def last_opened(name):
    """When somebody last opened this copy, from the end of its log; 0 when nobody did. The visits of the panel itself do not count."""
    try:
        lines = core.tail_file(LOG_DIR / f"{name}.log", 2000).splitlines()
    except OSError:
        return 0
    for x in reversed(lines):
        m = re.search(r"\[(\d{2}/\w{3}/\d{4}:\d{2}:\d{2}:\d{2} [+-]\d{4})\]", x)
        own = PROBE in x and x.startswith(("127.0.0.1 ", "::1 "))  # anybody else can use that browser name too
        if m and not own:
            with contextlib.suppress(ValueError):
                return int(time.mktime(time.strptime(m.group(1)[:20], "%d/%b/%Y:%H:%M:%S")))
    return 0


def row(name, c, remind):
    keys = ("parent", "branch", "kind", "commit", "subject", "created", "updated", "pushed", "kept", "data", "uploads", "size", "gone", "blank", "error")
    out = {"name": name, **{k: c.get(k) for k in keys}}
    cut = c["state"] in rec.BUSY and not deployrun.busy(name)  # the command that would have ended this state is gone
    out |= dict(state="stuck" if cut else c["state"], opened=last_opened(name), net_until=c["net_until"] if rec.net_left(c) else 0, public=public_open(name))
    if cut and not out["error"]:
        out["error"] = "pekerjaan terakhir terputus sebelum selesai"
    used = max(int(out[k] or 0) for k in ("created", "updated", "pushed", "kept", "opened"))
    return out | dict(old=now() - used > remind * DAY)


def list_cmd(a):
    d = rec.read()
    remind = d["limits"]["remind_days"]
    copies = [row(n, c, remind) for n, c in sorted(d["copies"].items()) if a.name in (None, c["parent"])]
    sites = {s for s in ([a.name] if a.name else {c["parent"] for c in d["copies"].values()} | set(d["sites"])) if s}
    shown = {}
    for s in sorted(sites):
        with contextlib.suppress(Refused, SystemExit):
            folder, v, _, _ = parent_of(s)
            shown[s] = dict(auto=d["sites"].get(s, {}).get("auto", True), steps=previewrun.chosen(s, folder, v))
    if a.json:
        print(json.dumps(dict(limits=d["limits"], sites=shown, copies=copies)))
        return
    for c in copies:
        print(f"{c['name']:32}{c['state']:10}{c['branch']}")


def branches(a):
    try:
        d, *_ = parent_of(a.name)
    except Refused as e:
        die(str(e))
    first, found = gitrepo.heads(d)
    have = {c["branch"]: n for n, c in rec.read()["copies"].items() if c["parent"] == a.name}
    rows = [dict(name=b, commit=h[:7], copy=have.get(b, "")) for b, h in found.items() if rec.branch_ok(b)]
    if a.json:
        print(json.dumps(dict(default=first, branches=rows)))
        return
    for r in rows:
        print(f"{r['commit']}  {r['name']}  {r['copy']}".rstrip())


def check(a):
    out = look(a.name, only=a.only_db)
    text = out.pop("text", "")
    if a.json:
        print(json.dumps(out))
    else:
        print("OK: situs ini bisa punya salinan" if out["ok"] else text)


def keep(a):
    rec.need(a.name)
    rec.update(a.name, kept=now())
    print(f"OK: {a.name} masih dipakai")


def settings(a):
    try:
        d, v, _, _ = parent_of(a.name)
    except Refused as e:
        die(str(e))
    if a.auto is None and a.steps is None:
        die("tidak ada yang diubah")
    steps = None
    if a.steps is not None:
        there = previewrun.available(d, v)
        steps = [s for s in dict.fromkeys(a.steps.split(",")) if s and s not in previewrun.WHENEVER]
        bad = [s for s in steps if s not in there]
        if bad:
            die(f"langkah '{bad[0]}' tidak tersedia untuk salinan situs ini (tersedia: {', '.join(there) or '-'})")
    with rec.change() as r:
        s = r["sites"].setdefault(a.name, {})
        if a.auto is not None:
            s["auto"] = a.auto == "on"
        if steps is not None:
            s["steps"] = steps
    print(f"OK: pengaturan salinan {a.name} disimpan")


# ---------------------------------------------------------------- for the backup


def skip(a):
    """For backup.sh: what stays out, one path or database per line. A record that cannot be read ends this with an error, and the backup then says so."""
    try:
        if a.what == "paths":
            print("\n".join(str(p) for p in [*rec.skipped_paths(), *isolaterec.states()]))
        else:
            print("\n".join(n for _, n in rec.databases(a.what)))
    except rec.Damaged:
        die(rec.DAMAGED)


def serve(a):
    return previewbox.serve(a.name)


def renew_old(a):
    """After an update of MacPanel: copies that still run under older rules of the box start again. One that cannot is no reason to stop the update."""
    try:
        old = [n for n, c in rec.load()["copies"].items() if c.get("rules") != previewbox.RULES and previewbox.plist(n).exists()]
    except rec.Damaged:
        old = []
        print(f"PERINGATAN: {rec.DAMAGED}")
    for name in sorted(old):
        try:
            with deploy.only_one(name):
                previewbox.start(name)
        except (Unproven, OSError, ValueError, SystemExit) as e:
            text = explain(e) or "salinan ini tidak bisa dimulai lagi"
            rec.update(name, state="failed", error=text[:600])
            print("PERINGATAN: " + t(f"salinan uji {name} belum dimulai lagi. Tekan Perbarui di tab Cabang", f"the test copy {name} was not started again. Press Update in the Branches tab"))


def preview(a):
    return {
        "list": list_cmd,
        "branches": branches,
        "check": check,
        "create": create,
        "update": update,
        "refill": refill,
        "keep": keep,
        "net": net,
        "remove": remove,
        "settings": settings,
        "_serve": serve,
        "_skip": skip,
        "_renew": renew_old,
    }[a.act](a)
